import pytest

from era_agent.asof import AsOf
from era_agent.facts.quarters import checks, derive, reclassified_since
from era_agent.facts.xbrl import company_facts, inline_facts
from era_agent.store import Store

FLOW = {"kind": "flow", "concepts": ["NetCashProvidedByUsedInOperatingActivities"]}
TWO = {
    "kind": "flow",
    "concepts": ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"],
}


def row(start, end, val, accn, filed, form="10-Q"):
    return {"start": start, "end": end, "val": val * 1e6, "accn": accn, "filed": filed, "form": form}


def cf(concept, *rows):
    return {"facts": {"us-gaap": {concept: {"units": {"USD": list(rows)}}}}}


YTD_OPERATING_CASH_FLOW = [
    row("2025-01-01", "2025-03-31", 100, "q1", "2025-05-01"),
    row("2025-01-01", "2025-06-30", 250, "q2", "2025-08-01"),
    row("2025-01-01", "2025-09-30", 450, "q3", "2025-11-01"),
    row("2025-01-01", "2025-12-31", 700, "k", "2026-02-10", "10-K"),
]


def store_with(tmp_path, *payloads, asof="2026-10-27"):
    s = Store(tmp_path / "f.db", AsOf.today())
    s.enable_facts()
    for p in payloads:
        s.add_facts(company_facts("TEST", p, "2023-01-01"))
    return Store(tmp_path / "f.db", AsOf.of(asof))


def values(quarters):
    return {q.period: (q.value / 1e6, q.derivation) for q in quarters}


def test_quarters_from_year_to_date(tmp_path):
    s = store_with(tmp_path, cf("NetCashProvidedByUsedInOperatingActivities", *YTD_OPERATING_CASH_FLOW))
    qs = derive(s, "TEST", "ocf", FLOW)
    assert values(qs) == {
        "Q1": (100, "direct"),
        "Q2": (150, "ytd_diff"),
        "Q3": (200, "ytd_diff"),
        "Q4": (250, "fy_minus_9m"),
        "FY": (700, "direct"),
    }
    assert [c["status"] for c in checks(s, "TEST", "ocf", FLOW, qs)] == ["pass"]
    q4 = next(q for q in qs if q.period == "Q4")
    assert q4.id == "q:TEST:ocf:2025Q4" and q4.filed == "2026-02-10" and len(q4.inputs) == 2


def test_leak_no_q4_before_the_10k(tmp_path):
    s = store_with(
        tmp_path, cf("NetCashProvidedByUsedInOperatingActivities", *YTD_OPERATING_CASH_FLOW), asof="2026-02-10"
    )
    assert "Q4" not in values(derive(s, "TEST", "ocf", FLOW))


def test_restatement_replaces_the_original_once_filed(tmp_path):
    restated = row("2025-01-01", "2025-03-31", 110, "q1-2026", "2026-05-01")
    payload = cf("NetCashProvidedByUsedInOperatingActivities", *YTD_OPERATING_CASH_FLOW, restated)
    before = store_with(tmp_path, payload, asof="2026-05-01")
    assert values(derive(before, "TEST", "ocf", FLOW))["Q1"][0] == 100
    after = Store(tmp_path / "f.db", AsOf.of("2026-05-02"))
    assert values(derive(after, "TEST", "ocf", FLOW))["Q1"][0] == 110


def test_one_concept_per_year(tmp_path):
    cash_flow = cf("ShareBasedCompensation", *YTD_OPERATING_CASH_FLOW)
    income = cf(
        "AllocatedShareBasedCompensationExpense",
        row("2025-04-01", "2025-06-30", 149, "q2", "2025-08-01"),
    )
    s = store_with(tmp_path, cash_flow, income)
    assert values(derive(s, "TEST", "sbc", TWO))["Q2"] == (150, "ytd_diff")


def test_inline_facts_keep_dimensions_and_company_concepts():
    html = """<html><body>
      <xbrli:context id="c1"><xbrli:period><xbrli:startDate>2026-04-01</xbrli:startDate>
        <xbrli:endDate>2026-06-30</xbrli:endDate></xbrli:period>
        <xbrli:segment><xbrldi:explicitMember dimension="us-gaap:StatementBusinessSegmentsAxis">uber:MobilityMember</xbrldi:explicitMember></xbrli:segment></xbrli:context>
      <xbrli:context id="c2"><xbrli:period><xbrli:instant>2026-06-30</xbrli:instant></xbrli:period></xbrli:context>
      <xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>
      <ix:nonFraction id="f1" name="us-gaap:Revenues" contextRef="c1" unitRef="usd" scale="6" decimals="-6">7,363</ix:nonFraction>
      <ix:nonFraction id="f2" name="bkng:DeferredMerchantBookings" contextRef="c2" unitRef="usd" scale="6">10,121</ix:nonFraction>
      <ix:nonFraction id="f3" name="us-gaap:Assets" contextRef="c2" unitRef="usd" scale="6">1</ix:nonFraction>
      <ix:nonFraction id="f4" name="us-gaap:OtherIncome" contextRef="c1" unitRef="usd" sign="-" format="ixt:fixed-zero">—</ix:nonFraction>
    </body></html>"""
    facts = {f.id.split(":")[-1]: f for f in inline_facts("T", html, "acc", "10-Q", "2026-08-05")}
    assert set(facts) == {"f1", "f2", "f4"}
    assert facts["f1"].value == pytest.approx(7363e6) and facts["f1"].dims == {
        "us-gaap:StatementBusinessSegmentsAxis": "uber:MobilityMember"
    }
    assert facts["f2"].start is None and facts["f2"].unit == "USD"
    assert facts["f4"].value == 0


def test_a_recast_year_reads_restated_not_fail(tmp_path):
    recast = [
        row("2025-01-01", "2025-06-30", 220, "q2-2026", "2026-08-01"),
        row("2025-04-01", "2025-06-30", 130, "q2-2026", "2026-08-01"),
    ]
    s = store_with(tmp_path, cf("NetCashProvidedByUsedInOperatingActivities", *YTD_OPERATING_CASH_FLOW, *recast))
    qs = derive(s, "TEST", "ocf", FLOW)
    assert {c["status"] for c in checks(s, "TEST", "ocf", FLOW, qs)} == {"restated"}
    assert next(q for q in qs if q.period == "Q3").restated
    assert not next(q for q in qs if q.period == "Q1").restated


REVENUE = {"kind": "flow", "concepts": ["Revenues"]}
BEFORE_RECLASS = [
    row("2025-01-01", "2025-03-31", 400, "q1", "2025-05-01"),
    row("2025-04-01", "2025-06-30", 500, "q2", "2025-08-01"),
    row("2025-01-01", "2025-06-30", 900, "q2", "2025-08-01"),
    row("2025-07-01", "2025-09-30", 550, "q3", "2025-11-01"),
    row("2025-01-01", "2025-09-30", 1450, "q3", "2025-11-01"),
    row("2025-01-01", "2025-12-31", 1850, "k", "2026-02-10", "10-K"),
    row("2026-01-01", "2026-03-31", 420, "q1-26", "2026-05-01"),
]
RECLASS_FILING = [
    row("2025-04-01", "2025-06-30", 450, "q2-26", "2026-08-01"),
    row("2025-01-01", "2025-06-30", 810, "q2-26", "2026-08-01"),
    row("2026-04-01", "2026-06-30", 470, "q2-26", "2026-08-01"),
    row("2026-01-01", "2026-06-30", 850, "q2-26", "2026-08-01"),
]


def test_reclass_puts_history_on_the_continuing_basis(tmp_path):
    s = store_with(tmp_path, cf("Revenues", *BEFORE_RECLASS, *RECLASS_FILING), asof="2026-08-02")
    since = reclassified_since(s, "TEST")
    assert since == "2026-08-01"
    assert values(derive(s, "TEST", "revenue", REVENUE)) == values(derive(s, "TEST", "revenue", REVENUE, None))
    qs = {(q.fiscal_year, q.period): q for q in derive(s, "TEST", "revenue", REVENUE, since)}
    assert qs[(2025, "Q2")].value / 1e6 == 450 and qs[(2025, "Q2")].derivation == "direct"
    assert qs[(2025, "Q1")].value / 1e6 == 360 and qs[(2025, "Q1")].derivation == "h1_minus_q2"
    assert qs[(2026, "Q1")].value / 1e6 == 380 and qs[(2026, "Q1")].derivation == "h1_minus_q2"
    assert qs[(2025, "Q3")].value / 1e6 == pytest.approx(495)
    assert qs[(2025, "Q3")].derivation == "direct, basis_estimated x0.900"


def test_no_reclass_before_the_restating_filing(tmp_path):
    s = store_with(tmp_path, cf("Revenues", *BEFORE_RECLASS, *RECLASS_FILING), asof="2026-08-01")
    assert reclassified_since(s, "TEST") is None
