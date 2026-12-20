import json
from collections import defaultdict
from statistics import median

from era_agent.models import Model, parse_json
from era_agent.prompts import agent_prompt
from era_agent.research.model.graph import Model as Forecast
from era_agent.research.propose import _driver_history
from era_agent.research.refs import Resolver

EVIDENCE_CHARS = 700


def evidence_text(resolver: Resolver, ref: str) -> str:
    try:
        found = resolver.resolve(ref)
    except Exception:  # noqa: BLE001
        found = None
    if found is None and ref.startswith("model:") and ":scratch" in ref:
        return (f"[{ref}] (the analyst's own scenario run: shows the change's effect, "
                "not evidence for it)")
    if found is None:
        return f"[{ref}] (not found in our data)"
    if found.chunk:
        return f"[{ref}] {found.chunk.text[:EVIDENCE_CHARS]}"
    body = found.fact or found.filing or found.values or found.extra
    return f"[{ref}] {json.dumps(body, default=str)[:EVIDENCE_CHARS]}"


def history_line(model: Forecast | None, driver: str) -> str:
    if model is None:
        return ""
    try:
        values = _driver_history(model, driver)
    except Exception:  # noqa: BLE001
        return ""
    quarters = model.history[-len(values):] if values else []
    cells = ", ".join(f"{q} {v:.4g}"
                      for q, v in zip(quarters, values, strict=False) if v is not None)
    return f"Driver history: {cells}" if cells else ""


def proposals_view(votes: list[list[dict]], defaults: dict[str, float], resolver: Resolver,
                   model: Forecast | None = None) -> str:
    by_driver = defaultdict(list)
    for i, changes in enumerate(votes, 1):
        for c in changes:
            by_driver[c["driver"]].append((i, c))
    blocks = []
    for driver, items in sorted(by_driver.items()):
        lines = [f"## {driver} (default {defaults.get(driver)}; "
                 f"proposed by {len(items)} of {len(votes)} analysts)"]
        if history := history_line(model, driver):
            lines.append(history)
        for i, c in items:
            effect = c.get("effect") or {}
            alone = (f" (alone moves revenue to {effect['revenue']:.2f}, "
                     f"EPS to {effect['eps_diluted']:.4f})" if effect else "")
            lines.append(f"### Analyst {i}: to {c['to']}{alone}")
            lines.append(f"Rationale: {c.get('why') or '(none given)'}")
            evidence = ["Evidence: " + evidence_text(resolver, str(ref))
                        for ref in c.get("evidence") or []]
            lines += evidence or ["Evidence: none cited"]
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def reconcile(llm: Model, resolver: Resolver, ticker: str, target: str, votes: list[list[dict]],
              defaults: dict[str, float], model: Forecast | None = None,
              views: list[str] | None = None) -> tuple[dict[str, float], list[dict]]:
    proposed = defaultdict(list)
    for changes in votes:
        for c in changes:
            proposed[c["driver"]].append(float(c["to"]))
    if not proposed:
        return {}, []
    prompt = agent_prompt("reconcile.md").read_text().format(
        votes=len(votes), ticker=ticker, target=target,
        views="\n\n".join(f"Analyst {i}: {v}" for i, v in enumerate(views or [], 1))
        or "(not given)",
        proposals=proposals_view(votes, defaults, resolver, model))
    reply = llm.complete([{"role": "user", "content": prompt}], max_tokens=12000)
    try:
        decisions = parse_json(reply.text).get("decisions") or []
    except ValueError:
        decisions = []
    kept = {}
    for d in decisions:
        driver = d.get("driver")
        if driver not in proposed or not d.get("keep"):
            continue
        options = proposed[driver]
        value = d.get("value")
        kept[driver] = (min(options, key=lambda o: abs(o - value)) if isinstance(value, int | float)
                        else median(options))
    return kept, decisions
