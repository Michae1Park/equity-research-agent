import re
from dataclasses import asdict, dataclass
from statistics import median

from era_agent.agent.loop import Agent, answer_tool
from era_agent.agent.tools import Toolbox
from era_agent.models import THINKING_SAMPLING, get_model, parse_json
from era_agent.prompts import PROMPTS
from era_agent.research.model.graph import Model
from era_agent.research.refs import Resolver, parse
from era_agent.store import Store

PROMPT = PROMPTS / "propose.md"
STRINGS = {"type": "array", "items": {"type": "string"}}
PROPOSALS = answer_tool({
    "answer": {"type": "string", "description": "One or two sentences: what you changed and why"},
    "proposals": {"type": "array", "items": {
        "type": "object",
        "properties": {"driver": {"type": "string"}, "value": {"type": "number"},
                       "basis": {"type": "string", "enum": ["evidence-based", "analyst-imposed"]},
                       "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
                       "rationale": {"type": "string"}, "evidence": STRINGS},
        "required": ["driver", "value", "basis", "confidence", "rationale", "evidence"]}},
}, ["answer", "proposals"])
GROWTH_SLACK = 0.05
SHARE_SLACK = 0.01
OTHER_INCOME_REACH = 2.0
BELOW_THE_LINE = ("tax_rate", "share_change", "other_income")
TEXT_REFS = ("chunk", "accession", "evidence")


@dataclass
class Proposal:
    driver: str
    value: float
    proposed: float
    default: float
    clipped: bool
    basis: str
    confidence: str
    rationale: str
    evidence: list[str]


def proposable(model: Model, anchored: set[str]) -> dict[str, tuple[float, float]]:
    out = {}
    for name in model.assumptions:
        if name in anchored:
            continue
        if m := re.fullmatch(r"(.+)\.g0", name):
            values = _history(model, m[1])
            if values:
                out[name] = (min(values) - GROWTH_SLACK, max(values) + GROWTH_SLACK)
        elif m := re.fullmatch(r"(.+)\.shift0", name):
            values = _history(model, m[1])
            if values:
                width = max(values) - min(values)
                band = model.assumptions.get(f"{m[1]}.hi", max(values)) - max(values)
                out[name] = (-(width + band), width + band)
    return out


def proposer_bounds(model: Model, anchored: set[str], tax_bounds: tuple[float, float]
                    ) -> dict[str, tuple[float, float]]:
    out = proposable(model, anchored)
    for name in BELOW_THE_LINE:
        if name not in model.assumptions or name in anchored:
            continue
        values = [v for v in _driver_history(model, name) if v is not None]
        if name == "tax_rate":
            out[name] = tuple(tax_bounds)
        elif values and name == "share_change":
            out[name] = (min(values) - SHARE_SLACK, max(values) + SHARE_SLACK)
        elif values and (reach := OTHER_INCOME_REACH * max(abs(v) for v in values)):
            out[name] = (-reach, reach)
    return out


def _driver_history(model: Model, name: str) -> list[float | None]:
    quarters = model.history[-8:]
    if name == "share_change":
        shares = [model.value("shares_diluted", q) for q in model.history[-9:]]
        changes = [b / a - 1 if a and b else None for a, b in zip(shares, shares[1:], strict=False)]
        return [None] * (len(quarters) - len(changes)) + changes
    if name == "ng_other_adj":
        return [model.value("ng_other", q) for q in quarters]
    if name == "other_income":
        rows = [(model.value("net_income", q), model.value("income_tax", q),
                 model.value("operating_income", q)) for q in quarters]
        return [None if None in r else r[0] + r[1] - r[2] for r in rows]
    return [model.value(re.sub(r"\.(g0|shift0)$", "", name), q) for q in quarters]


def _history(model: Model, line: str) -> list[float]:
    return [v for q in model.history[-8:] if (v := model.value(line, q)) is not None]


def driver_view(model: Model, bounds: dict[str, tuple[float, float]], anchored: dict[str, float],
                fade_bounds: tuple[float, float]) -> str:
    quarters = model.history[-8:]
    rows = [f"Company {model.ticker}, model as of {model.as_of}; history {quarters[0]}–"
            f"{quarters[-1]}; first forecast quarter {model.forecast[0]}.", "",
            "| driver | " + " | ".join(quarters) + " | default | bounds |",
            "|---|" + "---|" * (len(quarters) + 2)]
    for name, (lo, hi) in sorted(bounds.items()):
        history = _driver_history(model, name)
        cells = " | ".join("" if v is None else f"{v:.4f}" for v in history)
        rows.append(f"| {name} | {cells} | {model.assumptions[name]:.4f} | {lo:.4f} to {hi:.4f} |")
    rows += ["", f"fade: default {model.assumptions.get('fade', 0.9)}, bounds {fade_bounds[0]} to "
             f"{fade_bounds[1]}", "", "Anchored to guidance (not yours to change): "
             + (", ".join(f"{k} = {v:.4f}" for k, v in anchored.items()) or "none")]
    return "\n".join(rows)


def proposer_model(config: dict):
    if not config.get("thinking"):
        return get_model(config["model"], base_url=config.get("base_url"), thinking=False)
    budget = config["thinking_budget"]
    if budget >= config["budget"]["max_tokens"]:
        raise ValueError(f"proposer.thinking_budget ({budget}) must be below "
                         f"proposer.budget.max_tokens ({config['budget']['max_tokens']}), "
                         "or reasoning leaves no room for the answer")
    return get_model(config["model"], base_url=config.get("base_url"), thinking=True,
                     thinking_budget=budget, **THINKING_SAMPLING)


def propose(model: Model, store: Store, anchored: dict[str, float], settings: dict,
            search=None) -> tuple[dict[str, float], list[Proposal], list[dict]]:
    config = settings["proposer"]
    fade_bounds = tuple(settings["forecast"]["fade_bounds"])
    bounds = proposer_bounds(model, set(anchored), settings["forecast"]["tax_rate_bounds"]) | {
        "fade": fade_bounds}
    llm = proposer_model(config)
    budget = config["budget"]
    agent = Agent(llm, Toolbox(store, search, None, "ask"), max_calls=budget["max_calls"],
                  max_tokens=budget["max_tokens"], max_context=budget["max_context"],
                  prompt=PROMPT, answer_spec=PROPOSALS, review=False)
    view = driver_view(model, {k: v for k, v in bounds.items() if k != "fade"}, anchored,
                       fade_bounds)
    question = f"Set the forecast assumptions for {model.ticker}.\n\n{view}"
    if config.get("events"):
        question += events_view(llm, store, search, model, settings["budgets"]["events"])
    resolver = Resolver(store)
    votes = max(1, int(config.get("votes", 1)))
    runs = [apply(agent.run(question).reply, model, bounds, resolver) for _ in range(votes)]
    return runs[0] if votes == 1 else consensus(runs)


def events_view(llm, store: Store, search, model: Model, budget: dict) -> str:
    from era_agent.research.subagents import events

    found = events(llm, store, search, model.ticker, model.history[-1], budget)
    if not found:
        return ""
    lines = [f"- [{e['type']}] {e['summary']} ({', '.join(e['evidence'])})" for e in found]
    return ("\n\nWhat changed in the latest quarter (an analyst's review of the filings; verify "
            "with tools before relying on it):\n" + "\n".join(lines))


def consensus(runs: list[tuple[dict, list[Proposal], list[dict]]]
              ) -> tuple[dict[str, float], list[Proposal], list[dict]]:
    by_driver: dict[str, list[Proposal]] = {}
    exceptions = [e for _, _, found in runs for e in found]
    for _, applied, _ in runs:
        for p in applied:
            by_driver.setdefault(p.driver, []).append(p)
    overrides, kept = {}, []
    for driver, proposals in sorted(by_driver.items()):
        moves = [p for p in proposals if p.value != p.default]
        up = sum(p.value > p.default for p in moves)
        side = [p for p in moves if (p.value > p.default) == (up * 2 >= len(moves))]
        if len(side) * 2 <= len(runs):
            exceptions.append({"severity": "info", "item": f"proposal {driver} dropped: "
                               f"{len(side)} of {len(runs)} runs agree on its direction"})
            continue
        value = median(p.value for p in side)
        chosen = min(side, key=lambda p: abs(p.value - value))
        overrides[driver] = value
        kept.append(Proposal(driver, value, chosen.proposed, chosen.default, chosen.clipped,
                             chosen.basis, chosen.confidence,
                             f"{chosen.rationale} ({len(side)} of {len(runs)} runs)",
                             chosen.evidence))
    return overrides, kept, exceptions


def apply(reply: str, model: Model, bounds: dict[str, tuple[float, float]],
          resolver: Resolver) -> tuple[dict[str, float], list[Proposal], list[dict]]:
    exceptions: list[dict] = []
    try:
        raw = parse_json(reply)
        proposals = raw.get("proposals") or [] if isinstance(raw, dict) else []
    except ValueError:
        return {}, [], [{"severity": "warning", "item": "proposer reply has no JSON: defaults"}]
    overrides, applied = {}, []
    for p in proposals:
        if not isinstance(p, dict):
            continue
        driver = str(p.get("driver", ""))
        if driver not in bounds:
            exceptions.append({"severity": "info", "item": f"proposal {driver!r} dropped: not a "
                               "proposable driver (or anchored to guidance)"})
            continue
        try:
            value = float(p.get("value"))
        except (TypeError, ValueError):
            exceptions.append({"severity": "info", "item": f"proposal {driver}: no number"})
            continue
        evidence = [str(i) for i in p.get("evidence") or [] if resolver.resolve(str(i))]
        if not evidence:
            exceptions.append({"severity": "info", "item": f"proposal {driver} dropped: no "
                               "evidence id resolves"})
            continue
        if str(p.get("basis")) == "analyst-imposed" and all(parse(i).kind in TEXT_REFS
                                                            for i in evidence):
            exceptions.append({"severity": "info", "item": f"proposal {driver} dropped: "
                               "analyst-imposed with no quantitative evidence id"})
            continue
        lo, hi = bounds[driver]
        clipped = min(max(value, lo), hi)
        if clipped != value:
            exceptions.append({"severity": "warning", "item": f"proposal {driver} {value:.4f} "
                               f"clipped to {clipped:.4f} (bounds {lo:.4f} to {hi:.4f})"})
        overrides[driver] = clipped
        applied.append(Proposal(driver, clipped, value, model.assumptions.get(driver, value),
                                clipped != value, str(p.get("basis", "")),
                                str(p.get("confidence", "")), str(p.get("rationale", "")),
                                evidence))
    return overrides, applied, exceptions


def to_json(proposals: list[Proposal]) -> list[dict]:
    return [asdict(p) for p in proposals]

