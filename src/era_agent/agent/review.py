import re

from era_agent.research.propose import OTHER_INCOME_REACH, _driver_history, proposer_bounds

ESTIMATE_LINES = ("volume", "trips", "gross_bookings", "take_rate", "revenue", "adj_ebitda",
                  "adj_ebitda_margin", "sbc", "d_and_a", "operating_income", "income_tax",
                  "net_income", "shares_diluted", "eps_diluted", "ng_other", "adj_pretax", "ng_tax",
                  "adj_net_income", "adj_eps", "gaap_other_income", "ng_bridge")
NONGAAP_DRIVERS = ("ng_tax_rate", "ng_other_adj")
RECORD_PERIODS = 6
ANCHOR_REACH = 0.1


def drivers(book, ticker: str) -> dict[str, tuple[float, float] | None]:
    f = book.base(ticker)
    settings = book.settings["forecast"]
    if settings.get("nongaap") and "adj_eps" in {x.name for x in f.model.lines}:
        return nongaap_drivers(f.model, settings)
    bounds = proposer_bounds(f.model, set(), tuple(settings["tax_rate_bounds"]))
    bounds["fade"] = tuple(settings["fade_bounds"])
    for a in f.anchors:
        value = f.model.assumptions.get(a.solve)
        if value is not None and a.solve not in bounds:
            bounds[a.solve] = (value - ANCHOR_REACH, value + ANCHOR_REACH)
    return bounds


def nongaap_drivers(model, settings: dict) -> dict[str, tuple[float, float]]:
    other = [abs(v) for v in _driver_history(model, "ng_other_adj") if v is not None]
    reach = OTHER_INCOME_REACH * max(other, default=0.0)
    return {"ng_tax_rate": tuple(settings["nongaap_tax_rate_bounds"]),
            "ng_other_adj": (-reach, reach)}


MEANING = {
    "other_income": "GAAP non-operating income per quarter, USD millions: interest income and "
                    "expense, FX, and gains or losses on investments (equity stakes are marked to "
                    "market). Not in adjusted EBITDA.",
    "tax_rate": "GAAP effective tax rate on pre-tax income.",
    "share_change": "Quarter-on-quarter change in diluted shares (buybacks lower it, dilution "
                    "raises it).",
    "fade": "How much each growth rate or ratio change carries into the next quarter (0.9 keeps "
            "90%).",
    "ng_tax_rate": "Non-GAAP effective tax rate on non-GAAP pre-tax income (the rate the company "
                   "applies to its adjusted figures, not the GAAP rate). Default: fitted to the "
                   "last 8 quarters' non-GAAP net income, or the 21% US statutory rate when fewer "
                   "than 4 quarters of non-GAAP history exist. "
                   "Changing it also re-derives ng_other's history at the new rate.",
    "ng_other_adj": "Change, USD millions per quarter, to ng_other: non-GAAP pre-tax income less "
                    "(adjusted EBITDA less D&A), i.e. the net interest and other non-operating "
                    "items the company keeps in non-GAAP results plus the amortization of acquired "
                    "intangibles it adds back. Items the reconciliation excludes (SBC, investment "
                    "gains and losses, FX on debt, restructuring, legal) are not in it. The "
                    "forecast holds ng_other at the mean of the last two quarters; history shows "
                    "ng_other itself.",
}
COMPANY_DEFINED = "non-GAAP (company definition)"
BASIS = {"net_income": "GAAP", "eps_diluted": "GAAP", "operating_income": "GAAP",
         "income_tax": "GAAP", "adj_ebitda": COMPANY_DEFINED, "adj_eps": COMPANY_DEFINED,
         "adj_net_income": COMPANY_DEFINED}


def review(book, ticker: str, period: str, shown, unit_of, rounded) -> dict:
    f = book.base(ticker)
    m = f.model
    if period not in m.forecast:
        return {"error": f"{period} is not a forecast quarter; the first is {m.forecast[0]}"}
    year_ago = f"{int(period[:4]) - 1}{period[4:]}"
    names = {x.name for x in m.lines}
    estimate = []
    for name in ESTIMATE_LINES:
        if name not in names:
            continue
        line = m.line(name)
        value, prior = m.value(name, period), m.value(name, year_ago)
        first = period == m.forecast[0] and line.forecast_first
        formula = line.forecast_first if first else line.forecast
        growth = value and prior and line.unit != "fraction"
        estimate.append({"line": name, "unit": unit_of(line.unit),
                         "estimate": shown(value, line.unit),
                         "year_ago": shown(prior, line.unit),
                         "yoy_pct": rounded((value / prior - 1) * 100) if growth else None,
                         "formula": formula.text if formula else None}
                        | ({"basis": BASIS[name]} if name in BASIS else {}))
    anchors = {a.solve: a for a in f.anchors}
    quarters = m.history[-8:]
    rows = []
    for name, bound in sorted(drivers(book, ticker).items()):
        if name not in m.assumptions:
            continue
        history = _driver_history(m, name) if name != "fade" else []
        rows.append({"driver": name, "value": rounded(m.assumptions[name], "fraction"),
                     "source": (f"guidance {anchors[name].guide_id}" if name in anchors
                                else "default"),
                     "bounds": [rounded(b, "fraction") for b in bound],
                     "history": {q: rounded(v, "fraction")
                                 for q, v in zip(quarters, history, strict=False) if v is not None},
                     "feeds": re.sub(r"\.(g0|shift0)$", "", name)}
                    | ({"meaning": MEANING[name]} if name in MEANING else {}))
    for name, a in anchors.items():
        if name not in {r["driver"] for r in rows}:
            rows.append({"driver": name, "value": rounded(m.assumptions[name], "fraction"),
                         "source": f"guidance {a.guide_id}", "bounds": None, "history": {},
                         "feeds": a.line})
    return {"period": period, "year_ago": year_ago, "estimate": estimate,
            "driver_id_format": (f"model:{ticker}:{book.as_of}:base:<driver> "
                                 "(history: <driver>@<quarter>)"),
            "drivers": rows,
            "guidance": _guidance(book, ticker, m, period, shown),
            "guidance_record": _record(book, ticker),
            "last_quarter": _last_quarter(book, ticker, m)}


def _guidance(book, ticker: str, m, period: str, shown) -> list[dict]:
    from era_agent.research.refs import guide_id

    out = []
    names = {x.name for x in m.lines}
    for r in book.store.guidance(ticker):
        if r["target_period"] != period:
            continue
        ours = None
        if r["basis"] == "level" and r["metric"] in names:
            ours = shown(m.value(r["metric"], period), m.line(r["metric"]).unit)
        out.append({"metric": r["metric"], "segment": r["segment"], "low": r["low"],
                    "high": r["high"], "unit": r["unit"], "basis": r["basis"], "ours": ours,
                    "id": guide_id(ticker, r["metric"], r["segment"], r["target_period"])})
    return out


def _record(book, ticker: str) -> list[dict]:
    from era_agent.research.refs import Resolver, guide_id, kpi_id

    resolver, out = Resolver(book.store), []
    for r in book.store.guidance(ticker):
        if r["basis"] != "level" or r["low"] is None or r["high"] is None:
            continue
        found = resolver.resolve(kpi_id(ticker, r["metric"], r["segment"], r["target_period"]))
        if not found:
            continue
        actual = found.values[0]["value"]
        mid = (r["low"] + r["high"]) / 2
        out.append({"period": r["target_period"], "metric": r["metric"], "low": r["low"],
                    "high": r["high"], "actual": round(actual, 2),
                    "vs_mid_pct": round((actual / mid - 1) * 100, 2) if mid else None,
                    "id": guide_id(ticker, r["metric"], r["segment"], r["target_period"])})
    out.sort(key=lambda r: (r["metric"], r["period"]))
    by_metric: dict[str, list] = {}
    for r in out:
        by_metric.setdefault(r["metric"], []).append(r)
    return [r for rows in by_metric.values() for r in rows[-RECORD_PERIODS:]]


def _last_quarter(book, ticker: str, m) -> dict:
    from era_agent.agent.tools import variance

    found = variance(book, ticker, m.history[-1])
    if "error" in found:
        return found
    rows = [{k: r[k] for k in ("line", "estimate", "actual", "variance_pct")}
            for r in found["rows"]]
    return {"period": found["period"], "estimate_as_of": found["estimate_as_of"], "rows": rows,
            "bridge": found.get("bridge"),
            "estimate_id_format": f"model:{ticker}:{found['estimate_as_of']}:base:<line>.<period>"}
