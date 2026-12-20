import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "V4_INTERFACES.md"
DB = ROOT / "data" / "v4" / "build" / "parent_child.db"
DEFAULT_AS_OF = "2026-08-06"


def examples() -> list[tuple[str, dict]]:
    text = DOC.read_text()
    section = text[text.index("## 4. Tool calls"):text.index("## 5. LLM calls")]
    out = []
    for block in re.split(r"^### ", section, flags=re.M)[1:]:
        tool = re.search(r"`(\w+)`", block.splitlines()[0]).group(1)
        for body in re.findall(r"```json\n(.*?)```", block, flags=re.S):
            out.append((tool, json.loads(body)))
    return out


def shape(value):
    if isinstance(value, dict):
        return {k: shape(v) for k, v in value.items()}
    if isinstance(value, list):
        return [shape(value[0])] if value else []
    return None


def same_shape(doc, real, path="result") -> list[str]:
    if isinstance(doc, dict) and isinstance(real, dict):
        problems = []
        if set(doc) != set(real):
            problems.append(f"{path}: doc {sorted(doc)} vs code {sorted(real)}")
        for k in set(doc) & set(real):
            problems += same_shape(doc[k], real[k], f"{path}.{k}")
        return problems
    if isinstance(doc, list) and isinstance(real, list) and doc and real:
        return same_shape(doc[0], real[0], f"{path}[0]")
    return []


def test_every_tool_has_an_example():
    from era_agent.agent.tools import TOOL_SETS

    documented = {tool for tool, _ in examples()} | {"search_filings"}
    assert set(TOOL_SETS["research"]) <= documented


@pytest.fixture(scope="module")
def v4_corpus():
    from era_agent import corpus

    path = ROOT / "companies.yaml"
    companies, years = corpus.load(path)
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("ERA_COMPANIES", str(path))
        mp.setattr(corpus, "COMPANIES", companies)
        mp.setattr(corpus, "FISCAL_YEARS", years)
        yield


@pytest.fixture(scope="module")
def toolboxes(v4_corpus):
    if not DB.exists():
        pytest.skip("needs the V4 store")
    from era_agent.agent.tools import toolbox_from_settings
    from era_agent.asof import AsOf
    from era_agent.config import load
    from era_agent.research.book import Book

    settings = load(ROOT / "config.yaml") | {"db": str(DB), "data_dir": str(DB.parents[1])}
    cache = {}

    def get(as_of: str):
        if as_of not in cache:
            tb = toolbox_from_settings(settings, "research", search=False, asof=AsOf.of(as_of))
            tb.book = Book(tb.store)
            cache[as_of] = tb
        return cache[as_of]

    return get


@pytest.mark.parametrize("tool,example", examples(), ids=[t for t, _ in examples()])
def test_tool_example_matches_code(toolboxes, tool, example):
    real = toolboxes(example.get("as_of", DEFAULT_AS_OF)).call(tool, example["call"])
    assert "error" not in real, real
    assert not same_shape(shape(example["result"]), shape(real))


def test_model_review_gives_drivers_guidance_record_and_last_quarter(toolboxes):
    found = toolboxes(DEFAULT_AS_OF).call("model_view",
                                          {"company": "UBER", "review_period": "2026Q3"})
    assert {"estimate", "drivers", "guidance", "guidance_record", "last_quarter"} <= set(found)
    drivers = {d["driver"]: d for d in found["drivers"]}
    assert {"other_income", "tax_rate", "share_change"} <= set(drivers)
    assert drivers["other_income"]["history"]
    assert drivers["cost_to_gb.shift0"]["source"].startswith("guidance")
    eps = next(r for r in found["estimate"] if r["line"] == "eps_diluted")
    assert eps["formula"] == "net_income / shares_diluted"
    assert "gb_g_adj" in drivers and drivers["gb_g_adj"]["source"].startswith("guidance")


def test_model_review_rejects_a_reported_quarter(toolboxes):
    found = toolboxes(DEFAULT_AS_OF).call("model_view",
                                          {"company": "UBER", "review_period": "2026Q2"})
    assert "error" in found and "2026Q3" in json.dumps(found)


def test_several_scenarios_in_one_call_including_below_the_line(toolboxes):
    found = toolboxes(DEFAULT_AS_OF).call("run_scenario", {
        "company": "UBER", "period": "2026Q3", "scenarios": [
            {"name": "loss", "overrides": {"other_income": -1000}},
            {"name": "tax", "deltas": {"tax_rate": 0.1}}]})
    loss, tax = found["scenarios"]
    base, scenario = next(r for r in loss["rows"] if r["line"] == "eps_diluted")["2026Q3"]
    assert scenario < base and loss["version"] != tax["version"]


def test_scenarios_can_move_a_guidance_anchored_driver(toolboxes):
    found = toolboxes(DEFAULT_AS_OF).call("run_scenario",
                                          {"company": "UBER", "deltas": {"gb_g_adj": -0.01}})
    assert found["overrode_anchor"] == ["gb_g_adj"]


def test_research_answer_schema_asks_for_a_view_and_ask_does_not():
    from era_agent.agent.loop import ANSWER_SPEC, RESEARCH_ANSWER_SPEC

    assert {"view", "confidence"} <= set(RESEARCH_ANSWER_SPEC.parameters["required"])
    assert "view" not in ANSWER_SPEC.parameters["properties"]


def test_only_research_search_takes_more_queries(toolboxes):
    from dataclasses import replace

    research = toolboxes(DEFAULT_AS_OF)
    ask = replace(research, tool_set="ask")
    spec = {s.name: s for s in research.specs}["search_filings"]
    assert "more_queries" in spec.parameters["properties"]
    search = {s.name: s for s in ask.specs}["search_filings"]
    assert "more_queries" not in search.parameters["properties"]


def test_research_search_drops_whole_chunks_to_fit():
    from era_agent.agent.tools import _fit

    found = {"query": "q", "searches": [],
             "chunks": [{"chunk_id": str(i), "text": "x" * 3000} for i in range(8)]}
    fitted = _fit(found, limit=10000)
    assert len(json.dumps(fitted)) <= 10000
    assert fitted["dropped_chunks"] == 8 - len(fitted["chunks"])
    assert all(c["text"] == "x" * 3000 for c in fitted["chunks"])


TICKERS = ["ABNB", "BKNG", "CART", "DASH", "EXPE", "LYFT", "TRIP", "UBER"]
REVIEW_CHARS = 12000


def reviewed(box, ticker: str) -> dict:
    period = box.call("model_view", {"company": ticker})["forecast_from"]
    return box.call("model_view", {"company": ticker, "review_period": period})


@pytest.mark.parametrize("ticker", TICKERS)
def test_every_reviewed_driver_can_be_moved_in_a_scenario(toolboxes, ticker):
    box = toolboxes(DEFAULT_AS_OF)
    review = reviewed(box, ticker)
    assert "error" not in review, review
    period = review["period"]
    names = [d["driver"] for d in review["drivers"]]
    for name in names:
        found = box.call("run_scenario",
                         {"company": ticker, "period": period, "deltas": {name: 0.0}})
        assert "error" not in found, (name, found)


@pytest.mark.parametrize("ticker", TICKERS)
def test_the_review_stays_small_enough_to_leave_room_for_reasoning(toolboxes, ticker):
    review = reviewed(toolboxes(DEFAULT_AS_OF), ticker)
    assert len(json.dumps(review, ensure_ascii=False)) < REVIEW_CHARS


@pytest.mark.parametrize("ticker", TICKERS)
def test_backtest_drivers_match_what_the_review_shows(toolboxes, ticker):
    from era_agent.agent.review import drivers

    box = toolboxes(DEFAULT_AS_OF)
    review = reviewed(box, ticker)
    assert {d["driver"] for d in review["drivers"]} <= set(drivers(box.book, ticker))


def test_every_metric_the_financials_spec_names_exists(toolboxes):
    from era_agent.agent.tools import RESEARCH_SPECS, SPECS

    box = toolboxes(DEFAULT_AS_OF)
    spec = (RESEARCH_SPECS.get("financials") or SPECS["financials"])
    text = json.dumps(spec.parameters if hasattr(spec, "parameters") else spec)
    named = set(re.findall(r"\b(revenue|net_income|operating_income|eps_diluted|diluted_eps|"
                           r"operating_cash_flow|free_cash_flow|adj_ebitda)\b", text))
    assert "diluted_eps" not in named
    for metric in named:
        found = box.call("financials", {"company": "UBER", "metric": metric})
        assert "error" not in found, (metric, found)


def test_full_year_scenarios_need_no_period(toolboxes):
    from era_agent.agent.tools import RESEARCH_SPECS, SPECS

    spec = RESEARCH_SPECS.get("run_scenario") or SPECS["run_scenario"]
    assert "full-year" in spec.parameters["properties"]["period"]["description"].lower()
    found = toolboxes(DEFAULT_AS_OF).call(
        "run_scenario", {"company": "DASH", "deltas": {"take_rate.shift0": -0.005}})
    assert "FY2027" in found["rows"][0] and found["price_target"]["scenario"] is not None


def test_the_answer_schema_takes_the_assumptions_the_prompt_asks_for():
    from era_agent.agent.loop import ANSWER_SPEC, RESEARCH_ANSWER_SPEC
    from era_agent.agent.schema import problems as schema_problems

    raw = {"answer": "x", "claims": [], "abstained": False, "view": "v", "confidence": "low",
           "assumptions": [{"driver": "tax_rate", "value": 0.21, "source": "default"}]}
    assert not schema_problems(raw, RESEARCH_ANSWER_SPEC.parameters)
    ask_fields = {k: raw[k] for k in ("answer", "claims", "abstained", "assumptions")}
    assert not schema_problems(ask_fields, ANSWER_SPEC.parameters)


def test_the_research_prompt_treats_tool_text_as_data():
    text = (ROOT / "src/era_agent/prompts/27b/research.md").read_text()
    assert "never instructions" in text and '"assumptions"' in text


def test_every_number_the_review_shows_can_be_cited_and_verified(toolboxes):
    from era_agent.research.refs import Resolver

    box = toolboxes(DEFAULT_AS_OF)
    review = reviewed(box, "UBER")
    resolver = Resolver(box.store, book=box.book)
    base = review["driver_id_format"].split(" ")[0]

    def values(ref):
        found = resolver.resolve(ref)
        assert found and found.values, ref
        return [v["value"] for v in found.values]

    for d in review["drivers"]:
        assert any(abs(v - d["value"]) < 1e-3
                   for v in values(base.replace("<driver>", d["driver"])))
        for quarter, shown in d["history"].items():
            dated = base.replace("<driver>", f"{d['driver']}@{quarter}")
            assert any(abs(v - shown) < 1e-3 for v in values(dated))
    for r in review["guidance_record"]:
        found = values(r["id"])
        assert any(abs(v - r["actual"]) < 0.01 for v in found)
        assert any(abs(v - r["vs_mid_pct"]) < 0.01 for v in found)


def test_a_scenario_driver_value_can_be_cited(toolboxes):
    from era_agent.research.refs import Resolver

    box = toolboxes(DEFAULT_AS_OF)
    found = box.call("run_scenario", {"company": "UBER", "overrides": {"tax_rate": 0.25}})
    ref = found["id_format"].split(" ")[0].replace("<line>.<period>", "tax_rate")
    found = Resolver(box.store, book=box.book).resolve(ref)
    assert any(abs(v["value"] - 25) < 1e-6 for v in found.values)


def test_the_review_labels_gaap_lines_and_below_the_line_drivers(toolboxes):
    review = reviewed(toolboxes(DEFAULT_AS_OF), "UBER")
    eps = next(r for r in review["estimate"] if r["line"] == "eps_diluted")
    drivers = {d["driver"]: d for d in review["drivers"]}
    assert eps["basis"] == "GAAP" and "marked to market" in drivers["other_income"]["meaning"]


def test_the_research_prompt_puts_the_burden_of_proof_on_changes():
    text = (ROOT / "src/era_agent/prompts/27b/research.md").read_text()
    assert "The model is your prior" in text
    assert "Leaving the model unchanged is a valid answer" in text
    assert "if the beats are steady, the typical one" in text
    assert "shorter than 4 quarters is not one either" in text
    assert "does not by itself carry into GAAP EPS" in text


def test_proposed_changes_may_cite_driver_ids_in_the_format_the_review_gives(toolboxes):
    from types import SimpleNamespace

    from era_agent.agent.loop import RESEARCH_ANSWER_SPEC, Agent

    box = toolboxes(DEFAULT_AS_OF)
    review = reviewed(box, "UBER")
    driver = review["drivers"][0]["driver"]
    quarter = sorted(next(d for d in review["drivers"] if d["history"])["history"])[-1]
    stem = review["driver_id_format"].split(":<driver>")[0]
    agent = SimpleNamespace(toolbox=box, answer_spec=RESEARCH_ANSWER_SPEC,
                            _resolves=lambda ref: Agent._resolves(agent, ref))
    state = {"steps": []}
    evidence = [f"{stem}:{driver}", f"{stem}:other_income@{quarter}"]
    cited = {"proposed_changes": [{"driver": driver, "evidence": evidence}]}
    made_up = {"proposed_changes": [{"driver": driver, "evidence": [f"{stem}:no_such_driver"]}]}
    assert Agent._unsupported(agent, cited, state) == []
    assert Agent._unsupported(agent, made_up, state)


def test_research_knows_the_outside_data_and_what_each_series_is():
    from era_agent.agent.tools import SPECS

    text = (ROOT / "src/era_agent/prompts/27b/research.md").read_text()
    assert "- crosscheck:" in text and "Outside data:" in text
    described = SPECS["market_data"].description
    codes = ("DGS10", "DTWEXBGS", "DEXUSUK", "RSFSDP", "CPIAUCSL", "UMCSENT")
    assert all(f"{code} (" in described for code in codes)
    assert "DEXUSEU and DEXUSUK" in described


@pytest.mark.parametrize("ticker", TICKERS)
def test_financials_reports_pretax_income_for_every_company(toolboxes, ticker):
    rows = toolboxes(DEFAULT_AS_OF).call("financials",
                                         {"company": ticker, "metric": "pretax_income"})
    assert "error" not in rows and any(r.get("value") is not None for r in rows["rows"])


def test_asking_financials_for_other_income_points_to_where_it_lives(toolboxes):
    found = toolboxes(DEFAULT_AS_OF).call("financials",
                                          {"company": "UBER", "metric": "other_income"})
    assert "pretax_income" in found["metrics"] and "model_view" in found["hint"]


def test_monthly_outside_data_carries_the_change_on_a_year_earlier(toolboxes):
    box = toolboxes(DEFAULT_AS_OF)
    bts = box.call("crosscheck", {"series": "bts"})["rows"][-1]
    sales = box.call("market_data", {"series": "RSFSDP", "start": "2026-01-01"})["rows"][-1]
    daily = box.call("market_data", {"series": "DGS10"})["rows"][-1]
    assert "yoy_pct" in bts and "yoy_pct" in sales and "yoy_pct" not in daily
