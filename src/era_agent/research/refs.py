import re
from dataclasses import dataclass, field
from typing import Protocol

from era_agent.store import ChunkRecord, Store

ACCESSION = re.compile(r"^\d{10}-\d{2}-\d{6}$")
EVIDENCE = re.compile(r"^[EX]-\d+$")
REF_PREFIXES = {
    "xbrl": ("xbrl", 5),
    "ixbrl": ("ixbrl", 2),
    "q": ("quarter", 3),
    "kpi": ("kpi", 3),
    "guide": ("guide", 3),
    "px": ("price", 2),
    "macro": ("macro", 2),
    "cc": ("crosscheck", 3),
    "model": ("model", 4),
}


class FactSource(Protocol):
    def xbrl_fact(self, xbrl_id: str) -> dict | None: ...

    def filing(self, accession: str) -> dict | None: ...


@dataclass(frozen=True)
class Ref:
    kind: str
    id: str
    parts: tuple[str, ...] = ()


@dataclass
class Resolved:
    ref: Ref
    chunk: ChunkRecord | None = None
    fact: dict | None = None
    filing: dict | None = None
    values: list[dict] = field(default_factory=list)
    extra: dict = field(default_factory=dict)


def parse(ref_id: str) -> Ref:
    ref_id = ref_id.strip()
    if ACCESSION.match(ref_id):
        return Ref("accession", ref_id)
    if EVIDENCE.match(ref_id):
        return Ref("evidence", ref_id)
    prefix, _, rest = ref_id.partition(":")
    if prefix in REF_PREFIXES and rest:
        kind, count = REF_PREFIXES[prefix]
        parts = tuple(rest.split(":"))
        if len(parts) == count:
            return Ref(kind, ref_id, parts)
        return Ref("malformed", ref_id, parts)
    return Ref("chunk", ref_id)


def kpi_id(ticker: str, metric: str, segment: str, period: str) -> str:
    return f"kpi:{ticker}:{metric}{'' if segment == 'total' else '.' + segment}:{period}"


def guide_id(ticker: str, metric: str, segment: str, target: str) -> str:
    return f"guide:{ticker}:{metric}{'' if segment == 'total' else '.' + segment}:{target}"


def xbrl_id(ticker: str, taxonomy: str, concept: str, accession: str, end: str,
            start: str | None = None) -> str:
    period = f"{start}/{end}" if start else end
    return f"xbrl:{ticker}:{taxonomy}:{concept}:{accession}:{period}"


class Resolver:
    def __init__(self, store: Store, sec: FactSource | None = None, book=None):
        self.store, self.sec, self.book = store, sec, book

    def resolve(self, ref: Ref | str) -> Resolved | None:
        ref = parse(ref) if isinstance(ref, str) else ref
        if ref.kind == "chunk":
            chunk = self.store.get_chunk(ref.id)
            return Resolved(ref, chunk=chunk) if chunk else None
        if ref.kind == "xbrl":
            fact = self.sec.xbrl_fact(ref.id) if self.sec else None
            return Resolved(ref, fact=fact) if fact else None
        if ref.kind == "accession":
            filing = self.sec.filing(ref.id) if self.sec else self._stored_filing(ref.id)
            return Resolved(ref, filing=filing) if filing else None
        if ref.kind in DATA and self.store.has_facts():
            return getattr(self, f"_{ref.kind}")(ref, *ref.parts)
        return None

    def _stored_filing(self, accession: str) -> dict | None:
        f = next((f for f in self.store.filings() if f.accession_no == accession), None)
        return f and {"form": f.form, "filingDate": f.filing_date,
                      "reportDate": f.period_end_date, "ticker": f.ticker}

    def _quarter(self, ref: Ref, ticker: str, metric: str, period: str) -> Resolved | None:
        from era_agent.facts.quarters import cumulative, derive, metrics

        spec = metrics().get(metric)
        found = spec and next(
            (q for q in [*derive(self.store, ticker, metric, spec),
                         *cumulative(self.store, ticker, metric, spec)] if q.id == ref.id), None
        )
        if not found:
            return None
        return Resolved(ref, values=[_value(found.value, found.unit, ticker)],
                        extra={"derivation": found.derivation, "inputs": found.inputs})

    def _kpi(self, ref: Ref, ticker: str, key: str, period: str) -> Resolved | None:
        metric, _, segment = key.partition(".")
        rows = [r for r in self.store.kpis(ticker, metric)
                if r["period"] == period and r["segment"] == (segment or "total")]
        if not rows:
            return None
        row = rows[-1]
        return Resolved(ref, values=[_value(row["value"], row["unit"], ticker)], extra=row)

    def _guide(self, ref: Ref, ticker: str, key: str, target: str) -> Resolved | None:
        metric, _, segment = key.partition(".")
        rows = [r for r in self.store.guidance(ticker, metric)
                if r["target_period"] == target and r["segment"] == (segment or "total")]
        if not rows:
            return None
        row = rows[-1]
        values = [_value(row[k], row["unit"], ticker)
                  for k in ("low", "high") if row[k] is not None]
        if row["low"] is not None and row["high"] is not None:
            mid = (row["low"] + row["high"]) / 2
            values.append(_value(mid, row["unit"], ticker))
            actual = (self.resolve(kpi_id(ticker, metric, segment or "total", target))
                      if row["basis"] == "level" else None)
            if actual and actual.values and mid:
                reported = actual.values[0]["value"]
                values += [_value(reported, row["unit"], ticker),
                           _value((reported / mid - 1) * 100, "percent", ticker)]
        return Resolved(ref, values=values, extra=row)

    def _model(self, ref: Ref, ticker: str, as_of: str, version: str, key: str):
        from era_agent.research.book import SAVED_VERSION, saved_value

        if SAVED_VERSION.fullmatch(version):
            found = saved_value(self.store, ticker, as_of, version, key)
        else:
            found = self.book.resolve(ticker, as_of, version, key) if self.book else None
        if found and "values" in found:
            return Resolved(ref, values=[v | {"ticker": ticker} for v in found["values"]])
        if found and "value" not in found:
            return Resolved(ref, extra=found)
        return Resolved(ref, values=[found | {"ticker": ticker}]) if found else None

    def _crosscheck(self, ref: Ref, source: str, series: str, day: str) -> Resolved | None:
        return self._series(ref, f"cc:{source}:{series}", day, "", "")

    def _price(self, ref: Ref, ticker: str, day: str) -> Resolved | None:
        return self._series(ref, f"px:{ticker}:close", day, "USD", ticker)

    def _macro(self, ref: Ref, series: str, day: str) -> Resolved | None:
        return self._series(ref, f"macro:{series}", day, "", "")

    def _series(self, ref: Ref, name: str, day: str, unit: str, ticker: str) -> Resolved | None:
        found = [v for d, v in self.store.series(name, day) if d == day]
        return Resolved(ref, values=[_value(found[0], unit, ticker)]) if found else None


DATA = ("quarter", "kpi", "guide", "price", "macro", "model", "crosscheck")


def _value(value: float, unit: str, ticker: str) -> dict:
    return {"value": value, "unit": unit, "ticker": ticker}
