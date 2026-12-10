from dataclasses import asdict, dataclass

from era_agent.facts.quarters import derive, metrics, reclassified_since
from era_agent.research.refs import kpi_id
from era_agent.store import Store

SPLIT = "StockholdersEquityNoteStockSplitConversionRatio1"
CLASS_AXIS = "us-gaap:StatementClassOfStockAxis"
TO_MILLIONS = {"USD": 1e6, "shares": 1e6}
UNITS = {"USD": "USD millions", "shares": "count millions", "USD/shares": "USD per share"}


@dataclass
class Point:
    value: float
    unit: str
    id: str
    filed: str
    derivation: str = "reported"


def build(store: Store, ticker: str, sources: set[str]) -> dict[str, dict[str, Point]]:
    pack: dict[str, dict[str, Point]] = {}
    specs = metrics()
    reclassified = reclassified_since(store, ticker)
    kpis = {}
    for row in store.kpis(ticker):
        kpis[(row["metric"], row["segment"], row["period"])] = row
    for source in sorted(sources):
        kind, _, key = source.partition(":")
        series: dict[str, Point] = {}
        if kind == "q":
            for q in derive(store, ticker, key, specs[key], reclassified):
                period = f"FY{q.fiscal_year}" if q.period == "FY" else f"{q.fiscal_year}{q.period}"
                millions = q.value / TO_MILLIONS.get(q.unit, 1)
                unit = UNITS.get(q.unit, q.unit)
                series[period] = Point(millions, unit, q.id, q.filed, q.derivation)
            if specs[key].get("class_of_stock"):
                _by_class(store, ticker, specs[key]["concepts"], series)
            if specs[key]["kind"] in ("per_share", "shares"):
                _split_basis(series, _splits(store, ticker), specs[key]["kind"])
        elif kind == "kpi":
            metric, _, segment = key.partition(".")
            for (m, seg, period), row in kpis.items():
                if m == metric and seg == (segment or "total"):
                    series[period] = Point(row["value"], row["unit"],
                                           kpi_id(ticker, m, seg, period), row["filed"])
            if any(p.unit == "USD per share" for p in series.values()):
                _split_basis(series, _splits(store, ticker), "per_share")
        else:
            raise ValueError(f"unknown source {source!r}: q:<metric> or kpi:<metric>[.segment]")
        pack[source] = series
    return pack


def _by_class(store: Store, ticker: str, concepts: list[str], series: dict) -> None:
    latest: dict[tuple, dict] = {}
    for f in store.facts(ticker, concepts, any_dims=True):
        if f["start"] is None and set(f["dims"]) == {CLASS_AXIS}:
            key = (f["end"], f["dims"][CLASS_AXIS])
            if key not in latest or f["filed"] > latest[key]["filed"]:
                latest[key] = f
    by_end: dict[str, list[dict]] = {}
    for (end, _), f in latest.items():
        by_end.setdefault(end, []).append(f)
    for end, facts in by_end.items():
        month = int(end[5:7])
        if month not in (3, 6, 9, 12) or int(end[8:]) < 28:
            continue
        period = f"{end[:4]}Q{month // 3}"
        if period not in series:
            series[period] = Point(sum(f["value"] for f in facts) / 1e6, "USD millions",
                                   facts[0]["id"], max(f["filed"] for f in facts),
                                   f"sum of {len(facts)} class(es) of stock")


def _splits(store: Store, ticker: str) -> list[tuple[float, str]]:
    by_ratio: dict[float, list[dict]] = {}
    for f in store.facts(ticker, [SPLIT], any_dims=True):
        if f["value"] > 1:
            by_ratio.setdefault(f["value"], []).append(f)
    return sorted((ratio, max(max(f["end"] for f in facts), min(f["filed"] for f in facts)))
                  for ratio, facts in by_ratio.items())


def splits_disclosed_between(earlier: Store, later: Store, ticker: str) -> float:
    known = {ratio for ratio, _ in _splits(earlier, ticker)}
    factor = 1.0
    for ratio, _ in _splits(later, ticker):
        if ratio not in known:
            factor *= ratio
    return factor


def _split_basis(series: dict[str, Point], splits: list[tuple[float, str]], kind: str) -> None:
    for period, point in list(series.items()):
        for ratio, effective in splits:
            if point.filed <= effective:
                point = Point(point.value * ratio if kind == "shares" else point.value / ratio,
                              point.unit, point.id, point.filed,
                              f"{point.derivation}, split_adjusted x{ratio:g}")
        series[period] = point


def to_json(pack: dict[str, dict[str, Point]]) -> dict:
    return {source: {p: asdict(point) for p, point in series.items()}
            for source, series in pack.items()}
