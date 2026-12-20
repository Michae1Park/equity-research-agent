import json
from dataclasses import dataclass

from era_agent.agent.schema import problems, public, strict
from era_agent.agent.sec import SecData, SecError
from era_agent.asof import AsOf
from era_agent.corpus import resolve_company
from era_agent.generation.calculator import OPERATIONS, CalculatorError, calculate
from era_agent.models import ToolSpec
from era_agent.numbers import hundredths
from era_agent.retrieval.search import SubQuestionRetriever
from era_agent.store import ChunkRecord, Store, period_parts
from era_agent.telemetry import logged_tool

UNSET_WHEN_ZERO = {"other_income"}
COMPANY = {"type": "string", "description": "Ticker or name, e.g. AAPL or Apple"}
YEARS = {"type": "array", "items": {"type": "integer"}, "description": "Fiscal years (10-Ks)"}
PERIOD_KEY = {
    "type": "string",
    "x-pattern": r"FY\d{4}E?|\d{4}(Q[1-4]|E|-H1|-9M)?",
    "x-form": "one period per item: a quarter 2026Q2, a fiscal year FY2025, a forecast year "
              "2027E, or 2025-H1 / 2025-9M",
}
QUARTER_KEY = {**PERIOD_KEY, "x-pattern": r"\d{4}Q[1-4]"}
NUMBER_MAP = {"type": "object", "additionalProperties": {"type": "number"}}
MONTH = {"type": "string", "x-pattern": r"\d{4}-\d{2}", "x-form": "YYYY-MM",
         "description": "YYYY-MM"}
PERIODS = {
    "type": "array",
    "items": PERIOD_KEY,
    "description": "Period keys, e.g. 2026Q2 or FY2025 (default: the latest eight)",
}
CALC_OPS = [*OPERATIONS, "sum"]
MAX_ROWS = 40
MAX_SCENARIOS = 3
MAX_QUERIES = 3
SEARCH_CHARS = 14000

SPECS = {
    "search_filings": ToolSpec(
        "search_filings",
        "Search the 10-K excerpts in the corpus. Name the companies (companies, or in the "
        'query; ["all"] for every company) and, if you know them, the fiscal years. Runs one '
        "search per company and filing and interleaves the results, so a comparison gets "
        "chunks from every company. Returns chunks with their IDs to cite.",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "What to find, e.g. 'total net sales'"},
                "companies": {
                    "type": "array",
                    "items": COMPANY,
                    "description": 'Companies to search; ["all"] for every company',
                },
                "fiscal_years": YEARS,
                "k": {"type": "integer", "description": "Chunks in all (default 8, max 16)"},
            },
            "required": ["query"],
        },
    ),
    "calculator": ToolSpec(
        "calculator",
        "Do arithmetic exactly. Give either a named op with its input names (pct_change: old, "
        "new; cagr: start, end, years; ratio: numerator, denominator; percent_of: part, total; "
        "difference: a, b; sum: any names), e.g. {\"op\": \"pct_change\", \"inputs\": {\"old\": "
        "9917, \"new\": 12241}}, or an expression over named inputs, e.g. {\"expression\": "
        "\"(a - b) / b * 100\", \"inputs\": {\"a\": 4412, \"b\": 4060}}. One result per call. "
        "For reported figures only: not for projections or forecasts.",
        {
            "type": "object",
            "properties": {
                "op": {"type": "string", "enum": CALC_OPS,
                       "description": "A named op; leave out when you give an expression"},
                "expression": {"type": "string",
                               "description": "Arithmetic over the input names; leave out with op"},
                "inputs": {"type": "object", "additionalProperties": {"type": "number"},
                           "description": "Input name → number; a named op needs exactly its "
                                          "names"},
            },
            "required": ["inputs"],
        },
    ),
    "xbrl_facts": ToolSpec(
        "xbrl_facts",
        "SEC XBRL financial data a company tagged in one 10-K: the values of one concept "
        "(e.g. us-gaap:Revenues, us-gaap:NetIncomeLoss, us-gaap:ResearchAndDevelopmentExpense) "
        "for the filing's year and the prior years it shows. Works for any SEC registrant. "
        "An unknown concept returns candidate concept names. Cite a value by its xbrl_id.",
        {
            "type": "object",
            "properties": {
                "company": COMPANY,
                "concept": {"type": "string", "description": "e.g. us-gaap:NetIncomeLoss"},
                "fiscal_year": {"type": "integer", "description": "The 10-K's fiscal year"},
            },
            "required": ["company", "concept", "fiscal_year"],
        },
    ),
    "edgar_filings": ToolSpec(
        "edgar_filings",
        "SEC EDGAR filing metadata for any registrant: which filings of a form exist, with "
        "filing dates, period ends, accession numbers and links. No financial data.",
        {
            "type": "object",
            "properties": {
                "company": COMPANY,
                "form": {"type": "string", "description": "e.g. 10-K (default), 10-Q, 8-K"},
                "fiscal_year": {"type": "integer"},
            },
            "required": ["company"],
        },
    ),
}

SPECS |= {
    "financials": ToolSpec(
        "financials",
        "Reported financial lines of a company by quarter and full year, from its XBRL "
        "filings: revenue, operating_income, pretax_income, income_tax, net_income, eps_diluted, "
        "interest_income, operating_cash_flow and the others listed on an unknown metric. "
        "Non-operating income (other income) is pretax_income minus operating_income. A quarter "
        "the filings don't report on its own (usually Q4) comes with the cumulative figures to "
        "compute it from (FY, 9M, H1). Values in USD (per share: USD/shares). Cite a value by its "
        "id.",
        {
            "type": "object",
            "properties": {
                "company": COMPANY,
                "metric": {"type": "string", "description": "e.g. revenue"},
                "periods": PERIODS,
            },
            "required": ["company", "metric"],
        },
    ),
    "company_kpis": ToolSpec(
        "company_kpis",
        "Operating KPIs from a company's earnings releases (gross bookings, trips, room "
        "nights, orders, active riders, ...) by quarter and segment, each with the release "
        "chunk and quote it came from. No metric: the KPIs the company reports. Cite a value "
        "by its id.",
        {
            "type": "object",
            "properties": {
                "company": COMPANY,
                "metric": {"type": "string", "description": "e.g. gross_bookings"},
                "segment": {"type": "string", "description": "e.g. mobility (default: all)"},
                "periods": PERIODS,
            },
            "required": ["company"],
        },
    ),
    "guidance": ToolSpec(
        "guidance",
        "A company's outlook from its earnings releases: low and high, basis (level, "
        "growth_yoy, margin), the period it targets and the release it was issued in, and the "
        "actual once that period has reported. Cite a range by its id.",
        {
            "type": "object",
            "properties": {
                "company": COMPANY,
                "metric": {"type": "string", "description": "e.g. adj_ebitda (default: all)"},
                "periods": {**PERIODS, "description": "Target periods, e.g. 2026Q3, FY2026"},
            },
            "required": ["company"],
        },
    ),
    "filings": ToolSpec(
        "filings",
        "Which 10-Ks, 10-Qs and earnings releases (ER) of a company are in the corpus, with "
        "periods, filing dates and accession numbers. No financial data.",
        {
            "type": "object",
            "properties": {
                "company": COMPANY,
                "form": {"type": "string",
                         "description": "10-K, 10-Q, ER or DEF14A (default: all)"},
            },
            "required": ["company"],
        },
    ),
    "market_data": ToolSpec(
        "market_data",
        "Daily closing prices of a company's stock (or SPY), or a macro series: DGS10 (10-year "
        "Treasury yield, percent), DTWEXBGS (broad trade-weighted US dollar index; higher means a "
        "stronger dollar), DEXUSEU and DEXUSUK (US dollars per euro and per pound, daily; higher "
        "means a weaker dollar against them), RSFSDP (US retail sales at food services and "
        "drinking places, USD millions, monthly), CPIAUCSL (consumer price index, monthly), "
        "UMCSENT (University of Michigan consumer sentiment, monthly). Gives the last close "
        "on or before each date asked for, or the series over a range. Cite a value by its id.",
        {
            "type": "object",
            "properties": {
                "company": COMPANY,
                "series": {"type": "string", "description": "A macro series, e.g. DGS10"},
                "dates": {"type": "array", "items": {"type": "string"},
                          "description": "YYYY-MM-DD (default: the latest)"},
                "start": {"type": "string", "description": "YYYY-MM-DD: a range from here"},
            },
        },
    ),
}

ASK_SPECS = {
    "search_filings": ToolSpec(
        "search_filings",
        "Search the text of the filings: 10-Ks, 10-Qs and earnings releases (ER). Name the "
        'companies (companies, or in the query; ["all"] for every company) and, if you know '
        "them, the periods and forms. Runs one search per company and interleaves the results, "
        "so a comparison gets chunks from every company. Returns chunks with their IDs to cite.",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "What to find, e.g. 'take rate'"},
                "companies": {
                    "type": "array",
                    "items": COMPANY,
                    "description": 'Companies to search; ["all"] for every company',
                },
                "periods": {**PERIODS, "description": "Period keys, e.g. 2026Q2 or FY2025"},
                "forms": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["10-K", "10-Q", "ER", "DEF14A"]},
                    "description": "Forms to search (default: all)",
                },
                "k": {"type": "integer", "description": "Chunks in all (default 8, max 16)"},
            },
            "required": ["query"],
        },
    ),
}

RESEARCH_SPECS = {
    "search_filings": ToolSpec(
        "search_filings",
        ASK_SPECS["search_filings"].description + " To look for several things at once (reasons, "
        "risks, one-off items), add up to 2 more_queries: one call runs them all.",
        {**ASK_SPECS["search_filings"].parameters,
         "properties": {**ASK_SPECS["search_filings"].parameters["properties"],
                        "more_queries": {"type": "array", "items": {"type": "string"},
                                         "description": "Up to 2 more things to find in the same "
                                                        "companies and periods"}}},
    ),
}

SPECS |= {
    "model_view": ToolSpec(
        "model_view",
        "Our model of a company as of today: history and forecast (quarters and fiscal years) "
        "of its main lines, the assumptions behind the forecast (each driver's value, default "
        "and whether guidance anchors it) and its exceptions. Give review_period (a forecast "
        "quarter) to also get, in the same call, everything needed to question that quarter's "
        "estimate: each line's estimate with its formula and the year-ago actual, every driver "
        "you can change with its value, source, bounds and 8-quarter history (other_income, "
        "tax_rate and share_change drive EPS below operating income), the company's guidance "
        "for the quarter beside ours, its record of actuals against past guidance, and last "
        "quarter's estimate vs. actual. Cite a value by the id pattern the result gives.",
        {
            "type": "object",
            "properties": {
                "company": COMPANY,
                "lines": {"type": "array", "items": {"type": "string"},
                          "description": "Model lines (default: the main ones)"},
                "periods": {**PERIODS, "description": "e.g. 2026Q3, FY2027 (default: recent "
                            "quarters, the forecast and its fiscal years)"},
                "review_period": {**QUARTER_KEY, "x-form": "a quarter, e.g. 2026Q3",
                                  "description": "A forecast quarter to review in depth, "
                                                 "e.g. 2026Q3"},
            },
            "required": ["company"],
        },
    ),
    "run_scenario": ToolSpec(
        "run_scenario",
        "Rerun a company's model with changed drivers: give each driver's new value, or a "
        "change from the base (deltas). Returns the changed lines (2026E, 2027E, and the "
        "quarter in period), the price target and rating against the base, with ids. To test "
        "several views at once, give up to 3 named scenarios in one call. An unknown driver "
        "returns the valid ones. Growth drivers (.g0), take-rate or margin changes (.shift0) and "
        "tax_rate are fractions: a take rate 50 bps lower is a delta of -0.005; other_income is "
        "USD millions per quarter. Changing a driver that guidance anchors replaces the anchor; "
        "overrode_anchor lists those, so say the scenario departs from guidance.",
        {
            "type": "object",
            "properties": {
                "company": COMPANY,
                "overrides": {"type": "object", "additionalProperties": {"type": "number"},
                              "description": "driver → new value"},
                "deltas": {"type": "object", "additionalProperties": {"type": "number"},
                           "description": "driver → change from the base value"},
                "scenarios": {"type": "array", "items": {
                    "type": "object",
                    "properties": {"name": {"type": "string"},
                                   "overrides": NUMBER_MAP, "deltas": NUMBER_MAP},
                    "required": ["name"]},
                    "description": "Up to 3 named scenarios, each with overrides or deltas; "
                                   "instead of the top-level ones"},
                "period": {**QUARTER_KEY, "x-form": "a quarter, e.g. 2026Q3",
                           "description": "Optional: one forecast quarter to report besides the "
                                          "full years, e.g. 2026Q3. Full-year columns (FY2026, "
                                          "FY2027) are always returned; leave this out for a "
                                          "full-year question."},
            },
            "required": ["company"],
        },
    ),
    "compare_peers": ToolSpec(
        "compare_peers",
        "One metric across companies at today's as-of, from our models: a model line in a "
        "period (revenue, adj_ebitda, adj_ebitda_margin, eps_diluted, free_cash_flow, take_rate…"
        " in the target year by default: the year after the as-of) or a valuation output "
        "(ev_to_ebitda, ev_to_ebitda_less_sbc, pe, fcf_yield, price_target, return, rating). Each "
        "row lists the key assumptions behind that company's number.",
        {
            "type": "object",
            "properties": {
                "metric": {"type": "string"},
                "companies": {"type": "array", "items": COMPANY,
                              "description": 'Companies (default: all eight); ["all"] too'},
                "period": {"type": "string",
                           "description": "For a model line, e.g. FY2028 (default: the target "
                           "year, the year after the as-of)"},
            },
            "required": ["metric"],
        },
    ),
    "variance_review": ToolSpec(
        "variance_review",
        "Our estimate for a reported quarter (made the day after the previous quarter's "
        "release) against the actual, line by line, with the revenue bridge: how much of the "
        "miss came from volume, from value per unit, and from the take rate.",
        {
            "type": "object",
            "properties": {"company": COMPANY,
                           "period": {**QUARTER_KEY, "x-form": "a quarter, e.g. 2026Q2",
                                      "description": "A reported quarter, e.g. 2026Q2"}},
            "required": ["company", "period"],
        },
    ),
}

SPECS["research_report"] = ToolSpec(
    "research_report",
    "Our own published estimates: the latest saved research report on a company made before "
    "today (or on or before a given date), with its estimates (2026E, 2027E, … and forecast "
    "quarters), price target, rating and review status (draft = not yet approved by the "
    "senior analyst). Use it for any question about our estimates, price target or rating. "
    "Cite each figure by its id.",
    {
        "type": "object",
        "properties": {
            "company": COMPANY,
            "lines": {"type": "array", "items": {"type": "string"},
                      "description": "Model lines, e.g. revenue, adj_ebitda, eps_diluted "
                      "(default: the main ones)"},
            "periods": {**PERIODS, "description": "e.g. FY2027, 2026Q3 (default: the report's "
                        "forecast fiscal years)"},
            "as_of": {"type": "string", "description": "YYYY-MM-DD: the latest report made on or "
                      "before it (default: the latest before today)"},
        },
        "required": ["company"],
    },
)

SPECS["crosscheck"] = ToolSpec(
    "crosscheck",
    "Outside data that tests the companies' KPIs, monthly: NYC TLC high-volume for-hire trips "
    "by company (Uber, Lyft; New York City only) and BTS US airline passengers (total, "
    "domestic, international). Each value has the date it became public; a coverage note says "
    "what the series can and cannot show. Cite a value by its id.",
    {
        "type": "object",
        "properties": {
            "series": {"type": "string", "enum": ["tlc", "bts"],
                       "description": "tlc (with companies) or bts (airline passengers)"},
            "companies": {"type": "array", "items": COMPANY, "description": "For tlc"},
            "start": {**MONTH, "description": "YYYY-MM (default: the latest year)"},
            "end": MONTH,
        },
        "required": ["series"],
    },
)
def _yoy(value: float, year_ago: float | None) -> dict:
    return {"yoy_pct": _round((value / year_ago - 1) * 100)} if year_ago else {}


TLC_CODES = {"UBER": "HV0003", "LYFT": "HV0005"}
COVERAGE = {
    "tlc": "NYC only, trips completed by each license; a directional check on Mobility "
           "volume, not a company total. TLC publishes about two months after the month.",
    "bts": "All US airlines' passengers, not any one company's bookings; BTS publishes about "
           "three months after the month (publish dates estimated).",
}

TOOL_GROUPS = {
    "text": ("search_filings",),
    "calc": ("calculator",),
    "sec": ("xbrl_facts", "edgar_filings"),
    "facts": ("financials", "company_kpis", "guidance", "filings"),
    "market": ("market_data", "crosscheck"),
    "reports": ("research_report",),
    "model": ("model_view", "run_scenario", "compare_peers", "variance_review"),
}
GROUP_SETS = {
    "text": ("text", "calc"),
    "full": ("text", "calc", "sec"),
    "ask": ("text", "calc", "facts", "market", "reports"),
    "research": ("text", "calc", "facts", "market", "reports", "model"),
}
TOOL_SETS = {name: sum((TOOL_GROUPS[g] for g in groups), ()) for name, groups in GROUP_SETS.items()}


@dataclass
class Toolbox:
    store: Store
    search: SubQuestionRetriever | None
    sec: SecData | None
    tool_set: str = "full"
    book: object | None = None

    @property
    def asof(self) -> AsOf:
        return self.store.asof

    @property
    def specs(self) -> list[ToolSpec]:
        return [ToolSpec(s.name, s.description, public(s.parameters))
                for s in map(self._spec, TOOL_SETS[self.tool_set])]

    def _spec(self, name: str) -> ToolSpec:
        v4 = self.tool_set in ("ask", "research")
        spec = ((RESEARCH_SPECS if self.tool_set == "research" else {}).get(name)
                or (ASK_SPECS if v4 else {}).get(name) or SPECS[name])
        return ToolSpec(spec.name, spec.description, strict(spec.parameters))

    @logged_tool
    def call(self, name: str, arguments: dict) -> dict:
        if name not in TOOL_SETS[self.tool_set]:
            return tool_error("unknown_tool", f"unknown tool {name!r}",
                              f"call one of {list(TOOL_SETS[self.tool_set])}")
        spec = self._spec(name)
        given = arguments if isinstance(arguments, dict) else {}
        arguments = _coerce(given, spec.parameters["properties"])
        found = problems(arguments, spec.parameters)
        if found:
            return tool_error("bad_arguments", "; ".join(found),
                              f"fix the arguments to match the {name} schema")
        try:
            result = getattr(self, name)(**arguments)
        except (TypeError, AttributeError) as e:
            return tool_error("bad_arguments", f"bad arguments for {name}: {e}")
        except CalculatorError as e:
            return tool_error("calculation_error", str(e), _calculator_hint(arguments))
        except (SecError, ValueError) as e:
            return tool_error("invalid_request", str(e))
        if isinstance(result, dict) and isinstance(result.get("error"), str):
            message = result.pop("error")
            return tool_error("not_found", message) | result
        return result


    def search_filings(
        self,
        query: str,
        companies: list[str] | None = None,
        fiscal_years: list[int] | None = None,
        k: int = 8,
        periods: list[str] | None = None,
        forms: list[str] | None = None,
        more_queries: list[str] | None = None,
    ) -> dict:
        if more_queries:
            queries = [query, *more_queries[:MAX_QUERIES - 1]]
            share = max(1, min(int(k), 16) // len(queries))
            results = [self.search_filings(q, companies, fiscal_years, share, periods, forms)
                       for q in queries]
            failed = next((r for r in results if "error" in r), None)
            if failed:
                return failed
            seen, chunks = set(), []
            for r in results:
                for c in r["chunks"]:
                    key = c.get("chunk_id") or json.dumps(c, sort_keys=True)
                    if key not in seen:
                        seen.add(key)
                        chunks.append(c | {"query": r["query"]})
            searches = [s for r in results for s in r["searches"]]
            return _fit({"queries": queries, "searches": searches, "chunks": chunks})
        if self.search is None:
            return {"error": "search is not available"}
        k = max(1, min(int(k), 16))
        if [c.lower() for c in companies or []] == ["all"]:
            tickers, unknown = sorted({f.ticker for f in self.store.filings()}), []
        else:
            tickers, unknown = self._tickers(companies or [])
        if unknown:
            return {"error": f"not in the corpus: {unknown}", "corpus": self._corpus()}
        years = [int(y) for y in fiscal_years] if fiscal_years else None
        subs = self.search.decomposer.decompose(query, tickers, years)
        if any(sub.ticker is None for sub in subs):
            return {
                "error": 'name the companies to search: pass companies (or ["all"]), '
                "or name them in the query",
                "corpus": self._corpus(),
            }
        if self.tool_set in ("ask", "research"):
            for p in periods or []:
                period_parts(p)
            result = self.search.search(query, k, tickers, None, periods or None, forms or None)
            fit = _fit if self.tool_set == "research" else (lambda found: found)
            return fit({
                "query": query,
                "searches": [
                    {"query": s.query, "company": s.ticker}
                    | ({"periods": periods} if periods else {})
                    for s in result.searches
                ],
                "chunks": [ask_chunk_view(c) for c in result.chunks],
            })
        result = self.search.search(query, k, tickers, years)
        return {
            "query": query,
            "searches": [
                {"query": s.query, "company": s.ticker, "fiscal_years": s.fiscal_years}
                for s in result.searches
            ],
            "chunks": [chunk_view(c) for c in result.chunks],
        }

    def _tickers(self, names: list[str]) -> tuple[list[str], list[str]]:
        corpus = {f.ticker for f in self.store.filings()}
        tickers, unknown = [], []
        for name in names:
            company = resolve_company(name)
            if company and company.ticker in corpus:
                tickers.append(company.ticker)
            else:
                unknown.append(name)
        return list(dict.fromkeys(tickers)), unknown

    def _corpus(self) -> list[str]:
        return [f"{f.ticker} FY{f.fiscal_year}" for f in self.store.filings()]


    def calculator(
        self, inputs: dict, op: str | None = None, expression: str | None = None
    ) -> dict:
        if op == "expression":
            op = None
        result = calculate(op, expression, inputs)
        return {"result": result.result, "formula": result.formula, "inputs": result.inputs}


    def xbrl_facts(self, company: str, concept: str, fiscal_year: int) -> dict:
        if self.sec is None:
            return {"error": "SEC data is not available"}
        return self.sec.xbrl_facts(company, concept, int(fiscal_year))

    def edgar_filings(self, company: str, form: str = "10-K", fiscal_year: int | None = None):
        if self.sec is None:
            return {"error": "SEC data is not available"}
        return self.sec.filings(company, form, int(fiscal_year) if fiscal_year else None)


    def _ticker(self, company: str) -> str:
        tickers, unknown = self._tickers([company])
        if unknown:
            raise ValueError(f"not in the corpus: {company!r}; companies: {self._companies()}")
        return tickers[0]

    def _companies(self) -> list[str]:
        return sorted({f.ticker for f in self.store.filings()})

    def financials(self, company: str, metric: str, periods: list[str] | None = None) -> dict:
        from era_agent.facts.quarters import cumulative, derive, metrics

        ticker, specs = self._ticker(company), metrics()
        if metric not in specs:
            hint = ({"hint": "other income is pretax_income minus operating_income; its history as "
                             "our model defines it is the other_income driver in model_view with "
                             "review_period"}
                    if "other" in metric or "nonoperating" in metric else {})
            return {"error": f"unknown metric {metric!r}", "metrics": sorted(specs)} | hint
        quarters = derive(self.store, ticker, metric, specs[metric])
        reported = {(q.fiscal_year, q.period): q for q in quarters if q.derivation in REPORTED}
        reported |= {(q.fiscal_year, q.period): q
                     for q in cumulative(self.store, ticker, metric, specs[metric])}

        def row(q) -> dict:
            return ({"id": q.id, "period": _key(q), "value": _round(q.value), "unit": q.unit}
                    | ({"restated": True} if q.restated else {}))

        def unreported(q) -> dict:
            inputs = [reported.get((q.fiscal_year, p)) for p in UNREPORTED_INPUTS[q.period]]
            return {"period": _key(q), "value": None, "note": UNREPORTED_NOTE,
                    "inputs": [row(x) for x in inputs if x]}

        rows = [row(q) if q.derivation in REPORTED else unreported(q) for q in quarters]
        if periods:
            listed = {r["period"] for r in rows}
            rows += [row(q) for q in reported.values() if _key(q) not in listed]
        return {"company": ticker, "metric": metric} | _pick(rows, periods)

    def company_kpis(
        self,
        company: str,
        metric: str | None = None,
        segment: str | None = None,
        periods: list[str] | None = None,
    ) -> dict:
        from era_agent.research.refs import kpi_id

        ticker = self._ticker(company)
        rows = self.store.kpis(ticker, metric)
        if not rows:
            reported = sorted({r["metric"] for r in self.store.kpis(ticker)})
            return {"error": f"no KPI {metric!r} for {ticker}", "kpis": reported}
        latest = {(r["metric"], r["segment"], r["period"]): r for r in rows}
        out = [
            {"id": kpi_id(ticker, r["metric"], r["segment"], r["period"]), "period": r["period"],
             "metric": r["metric"], "segment": r["segment"], "value": _round(r["value"]),
             "unit": r["unit"], "chunk_id": r["chunk_id"], "quote": r["quote"]}
            for r in latest.values()
            if segment is None or r["segment"] == segment
        ]
        return {"company": ticker} | _pick(out, periods)

    def guidance(
        self, company: str, metric: str | None = None, periods: list[str] | None = None
    ) -> dict:
        from era_agent.research.refs import Resolver, guide_id, kpi_id

        ticker = self._ticker(company)
        rows = self.store.guidance(ticker, metric)
        if not rows:
            given = sorted({r["metric"] for r in self.store.guidance(ticker)})
            return {"error": f"no guidance {metric!r} for {ticker}", "guided": given}
        resolver, out = Resolver(self.store), []
        for r in rows:
            actual = r["basis"] == "level" and resolver.resolve(
                kpi_id(ticker, r["metric"], r["segment"], r["target_period"])
            )
            out.append(
                {"id": guide_id(ticker, r["metric"], r["segment"], r["target_period"]),
                 "period": r["target_period"], "metric": r["metric"], "segment": r["segment"],
                 "low": _round(r["low"]), "high": _round(r["high"]),
                 "unit": r["unit"], "basis": r["basis"],
                 "issued_in": r["issued_in"], "chunk_id": r["chunk_id"], "quote": r["quote"]}
                | ({"actual": _round(actual.values[0]["value"]), "actual_id": actual.ref.id}
                   if actual else {})
            )
        return {"company": ticker} | _pick(out, periods)

    def filings(self, company: str, form: str | None = None) -> dict:
        ticker = self._ticker(company)
        rows = [
            {"form": f.form, "period": f"FY{f.fiscal_year}" if f.fiscal_period == "FY"
             else f"{f.fiscal_year}{f.fiscal_period}", "period_end_date": f.period_end_date,
             "filing_date": f.filing_date, "accession_no": f.accession_no, "id": f.accession_no}
            for f in self.store.filings()
            if f.ticker == ticker and (form is None or f.form == form.upper())
        ]
        rows.sort(key=lambda r: r["filing_date"])
        return {"company": ticker, "filings": rows[-MAX_ROWS:], "total": len(rows)}

    def market_data(
        self,
        company: str | None = None,
        series: str | None = None,
        dates: list[str] | None = None,
        start: str | None = None,
    ) -> dict:
        if bool(company) == bool(series):
            return {"error": "give a company or a macro series, not both"}
        if company:
            ticker = "SPY" if company.upper() == "SPY" else self._ticker(company)
            name, prefix, unit = f"px:{ticker}:close", f"px:{ticker}", "USD"
        else:
            name, prefix, unit = f"macro:{series.upper()}", f"macro:{series.upper()}", ""
        points = self.store.series(name)
        if not points:
            return {"error": f"no data for {name}"}
        if start:
            chosen = [p for p in points if p[0] >= start]
        else:
            chosen = [
                next((p for p in reversed(points) if p[0] <= d), None) for d in dates
            ] if dates else [points[-1]]
        monthly = series is not None and len({d[:7] for d, _ in points[-24:]}) == len(points[-24:])
        values = dict(points)
        rows = [
            {"id": f"{prefix}:{d}", "date": d, "value": _round(v)}
            | (_yoy(v, values.get(f"{int(d[:4]) - 1}{d[4:]}")) if monthly else {})
            for d, v in filter(None, chosen)
        ]
        return {"series": name, "unit": unit} | _cap(rows)


    def crosscheck(self, series: str, companies: list[str] | None = None,
                   start: str | None = None, end: str | None = None) -> dict:
        series = series.lower()
        if series == "tlc":
            tickers, unknown = self._tickers(companies or ["UBER", "LYFT"])
            missing = [t for t in tickers if t not in TLC_CODES] + unknown
            if missing:
                return {"error": f"TLC covers Uber and Lyft only, not {missing}"}
            names = {f"cc:tlc:{TLC_CODES[t]}": t for t in tickers}
        elif series == "bts":
            names = {f"cc:bts:{n}": n for n in ("airline_passengers",
                                                "airline_passengers_domestic",
                                                "airline_passengers_international")}
        else:
            return {"error": "series: tlc or bts"}
        rows = []
        for name, label in names.items():
            points = self.store.series(name)
            if start or end:
                points = [p for p in points if (not start or p[0][:7] >= start)
                          and (not end or p[0][:7] <= end)]
            else:
                points = points[-12:]
            values = dict(self.store.series(name))
            rows += [{"id": f"{name}:{d}", "series": label, "month": d[:7], "value": _round(v)}
                     | _yoy(v, values.get(f"{int(d[:4]) - 1}{d[4:]}"))
                     for d, v in points]
        return {"series": series, "coverage": COVERAGE[series], "unit": "trips" if series ==
                "tlc" else "passengers"} | _cap(rows)


    def research_report(self, company: str, lines: list[str] | None = None,
                        periods: list[str] | None = None, as_of: str | None = None) -> dict:
        from era_agent.research.book import saved_line, saved_version, valuation_field

        ticker = self._ticker(company)
        row = saved_version(self.store, ticker, as_of)
        visible = [{"version": r["id"], "as_of": r["as_of"], "status": r["status"]}
                   for r in self.store.model_versions(ticker)]
        if row is None:
            return {"company": ticker, "report": None, "versions": visible,
                    "note": f"no saved report on {ticker} made before {self.asof.date}"
                            + (f" and on or before {as_of}" if as_of else "")}
        model, version = row["model"], row["id"].split(":")[1]
        prefix = f"model:{ticker}:{row['as_of']}:{version}"
        names = lines or [n for n in ("revenue", "gross_bookings", "adj_ebitda",
                                      "adj_ebitda_margin", "eps_diluted", "free_cash_flow")
                          if any(x["name"] == n for x in model["lines"])]
        forecast_years = sorted({f"FY{q[:4]}" for q in model["forecast"]})
        wanted = periods or [c for c in model["columns"] if c in forecast_years]
        estimates, unknown = [], []
        for line in names:
            if not any(x["name"] == line for x in model["lines"]):
                unknown.append(line)
                continue
            for period in wanted:
                found = saved_line(model, line, period)
                if found:
                    kind = "estimate" if period in model["forecast"] or (
                        period in forecast_years) else "actual"
                    estimates.append({"line": line, "period": period, "kind": kind, **found,
                                      "id": f"{prefix}:{line}.{period}"})
        valuation = {}
        for key in ("price", "price_target", "return", "rating"):
            found = valuation_field(row["valuation"], key)
            if found:
                valuation[key] = found | {"id": f"{prefix}:{key}"}
        out = {"company": ticker, "version": row["id"], "as_of": row["as_of"],
               "status": row["status"], "parent": row["parent_id"],
               "note": "draft: not yet approved by the senior analyst"
                       if row["status"] == "draft" else "reviewed by the senior analyst",
               "valuation": valuation, "versions": visible,
               "estimates": estimates[:MAX_ROWS]} | (
                   {"omitted": len(estimates) - MAX_ROWS} if len(estimates) > MAX_ROWS else {})
        if unknown:
            out["unknown_lines"] = {"lines": unknown,
                                    "valid": [x["name"] for x in model["lines"]][:60]}
        return out


    def model_view(self, company: str, lines: list[str] | None = None,
                   periods: list[str] | None = None, review_period: str | None = None) -> dict:
        ticker = self._ticker(company)
        if review_period:
            from era_agent.agent.review import review

            found = review(self.book, ticker, review_period, _shown, _unit, _round)
            if "error" in found:
                return found
            return {"company": ticker, "as_of": self.book.as_of,
                    "forecast_from": self.book.base(ticker).model.forecast[0],
                    "id_format": f"model:{ticker}:{self.book.as_of}:base:<line>.<period>"} | found
        f = self.book.base(ticker)
        m = f.model
        names = lines or _main_lines(m)
        unknown = [n for n in names if not any(x.name == n for x in m.lines)]
        if unknown:
            return {"error": f"unknown lines {unknown}", "lines": [x.name for x in m.lines]}
        columns = periods or (m.history[-4:] + m.forecast[:6] + sorted(
            {c for c in m.columns if c.startswith("FY")})[-3:])
        anchored = {a.solve: a for a in f.anchors}
        pins = self.book.pins(ticker)
        return {
            "company": ticker, "as_of": self.book.as_of, "forecast_from": m.forecast[0],
            "id_format": f"model:{ticker}:{self.book.as_of}:base:<line>.<period>",
            "rows": [{"line": n, "unit": _unit(m.line(n).unit),
                      "values": {c: _shown(m.value(n, c), m.line(n).unit) for c in columns}}
                     for n in names],
            "assumptions": [
                {"driver": k, "value": _round(v, "fraction"),
                 "default": _round(f.defaults.get(k), "fraction"),
                 "source": "GAAP forecast (fixed)" if k in pins else
                 f"guidance {anchored[k].guide_id}" if k in anchored else "default"}
                for k, v in sorted(m.assumptions.items())
                if not k.endswith((".lo", ".hi")) and not (k in UNSET_WHEN_ZERO and not v)],
            "exceptions": [e["item"] for e in f.exceptions][:6],
        }

    def run_scenario(self, company: str, overrides: dict | None = None,
                     deltas: dict | None = None, scenarios: list[dict] | None = None,
                     period: str | None = None) -> dict:
        ticker = self._ticker(company)
        if scenarios:
            if len(scenarios) > MAX_SCENARIOS:
                return {"error": f"give at most {MAX_SCENARIOS} scenarios"}
            return {"company": ticker, "scenarios": [
                {"name": sc["name"]}
                | self._scenario(ticker, sc.get("overrides"), sc.get("deltas"), period)
                for sc in scenarios]}
        return {"company": ticker} | self._scenario(ticker, overrides, deltas, period)

    def _scenario(self, ticker: str, overrides: dict | None, deltas: dict | None,
                  period: str | None) -> dict:
        from era_agent.agent.review import drivers
        from era_agent.research.model.graph import build

        f = self.book.base(ticker)
        base = f.model
        bounds = drivers(self.book, ticker)
        changes = dict(overrides or {})
        for k, d in (deltas or {}).items():
            if k in base.assumptions:
                changes[k] = base.assumptions[k] + float(d)
            else:
                changes[k] = float("nan")
        bad = [k for k in changes if k not in bounds]
        if bad or not changes:
            return {"error": f"unknown drivers {bad}" if bad else "give overrides or deltas",
                    "drivers": sorted(bounds)}
        if period and period not in base.forecast:
            return {"error": f"{period} is not a forecast quarter; the first is {base.forecast[0]}"}
        clipped = {}
        for k, v in changes.items():
            lo, hi = bounds[k]
            changes[k] = min(max(float(v), lo), hi)
            if changes[k] != float(v):
                clipped[k] = [lo, hi]
        model = build(ticker, base.template, base.as_of, base.history, f.pack, base.forecast,
                      base.assumptions | changes)
        version = self.book.add_scratch(model)
        val_base, val = self.book.valuation(ticker), self.book.valuation(ticker, version)
        years = sorted({c for c in model.columns if c.startswith("FY")})[-2:]
        columns = ([period] if period else []) + years
        rows = []
        for line in ("revenue", "adj_ebitda", "net_income", "eps_diluted", "adj_net_income",
                     "adj_eps", "free_cash_flow"):
            if not any(x.name == line for x in model.lines):
                continue
            rows.append({"line": line}
                        | {y: [_round(base.value(line, y)), _round(model.value(line, y))]
                           for y in columns})
        return {
            "version": version,
            "rows_are": "period: [base, scenario]",
            "id_format": (f"model:{ticker}:{self.book.as_of}:{version}:<line>.<period> "
                          "(base: version base)"),
            "changes": {k: _round(v, "fraction") for k, v in changes.items()},
            "clipped_to_bounds": clipped,
            "overrode_anchor": sorted(k for k in changes if k in {a.solve for a in f.anchors}),
            "rows": rows,
            "price_target": {"base": _round(val_base["price_target"]),
                             "scenario": _round(val["price_target"]),
                             "id": f"model:{ticker}:{self.book.as_of}:val-{version}:price_target",
                             "base_id": f"model:{ticker}:{self.book.as_of}:val-base:price_target"},
            "rating": {"base": val_base["rating"], "scenario": val["rating"]},
        }

    def compare_peers(self, metric: str, companies: list[str] | None = None,
                      period: str | None = None) -> dict:
        if not companies or [c.lower() for c in companies] == ["all"]:
            tickers = self._companies()
        else:
            tickers, unknown = self._tickers(companies)
            if unknown:
                return {"error": f"not in the corpus: {unknown}"}
        from era_agent.research.forecast import relative_year

        year = relative_year(self.book.settings["valuation"]["target_year"], self.book.as_of)
        target = f"FY{year}"
        period = period or target
        valuation_fields = {"ev_to_ebitda", "ev_to_ebitda_less_sbc", "pe", "fcf_yield",
                            "price_target", "return", "rating", "ev", "market_cap"}
        rows = []
        for t in tickers:
            if metric in valuation_fields:
                v = self.book.valuation(t)
                value = v["multiples"].get(metric, v.get(metric))
                ref = f"model:{t}:{self.book.as_of}:val-base:{metric}"
                unit = "percent" if metric in ("return", "fcf_yield") else (
                    "USD" if metric == "price_target" else
                    "USD millions" if metric in ("ev", "market_cap") else "")
                if unit == "percent" and value is not None:
                    value *= 100
            else:
                m = self.book.base(t).model
                if not any(x.name == metric for x in m.lines):
                    return {"error": f"unknown metric {metric!r}",
                            "model_lines": [x.name for x in m.lines if x.kind != "assumption"],
                            "valuation": sorted(valuation_fields)}
                unit = _unit(m.line(metric).unit)
                value = _shown(m.value(metric, period), m.line(metric).unit)
                ref = self.book.ref(t, "base", metric, period)
            f = self.book.base(t)
            anchored = {a.solve: a.guide_id for a in f.anchors}
            rows.append({"company": t, "value": _round(value) if not isinstance(value, str)
                         else value, "unit": unit, "id": ref,
                         "assumptions": [
                             {"driver": k, "value": _round(v, "fraction"),
                              "source": f"guidance {anchored[k]}" if k in anchored else "default"}
                             for k, v in sorted(f.model.assumptions.items())
                             if k.endswith((".g0", ".shift0"))][:4]})
        numeric = [r for r in rows if isinstance(r["value"], int | float)]
        numeric.sort(key=lambda r: r["value"])
        return {"metric": metric, "period": target if metric in valuation_fields else period,
                "rows": numeric + [r for r in rows if r not in numeric]}

    def variance_review(self, company: str, period: str) -> dict:
        return variance(self.book, self._ticker(company), period)


def variance(book, ticker: str, period: str) -> dict:
    from era_agent.evaluation.backtest import releases, run_day
    from era_agent.research.forecast import next_quarter

    actual = book.base(ticker).model
    if period not in actual.history:
        return {"error": f"{period} is not reported as of {book.as_of}"}
    by_period = releases(book.store, ticker)
    prior_period = next(p for p in sorted(by_period) if next_quarter(p) == period)
    prior_as_of = run_day(by_period[prior_period])
    prior_forecast = book.at(prior_as_of).base(ticker)
    prior = prior_forecast.model
    names = [n for n in _main_lines(actual) if any(x.name == n for x in prior.lines)]
    rows = []
    for n in names:
        unit = prior.line(n).unit
        est, act = prior.value(n, period), actual.value(n, period)
        rows.append({"line": n, "unit": _unit(unit), "estimate": _shown(est, unit),
                     "actual": _shown(act, unit),
                     "variance_pct": _round((act / est - 1) * 100) if est and act else None,
                     "estimate_id": f"model:{ticker}:{prior_as_of}:base:{n}.{period}",
                     "actual_id": actual.cells[(n, period)].ref
                     or book.ref(ticker, "base", n, period)})
    bridge = _bridge(prior, actual, period)
    return {"company": ticker, "period": period, "estimate_as_of": prior_as_of, "rows": rows,
            "bridge": bridge, "bridge_unit": "USD millions",
            "bridge_ids": {k: f"model:{ticker}:{book.as_of}:var-{period}:{k}"
                           for k in (bridge or {})},
            "estimate_assumptions": [
                {"driver": k, "value": _round(v, "fraction")} for k, v in sorted(
                    prior_forecast.model.assumptions.items())
                if k.endswith((".g0", ".shift0")) or k == "fade"]}


def _main_lines(model) -> list[str]:
    names = [x.name for x in model.lines]
    build = [n for n in ("volume", "trips", "gross_bookings", "value_per_unit",
                         "gross_bookings_per_unit", "take_rate", "adj_ebitda_margin_gb")
             if n in names]
    return build + [n for n in ("revenue", "adj_ebitda", "adj_ebitda_margin", "eps_diluted",
                                "adj_eps", "free_cash_flow") if n in names]


def _bridge(prior, actual, period: str) -> dict | None:
    def v(model, line):
        return model.value(line, period) if any(x.name == line for x in model.lines) else None

    gb0, gb1 = v(prior, "gross_bookings"), v(actual, "gross_bookings")
    tr0, tr1 = v(prior, "take_rate"), v(actual, "take_rate")
    if None in (gb0, gb1, tr0, tr1):
        return None
    out = {"revenue_variance": _round(gb1 * tr1 - gb0 * tr0),
           "from_gross_value": _round((gb1 - gb0) * tr0),
           "from_take_rate": _round(gb1 * (tr1 - tr0))}
    unit = next((n for n in ("value_per_unit", "gross_bookings_per_unit")
                 if v(prior, n) is not None), None)
    vol0, vol1 = v(prior, "volume"), v(actual, "volume")
    if unit and None not in (vol0, vol1, v(actual, unit)):
        out["of_which_volume"] = _round((vol1 - vol0) * v(prior, unit) * tr0)
        out["of_which_value_per_unit"] = _round(vol1 * (v(actual, unit) - v(prior, unit)) * tr0)
    return out


def _unit(unit: str) -> str:
    return "percent" if unit == "fraction" else unit


def _shown(value, unit: str):
    if value is None:
        return None
    return _round(value * 100 if unit == "fraction" else value)


def _round(value, unit: str | None = None):
    return hundredths(value, unit)


REPORTED = ("direct", "instant")
UNREPORTED_INPUTS = {"Q2": ("H1", "Q1"), "Q3": ("9M", "H1"), "Q4": ("FY", "9M")}
UNREPORTED_NOTE = ("not reported as a quarter; the filings report the cumulative periods in "
                   "inputs (H1 = first half, 9M = first nine months, FY = full year); compute it "
                   "from them with the calculator")


MISSING_NOTE = ("no value in the filings available as of the research date: not filed yet (a "
                "quarter's 10-Q comes after its earnings release) or not reported; take it from "
                "the latest release through search_filings instead of asking again")


def tool_error(code: str, message: str, hint: str | None = None) -> dict:
    return {"error": {"code": code, "message": message} | ({"hint": hint} if hint else {})}


def _calculator_hint(arguments: dict) -> str | None:
    op = arguments.get("op")
    if op in OPERATIONS:
        names = OPERATIONS[op][0]
        example = ", ".join(f'"{n}": <number>' for n in names)
        call = f'{{"op": "{op}", "inputs": {{{example}}}}}'
        return f"{op} takes inputs named exactly {list(names)}: {call}"
    if arguments.get("op") and arguments.get("expression"):
        return "give either op or expression, not both"
    return None


def _key(q) -> str:
    if q.period in ("H1", "9M"):
        return f"{q.fiscal_year}-{q.period}"
    return f"FY{q.fiscal_year}" if q.period == "FY" else f"{q.fiscal_year}{q.period}"


def _pick(rows: list[dict], periods: list[str] | None) -> dict:
    if not periods:
        latest = sorted({r["period"] for r in rows}, key=_order)[-8:]
        recent = [r for r in rows if r["period"] in latest]
        return _cap(sorted(recent, key=lambda r: _order(r["period"])))
    wanted = list(dict.fromkeys(p.upper().replace(" ", "") for p in periods))
    rows = [r for r in rows if r["period"].upper() in wanted]
    found = {r["period"].upper() for r in rows}
    missing = [p for p in wanted if p not in found]
    return (_cap(sorted(rows, key=lambda r: _order(r["period"])))
            | ({"missing": {"periods": missing, "note": MISSING_NOTE}} if missing else {}))


def _order(period: str) -> tuple:
    return (period[2:], "Q5") if period.startswith("FY") else (period[:4], period[4:])


def _cap(rows: list[dict]) -> dict:
    out = {"rows": rows[-MAX_ROWS:]}
    return out | ({"omitted": len(rows) - MAX_ROWS} if len(rows) > MAX_ROWS else {})


def _coerce(arguments: dict, properties: dict) -> dict:
    out = dict(arguments)
    for key, value in arguments.items():
        if properties.get(key, {}).get("type") in ("object", "array") and isinstance(value, str):
            try:
                out[key] = json.loads(value)
            except json.JSONDecodeError:
                pass
    return out


def chunk_view(chunk: ChunkRecord) -> dict:
    return {
        "chunk_id": chunk.id,
        "company": chunk.ticker,
        "fiscal_year": chunk.fiscal_year,
        "item": chunk.item,
        "kind": chunk.kind,
        "units": chunk.units,
        "printed_pages": chunk.printed_pages,
        "text": chunk.text,
    }


def _fit(found: dict, limit: int = SEARCH_CHARS) -> dict:
    chunks = list(found["chunks"])
    while (len(chunks) > 1
           and len(json.dumps(found | {"chunks": chunks}, ensure_ascii=False)) > limit):
        chunks.pop()
    dropped = len(found["chunks"]) - len(chunks)
    return found | {"chunks": chunks} | ({"dropped_chunks": dropped} if dropped else {})


def ask_chunk_view(chunk: ChunkRecord) -> dict:
    fy, fp = chunk.fiscal_year, chunk.fiscal_period
    return {
        "chunk_id": chunk.id,
        "company": chunk.ticker,
        "form": chunk.form,
        "period": f"FY{fy}" if fp == "FY" else f"{fy}{fp}",
        "filed": chunk.filed,
        "item": chunk.item,
        "kind": chunk.kind,
        "units": chunk.units,
        "text": chunk.text,
    }


def toolbox_from_settings(
    settings: dict,
    tool_set: str = "full",
    live: bool = False,
    search: bool = True,
    asof: AsOf | None = None,
) -> Toolbox:
    from pathlib import Path

    from era_agent.acquisition.edgar import EdgarClient

    store = Store(Path(settings["db"]), asof)
    retriever = SubQuestionRetriever.from_settings(store, settings["retrieval"]) if search else None
    client = None
    if live:
        from era_agent import credentials

        client = EdgarClient(credentials.get("sec_user_agent"))
    sec = SecData(Path(settings["data_dir"]) / "raw" / "edgar", client)
    return Toolbox(store, retriever, sec, tool_set)
