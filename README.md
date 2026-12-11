<p align="center">
  <h1 align="center">Equity Research Agent</h1>
  <p align="center">
    <strong>An AI financial analyst that researches equities, builds forecasts, and writes earnings notes</strong>
  </p>
  <p align="center">
    <a href="https://github.com/Michae1Park/equity-research-agent/actions/workflows/ci.yml"><img src="https://github.com/Michae1Park/equity-research-agent/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
    <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/python-3.12+-blue.svg" alt="Python 3.12+"></a>
    <a href="https://github.com/astral-sh/uv"><img src="https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json" alt="uv"></a>
  </p>
</p>

---

<p align="center">
  <b>Author:</b> <a href="https://mpark.dev">Michael Park</a>
</p>

---

## Overview

An AI equity research agent for eight US online marketplaces in travel, mobility and delivery (**BKNG, EXPE, ABNB, TRIP, UBER, LYFT, DASH, CART**). It answers questions from filings, forecasts and runs scenarios on a model built from operating drivers (volume, price per unit, take rate), and drafts earnings notes.

- **Point-in-time data:** every run sees only what was public before its as-of date
- **Code-only math:** the LLM never does the arithmetic
- **Claim-checked numbers:** every figure cites its source
- **Human sign-off:** ratings and price targets stay drafts until approved

**Stack:** Python 3.12 · vLLM (Qwen3.6-27B) · LangGraph · SQLite (FTS5 + sqlite-vec) · Qwen3 embeddings + BGE reranker · FastAPI + SSE · React

<p align="center"><br><b>Research Mode</b><br></p>

<p align="center">
  <img src="docs/img/demo-research-v2.gif" alt="Research mode conversation: the agent forecasts Uber's Q3 2026 revenue from the model against gross bookings guidance, then follows up with 'And Lyft?' and 'Now give me the bear case for Lyft.', carrying the context across turns; each answer ends with the agent's view, its confidence and what would change its mind" width="820">
</p>

<p align="center"><sub><i>Research demo: a multi-turn chat that runs the forecast model, checks Uber's forecast against gross bookings guidance, carries context into follow-ups and takes a Lyft bear case through to EPS, price target and rating. Each answer ends with a view, its confidence and what would change its mind.</i></sub></p>

<p align="center"><br><b>Ask Mode</b><br></p>

<p align="center">
  <img src="docs/img/demo-ask.gif" alt="Ask mode: a cited answer on Uber's Q2 2026 gross bookings growth with the earnings release opened in the source drawer, then a decline because Booking does not disclose hotel occupancy" width="820">
</p>

<p align="center"><sub><i>Ask demo: answers only from filed KPIs and filing text, with every figure cited and verified; the source drawer opens the earnings release behind a citation. When the filings can't support an answer (Booking's hotel occupancy), it declines instead of guessing.</i></sub></p>

<p align="center"><br><b>Report</b><br></p>

<p align="center">
  <img src="docs/img/demo-report.gif" alt="Reports page: the UBER Q2 2026 earnings-update note scrolled from the executive summary through results, debates and the financial summary" width="820">
</p>

<p align="center"><sub><i>Report demo: price-based figures (rating, price target, market cap, multiples, WACC, DCF values) are placeholders, because real prices come from licensed data. Filing-based figures (revenue, EBITDA, gross bookings) are real. Run it locally with your own keys for real prices.</i></sub></p>

<br>

### What It Does

| Mode | Input | Execution & output |
|---|---|---|
| **Ask** | Factual question<br>+ as-of | • Retrieves filed KPIs and passages<br>• Returns a concise, citation-verified answer (or declines if unsupported)<br>• Points forecasts to Research and refuses investment advice; quotes figures from our saved reports with their date and draft status |
| **Research** | Quantitative question<br>+ as-of | • Reviews the driver-based model and tests up to 3 scenarios in one call<br>• Returns computed figures with a view, confidence, assumptions at risk and proposed model changes, each tied to cited IDs |
| **Investigate** | One question needing both filed facts and the model<br>+ as-of | • Splits it into Ask and Research sub-runs (e.g., *"What drove Uber's Q2 bookings beat, and does the Q3 forecast reflect it?"*)<br>• Synthesizes them into a single claim-checked answer |
| **Report** | Ticker<br>+ as-of | • Runs an 11-step pipeline<br>• Returns a 10-section earnings note (Markdown and PDF), a live-formula Excel workbook and an evidence and exception log |

<details>
<summary><b>Execution trace (Ask mode example)</b></summary>

**Query:** `"What was Uber's gross bookings growth in Q2 2026 and what drove it?"` (`as_of = 2026-11-12`)

1. **KPI lookup**<br>Retrieves Q2 2026 and Q2 2025 gross bookings from structured KPI tables tied to Uber's earnings release, ignoring anything filed on or after `2026-11-12`.
2. **Deterministic math**<br>Computes year-over-year growth with the calculator tool instead of letting the model do the arithmetic.
3. **Qualitative retrieval**<br>Runs hybrid search (keyword + dense, fused with RRF, then reranked) over the Q2 2026 release for the drivers (trips, monthly active consumers, segments).
4. **Structured synthesis**<br>Submits the answer through a typed answer tool, in which every numeric claim cites a `kpi_id` or `chunk_id`.
5. **Claim verification and review**<br>Checks each claimed figure against its cited source and tags it `verified`, `calculated`, `cited` or `unverified`. Unverified claims and uncited numbers go back to the model for one revision; whatever is still unverified is shown in the UI, not hidden.

</details>

<details>
<summary><b>Results</b> (Ask, KPI extraction, forecast, draft notes)</summary>

[Full results and limits](docs/V4_RESULTS.md)

| Test | Evaluation set | Result |
|---|---|---|
| **Ask accuracy** | 79 questions | 89.9% correct and verified; 100% of cited IDs resolve |
| **KPI extraction** | 337 hand-checked labels | 98.5% exact; 100% on revenue, EPS and the main KPI |
| **Next-quarter forecast** | 90 walk-forward points | Revenue MAPE 3.14% vs 3.77% for seasonal naive; not statistically significant |
| **Draft notes** | All eight companies | 10 sections; 100% of figures traced; all 474 seeded errors caught |

</details>

---

## Architecture

<p align="center">
  <img src="docs/img/readme-architecture.svg" alt="Architecture. Sources (SEC EDGAR, market and macro, cross-checks) are built offline into text chunks, facts, extracted KPIs and guidance, and market series in one SQLite store read only through an AsOf filter. The web app and CLI enter four modes: Ask, Research, Investigate (which plans Ask and Research sub-runs) and Report. Ask and Research run the agent loop over a toolbox that reaches the store and the code-only model engine; answers pass a claim check that sends failed claims back for one revision. The Report pipeline runs steps S1 to S11 and writes a draft note, workbook and log, saving a model version back to the store." width="100%">
</p>

<details>
<summary><b>Architectural invariants: point-in-time data, code-only math, claim checks, human sign-off</b></summary>

1. **Point-in-time isolation**<br>Every read of the SQLite store goes through the AsOf filter, so nothing filed on or after the as-of date is visible to text search, XBRL facts or market series.
2. **Deterministic computation**<br>The model never computes ratios, growth rates or valuation multiples itself. All financial math runs in Python, with integrity checks on the history (balance, quarters sum, Q4 ties, segments).
3. **Claim auditing**<br>Every number must cite a chunk, KPI, guidance record or model id, and Research's proposed changes must cite the evidence behind them. A claim that fails the check gets one revision; if it still fails, it is shown as unverified, never silently dropped.
4. **Human sign-off**<br>Ratings and price targets stay drafts until a human approves them. Research proposes model changes and tests them in scratch scenarios, but never writes them to the saved model.

</details>

<details>
<summary><b>System layers: what each part does</b></summary>

| Subsystem | Layer | What it does |
|---|---|---|
| **Data plane** (offline build) | **Acquisition** | Fetches 10-Ks, 10-Qs, earnings releases (8-K Ex. 99.1), proxies, Form 4s, XBRL company facts, prices, FRED/ALFRED macro, the equity risk premium, BTS airline passengers and NYC TLC trips into a local cache |
| | **Store** | One SQLite file holding chunks, FTS5, vectors, XBRL facts, extracted KPIs and guidance, market series and saved model versions, read only through the **AsOf** filter |
| **Reasoning and compute** (runtime) | **Retrieval** | Keyword + dense search, fused with RRF, then reranked, over parent-child chunks of every filing |
| | **Model engine** | A history model restated for stock splits and continuing operations, a driver-based forecast anchored to guidance, scratch scenarios, and a DCF plus peer-multiple valuation; optional non-GAAP EPS bridge |
| | **Agent and planner** | • Tool-calling loop over strict-schema tools (search, financials, KPIs, guidance, calculator, saved reports, model view, scenarios, peers)<br>• Submits a typed answer with cited claims; failed claims get one review turn<br>• Research compacts older turns to fit long runs; each model size has its own prompt set<br>• Investigate splits a multi-part question into Ask and Research sub-runs and claim-checks the combined answer |
| **Delivery** | **Report pipeline** | Eleven fixed steps (S1–S11), with the LLM only for events, forecast proposals (optionally voted across runs), debates and the write-up. Exports a note, a workbook whose formulas recalculate to Python's values, and a saved model version |
| | **Web app** | FastAPI with server-sent events and a React UI: chat with a live trace, source drawer and Research's view and proposed changes, plus report generation and review |

</details>

<details>
<summary><b>Iterative build progression: V0 to V4</b></summary>

| Version | Core addition | Result |
|---|---|---|
| V0 · Parsing and chunking | 10-K HTML → structured document → parent-child chunks | [**~93%** exact heading paths](experiments/V0_PARSING_CHUNKING.md) |
| V1 · Retrieval | Hybrid search → RRF → rerank | [Recall@5 **87.3%**](experiments/V1_RETRIEVAL.md) |
| V2 · Generation | JSON claims citing chunk IDs, each claim checked | [**21 / 30** numeric questions right, **8 / 8** declines](experiments/V2_GENERATION.md) |
| V3 · Agent | Tool use (search, calculator, XBRL, EDGAR) | [**87–89%**, up from V2's 66.7%](experiments/V3_AGENT.md) |
| **V4 · Research agent** | As-of store, KPI extraction, forecast and valuation model, Research / Investigate / Report modes, web app | [V4 results](docs/V4_RESULTS.md) |

</details>

**Docs:** start with the [architecture and doc map](docs/ARCHITECTURE.md) for how the parts fit together, or [results and limits](docs/V4_RESULTS.md) for the numbers. Deeper: [spec](docs/V4_SPEC.md), [technical design](docs/V4_TECHNICAL_DESIGN_DOC.md).

---

## Quickstart

**Requirements:** Linux or macOS · Python 3.12 + [uv](https://docs.astral.sh/uv/) · ~40 GB GPU for the default 27B model · LibreOffice and Chrome or Chromium (note PDF and workbook check)<br>
**Keys:** your own free SEC User-Agent, Tiingo and FRED keys ([all requirements](docs/GETTING_STARTED.md#requirements))

### 1. Install and configure

```bash
git clone https://github.com/Michae1Park/equity-research-agent.git && cd equity-research-agent
uv sync --extra local --extra chunking
source .venv/bin/activate
era setup                                   # your SEC, Tiingo and FRED credentials (gitignored)
export ERA_COMPANIES=companies.yaml         # the eight-company corpus
```

### 2. Build the corpus

```bash
era fetch && era fetch --market             # filings, XBRL facts, market and macro series
era build --stage chunk --stage load --stage facts --stage market --stage embed   # embed needs the GPU free
```

### 3. Start the model server (terminal 1)

```bash
scripts/serve_vllm.sh qwen3.6-27b-fp8       # other GPU sizes: docs/SERVING.md
```

### 4. Extract KPIs and guidance (terminal 2)

```bash
python experiments/v4/extract_pilot.py --releases all   # needs the model server from step 3
era build --stage kpis
```

### 5. Run it

**CLI** (needs the model server from step 3):

```bash
era research report UBER --as-of 2026-08-06    # draft note, workbook and logs → output/reports/
era investigate "Compare Uber and Lyft Q2 2026 gross bookings growth and Q3 forecasts" --as-of 2026-08-06
```

Free-form Ask and Research questions run in the web UI; their CLI scripts take gold question IDs ([Getting started §5](docs/GETTING_STARTED.md#5-ask-research-and-investigate)).

**Web UI** (Ask, Research, Investigate, and Reports — requires the corpus from steps 2 and 4). `launch.sh` reuses a model server already on :8001, or starts one. `docker compose` starts its own, so stop yours first.

```bash
scripts/launch.sh            # local: vLLM, API and UI together, UI at http://localhost:5173
docker compose up --build    # containers: vLLM, API and UI together, UI at http://localhost:8000
```

<details>
<summary><b>Once open: what you can do</b></summary>

- **Chat:** Pick a mode, set the as-of date, and ask (e.g., Ask mode with as-of `2026-11-12`: *"What was Uber's gross bookings growth in Q2 2026 and what drove it?"*). Every answer renders a live execution trace and an interactive source drawer, and Research answers end with a view, confidence and proposed model changes. Follow-ups (*"And Lyft?"*, *"Now the bear case."*) carry the earlier turns' context.
- **Reports:** Generate a draft earnings note for any covered ticker and review the output.

</details>

Full steps, evaluation suites, and troubleshooting: [Getting started](docs/GETTING_STARTED.md). Serving presets: [SERVING.md](docs/SERVING.md).
