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

An AI equity research agent covering eight US-listed online marketplaces in travel, mobility and delivery (**BKNG, EXPE, ABNB, TRIP, UBER, LYFT, DASH, CART**). It answers questions from filings, forecasts revenue and EPS with a driver-based model, runs scenarios on it, and drafts earnings notes.

### Demos

<p align="center"><br><b>Ask</b><br></p>

<p align="center">
  <img src="docs/img/demo-ask.gif" alt="Ask mode: a cited answer on Uber's Q2 2026 gross bookings growth with the earnings release opened in the source drawer, then a decline because Booking does not disclose hotel occupancy" width="820">
</p>

<p align="center"><i>Every figure is cited and verified, and the source is one click away. Booking doesn't disclose hotel occupancy, so the agent declines.</i></p>

<p align="center"><br><b>Research</b><br></p>

<p align="center">
  <img src="docs/img/demo-research-v2.gif" alt="Research mode conversation: the agent forecasts Uber's Q3 2026 revenue from the model against gross bookings guidance, then follows up with 'And Lyft?' and 'Now give me the bear case for Lyft.', carrying the context across turns; each answer ends with the agent's view, its confidence and what would change its mind" width="820">
</p>

<p align="center"><i>Forecasts Uber's Q3 revenue against guidance, repeats the forecast for Lyft, then runs a Lyft bear case and shows its effect on EPS, price target and rating. Each turn builds on the last.</i></p>

<p align="center"><br><b>Report</b><br></p>

<p align="center">
  <img src="docs/img/demo-report.gif" alt="Reports page: the UBER Q2 2026 earnings-update note scrolled from the executive summary through results, debates and the financial summary" width="820">
</p>

<p align="center"><i>The UBER Q2 2026 earnings note. Figures from filings are as reported. Price-based figures (rating, target, multiples) are placeholders in this demo, because market prices are licensed.</i></p>

### Modes

Every mode takes an as-of date and uses only what was public before it.

| Mode | You give | You get |
|---|---|---|
| **Ask** | A factual question | A cited, verified answer, or a decline when the filings cannot support one |
| **Research** | A forecast or what-if question | Forecast figures and what-if scenarios. The agent adds its conclusion, how confident it is and the model assumptions it would change |
| **Investigate** | A question that mixes reported facts and forecasts | One answer that combines an Ask lookup with a Research forecast, with every figure checked |
| **Report** | A ticker | A 10-section earnings note (Markdown and PDF), a live-formula workbook and an evidence log. The note stays a draft until a reviewer approves it |

### Design rules

**The LLM reads, judges and writes. Code and checks handle everything that must be exact.** Three rules enforce this:

1. **Point-in-time data:** every run is given an as-of date and sees only what was public before it. Forecasts are tested only on quarters reported after the model's release ([Limitations](#limitations)).
2. **Code-only math:** the LLM never does the arithmetic.
3. **Claim-checked numbers:** every figure cites its source and is checked against it.

### Main results

| | What is measured | Agent | Analyst consensus |
|---|---|:---:|:---:|
| **Answers correctly** | Share of 496 benchmark questions answered correctly: correct values, cited and verified, or a correct decline | **95%** | – |
| **Finds the evidence** | Share of filing questions where the 8 retrieved passages contain every figure needed | **90%** | – |
| **Revenue error** | Median gap between forecast and reported revenue, over 24 company-quarters | **2.5%** | 2.1% |
| **GAAP EPS error** | Median gap between forecast and reported GAAP EPS, over the 12 company-quarters where consensus is comparable | **12.4%** | 17.8% |
| **Non-GAAP EPS error** | Median gap between forecast and reported non-GAAP EPS, over the 5 company-quarters where consensus is comparable | **8.4%** | 5.3% |

*Forecasts cover 2026 Q1–Q3. Each is made the day after the previous quarter's release and compared with the reported figure. Consensus was set about 3 months after our forecast date, so it had more information. Full tables: [Evaluation](#evaluation).*

---

## Evaluation

### 1. Answers correctly

| Mode | Tasks | **pass@1** | 95% CI |
|---|:---:|:---:|:---:|
| Ask | 233 | **0.970** | 0.948–0.987 |
| Research | 134 | **0.993** | 0.978–1.000 |
| Investigate | 71 | **0.775** | 0.676–0.873 |
| Multi-turn | 58 | **0.983** | 0.948–1.000 |
| **All** | **496** | **0.950** | **0.929–0.966** |

*496 benchmark tasks, scored by rules, with the agent running on Qwen3.6-27B (AWQ INT4). A task passes when the answer is correct: correct values, cited and verified, or the correct decline.*

### 2. Finds the right evidence

| Metric | Result (95% CI) |
|---|:---:|
| **Context sufficiency@8** | **0.898** (0.860–0.932) |
| **Recall@8** | **0.960** (0.938–0.980) |
| Recall@5 | 0.953 |
| Recall@3 | 0.893 |
| Recall@1 | 0.636 |
| Hit@8 | 0.983 |
| nDCG@8 | 0.885 |
| MRR@8 | 0.818 |

*Scored on Ask questions with a known source passage in the filings.*

**Context sufficiency@8** is the share of questions where the top 8 results together state every value needed, with an unambiguous metric, company, period and unit. **Recall@k** is the share of a question's needed facts found in the top k, averaged over questions.

**What each retrieval stage adds**

| Retrieval stage | Recall@1 | Recall@5 | Recall@8 | Recall@20 | nDCG@8 |
|---|:---:|:---:|:---:|:---:|:---:|
| *Stages* | | | | | |
| Keyword search<br>(BM25) | 0.211 | 0.547 | 0.681 | 0.865 | 0.468 |
| Vector search<br>(embedding similarity) | **0.282** | 0.623 | 0.737 | 0.809 | 0.553 |
| Keyword + vector<br>(reciprocal rank fusion) | 0.256 | 0.627 | 0.739 | **0.915** | 0.533 |
| Keyword + vector + **reranker**<br>(cross-encoder) | 0.241 | **0.756** | **0.821** | 0.909 | **0.582** |
| *Full pipeline with one change* | | | | | |
| Filters removed<br>(company and period) | 0.189 | 0.548 | 0.600 | 0.669 | 0.432 |

*Scored strictly. The test set marks only the passage each fact was taken from, but the same value can appear elsewhere in the filing, so a correct result from another passage counts as a miss. The main table credits those results, which is why Recall@8 is 0.821 here against 0.960 above. Read this table as a lower bound.*

### 3. Forecasts against reported figures and consensus

| Target | Forecasts | Agent | Consensus |
|---|:---:|:---:|:---:|
| Revenue | 24 | 2.5% | **2.1%** |
| GAAP EPS, same basis | 12 | **12.4%** | 17.8% |
| Non-GAAP EPS, same basis | 5 | 8.4% | **5.3%** |
| GAAP EPS, all quarters | 23 | 17.9% | – |

*Median % error against the reported actual, for 2026 Q1 to Q3. **Agent:** driver-based models adjusted by the LLM, averaged over 3 independent runs, forecasting the day after the previous quarter's release. **Consensus:** the last Alpha Vantage analyst estimate before each report, made about 3 months after the agent's forecast, so it had more information. Consensus figures are licensed, so only their errors are shown.*

**How each forecast is scored**

| Column | Meaning |
|---|---|
| **Ballpark** | **O** if the error is within ±2% for revenue, or ±10% for EPS (±$0.05 when EPS is near zero). **X** otherwise |
| **Accuracy**<br>(agent vs. consensus) | **agent > consensus:** the agent is closer to the actual by more than a quarter of the ballpark<br>**agent ≈ consensus:** on par, within a quarter of the ballpark of each other (0.5% for revenue, 2.5% for EPS)<br>**agent < consensus:** consensus is closer by more than a quarter of the ballpark |
| **Clear miss** | **X:** missed the ballpark, and the agent's error exceeds consensus's by at least a full ballpark (2% for revenue, 10% or $0.05 for EPS). Consensus was clearly closer |

**Revenue forecasts**

| Company | Quarter (2026) | Actual ($M) | Agent (error) | Ballpark<br>(< ±2%) | Accuracy<br>(agent vs. consensus) | Clear miss<br>(≥ 2% worse than consensus) |
|---|---|---|---|---|---|---|
| ABNB | Q1 | 2,678 | 2,676 (−0.1%) | O | agent > consensus |  |
| ABNB | Q2 | 3,608 | 3,653 (+1.3%) | O | agent ≈ consensus |  |
| ABNB | Q3 | 4,869 | 4,797 (−1.5%) | O | agent > consensus |  |
| BKNG | Q1 | 5,532 | 5,494 (−0.7%) | O | agent ≈ consensus |  |
| BKNG | Q2 | 7,352 | 7,138 (−2.9%) | X | agent < consensus |  |
| BKNG | Q3 | 8,893 | 9,583 (+7.8%) | X | agent ≈ consensus |  |
| CART | Q1 | 1,019 | 991 (−2.7%) | X | agent < consensus |  |
| CART | Q2 | 1,043 | 1,034 (−0.9%) | O | agent > consensus |  |
| CART | Q3 | 1,095 | 1,076 (−1.8%) | O | agent ≈ consensus |  |
| DASH | Q1 | 4,036 | 4,127 (+2.3%) | X | agent > consensus |  |
| DASH | Q2 | 4,454 | 4,335 (−2.7%) | X | agent ≈ consensus |  |
| DASH | Q3 | 4,616 | 4,588 (−0.6%) | O | agent > consensus |  |
| EXPE | Q1 | 3,426 | 3,345 (−2.4%) | X | agent ≈ consensus |  |
| EXPE | Q2 | 4,315 | 4,150 (−3.8%) | X | agent < consensus |  |
| EXPE | Q3 | 4,938 | 4,755 (−3.7%) | X | agent ≈ consensus |  |
| LYFT | Q1 | 1,650 | 1,523 (−7.7%) | X | agent < consensus | X |
| LYFT | Q2 | 1,844 | 1,819 (−1.3%) | O | agent > consensus |  |
| LYFT | Q3 | 1,822 | 1,864 (+2.3%) | X | agent > consensus |  |
| TRIP | Q1 | 382 | 398 (+4.1%) | X | agent < consensus | X |
| TRIP | Q2 | 442 | 509 (+15.2%) | X | agent < consensus |  |
| TRIP | Q3 | 436 | 466 (+6.7%) | X | agent < consensus | X |
| UBER | Q1 | 13,203 | 13,994 (+6.0%) | X | agent < consensus | X |
| UBER | Q2 | 14,191 | 14,611 (+3.0%) | X | agent < consensus | X |
| UBER | Q3 | 14,766 | 14,646 (−0.8%) | O | agent ≈ consensus |  |

**GAAP EPS forecasts**

| Company | Quarter (2026) | Actual ($) | Agent (error) | Ballpark<br>(< ±10% or $0.05) | Consensus basis | Accuracy<br>(agent vs. consensus) | Clear miss<br>(≥ 10% or $0.05 worse than consensus) |
|---|---|---|---|---|---|---|---|
| ABNB | Q2 | 1.27 | 1.13 (−11.0%) | X | neither | – | – |
| ABNB | Q3 | 3.16 | 2.82 (−10.8%) | X | GAAP | agent ≈ consensus |  |
| BKNG | Q1 | 1.36 | 0.86 (−36.6%) | X | non-GAAP | – | – |
| BKNG | Q2 | 2.53 | 2.22 (−12.4%) | X | either (actuals within 0.4%) | agent < consensus |  |
| BKNG | Q3 | 3.61 | 4.26 (+17.9%) | X | non-GAAP | – | – |
| CART | Q1 | 0.57 | 0.63 (+10.3%) | X | neither | – | – |
| CART | Q2 | 0.45 | 0.47 (+5.4%) | O | GAAP | agent > consensus |  |
| CART | Q3 | 0.60 | 0.70 (+16.0%) | X | GAAP | agent < consensus |  |
| DASH | Q1 | 0.42 | 0.49 (+16.1%) | X | GAAP | agent ≈ consensus |  |
| DASH | Q2 | 0.46 | 0.59 (+29.2%) | X | GAAP | agent < consensus | X |
| DASH | Q3 | 1.06 | 1.12 (+5.3%) | O | GAAP | agent > consensus |  |
| EXPE | Q1 | −0.05 | 0.48 (+1057.3%) | X | non-GAAP | – | – |
| EXPE | Q2 | 7.16 | 4.59 (−35.9%) | X | neither | – | – |
| EXPE | Q3 | 8.42 | 8.45 (+0.4%) | O | GAAP | agent > consensus |  |
| LYFT | Q1 | 0.04 | 0.07 (+67.2%) | O | neither | – | – |
| LYFT | Q2 | 0.13 | 0.13 (−3.8%) | O | GAAP | agent > consensus |  |
| LYFT | Q3 | −0.03 | 0.21 (+790.4%) | X | neither | – | – |
| TRIP | Q1 | −0.28 | −0.17 (+40.3%) | X | non-GAAP | – | – |
| TRIP | Q2 | 0.19 | 0.12 (−38.7%) | X | neither | – | – |
| TRIP | Q3 | −2.66 | 0.24 (+109.2%) | X | neither | – | – |
| UBER | Q1 | 0.13 | 0.73 (+461.4%) | X | GAAP | agent < consensus |  |
| UBER | Q2 | 1.17 | 1.02 (−12.4%) | X | GAAP | agent > consensus |  |
| UBER | Q3 | 0.25 | 0.99 (+296.4%) | X | GAAP | agent < consensus | X |

**Non-GAAP EPS forecasts**

| Company | Quarter (2026) | Actual ($) | Agent (error) | Ballpark<br>(< ±10% or $0.05) | Consensus basis | Accuracy<br>(agent vs. consensus) | Clear miss<br>(≥ 10% or $0.05 worse than consensus) |
|---|---|---|---|---|---|---|---|
| BKNG | Q1 | 1.14 | 1.04 (−8.4%) | O | non-GAAP | agent < consensus |  |
| BKNG | Q2 | 2.54 | 2.37 (−6.8%) | O | either (actuals within 0.4%) | agent < consensus |  |
| BKNG | Q3 | 4.66 | 4.49 (−3.7%) | O | non-GAAP | agent ≈ consensus |  |
| EXPE | Q1 | 1.96 | 1.37 (−30.0%) | X | non-GAAP | agent ≈ consensus |  |
| EXPE | Q2 | 5.76 | 5.40 (−6.2%) | O | neither | – | – |
| EXPE | Q3 | 9.39 | 8.76 (−6.7%) | O | GAAP | – | – |
| TRIP | Q1 | −0.11 | 0.08 (+172.0%) | X | non-GAAP | agent < consensus | X |
| TRIP | Q2 | 0.35 | 0.29 (−18.5%) | X | neither | – | – |
| TRIP | Q3 | 0.37 | 0.43 (+16.4%) | X | neither | – | – |
| UBER | Q2 | 0.81 | 1.02 (+25.6%) | X | GAAP | – | – |
| UBER | Q3 | 0.88 | 0.88 (+0.2%) | O | GAAP | – | – |

Only BKNG, EXPE, TRIP and UBER report a non-GAAP EPS, so the agent forecasts it only for them.

**Why the consensus basis differs by row**

Alpha Vantage does not say whether a consensus estimate is GAAP or non-GAAP, and the basis can change from quarter to quarter within a company. We infer it from the EPS Alpha Vantage records as reported for the quarter. The basis is GAAP if that figure is within 5% of the GAAP actual, non-GAAP if it is within 5% of the company's adjusted EPS, and neither otherwise. Accuracy is shown only where the basis matches the table, and a dash means no fair comparison. ABNB Q1 has no GAAP EPS actual in the data.

**What the LLM's analysis adds**

| Target | Forecasts | Agent | Driver models (no LLM) |
|---|---|---|---|
| GAAP EPS | 23 | **17.9%** | 24.3% |
| GAAP EPS, same basis | 12 | 12.4% | 12.1% |
| Non-GAAP EPS, same basis | 5 | 8.4% | 6.9% |
| Revenue | 24 | 2.5% | 2.5% |

*Agent: the LLM researches the filings with reasoning on and adjusts each driver within set bounds. Driver models: the same models with every driver left at its default from company history, so no LLM input. Revenue medians match because company guidance anchors the first forecast quarter.*

### Limitations

<details>
<summary><b>Benchmark, retrieval, forecasts, valuation</b></summary>

**Benchmark tasks**
- **Each task was run once.** The 95% interval (0.929–0.966) is bootstrapped over tasks, so it does not capture run-to-run variation. An earlier four-run average of 0.936 falls inside it.
- **Research scores cover the reported figures, not the forecasting judgment.** A Research answer reports the forecast model's figures and adds the agent's own view and proposed driver changes. The benchmark scores only the figures. How much the agent's adjustments improve the forecast is scored against reported results in the forecasts section.

**Retrieval**
- **The judge is the agent's own model.** It may share the agent's blind spots. A second model audited a sample of its verdicts and agreed with nearly all of them.

**Forecasts**
- **The forecast set is small.** It has 24 revenue, 23 GAAP EPS and 11 non-GAAP EPS forecasts. Only 12 and 5 of the EPS forecasts have a comparable consensus, so a few quarters can move the medians.
- **Small leakage risk on Q1.** The model was released before any 2026 result, but it may know news from after the Q1 forecast dates.
- **Extracted inputs are not human-verified.** Extraction is 98.5% exact on 337 labels, and 100% on revenue, EPS and each company's main KPI, checked against independent methods.

**Valuation**
- **Price targets and ratings are not evaluated.** They come from a standard DCF and peer-multiple method. Improving them is planned ([#8](https://github.com/Michae1Park/equity-research-agent/issues/8)).

</details>

---

## Architecture

<p align="center">
  <img src="docs/img/readme-architecture.svg" alt="Architecture. Sources (SEC EDGAR, market and macro, industry data) are built offline into text chunks, facts, extracted KPIs and guidance, and market series in one SQLite store read only through an AsOf filter. The web app and CLI enter four modes: Ask, Research, Investigate (which plans Ask and Research sub-runs) and Report. Ask and Research run the agent loop over a toolbox that reaches the store and the code-only model engine; answers pass a claim check that sends failed claims back for one revision. The Report pipeline runs steps S1 to S11 and writes a draft note, workbook and log, saving a model version back to the store." width="100%">
</p>

<details>
<summary><b>System layers: what each part does</b></summary>

| Subsystem | Layer | What it does |
|---|---|---|
| **Data plane** (offline build) | **Acquisition** | Fetches 10-Ks, 10-Qs, earnings releases (8-K Ex. 99.1), proxies, Form 4s, XBRL company facts, prices, FRED/ALFRED macro, the equity risk premium, and industry data (BTS airline passengers, NYC TLC trips) into a local cache |
| | **Store** | One SQLite file holding chunks, keyword index, vectors, XBRL facts, extracted KPIs and guidance, market series and saved model versions, read only through the **AsOf** filter |
| **Reasoning and compute** (runtime) | **Retrieval** | Splits the question into sub-questions, runs keyword (BM25) and dense (Qwen3-Embedding-0.6B) search with company and period filters, fuses them with RRF, reranks with bge-reranker-v2-m3 and returns 8 parent chunks |
| | **Model engine** | A history model restated for stock splits and continuing operations, a driver-based forecast anchored to guidance, scratch scenarios, a DCF plus peer-multiple valuation, and an optional non-GAAP EPS bridge |
| | **Agent and planner** | • Tool-calling loop over strict-schema tools (search, filings, financials, KPIs, guidance, market data, cross-checks, calculator, saved reports, model view, scenarios, peers, variance review)<br>• Submits a typed answer with cited claims, and failed claims get one review turn<br>• Research compacts older turns to fit long runs, and each model size has its own prompt set<br>• Research proposes model changes and tests them in scratch scenarios, but never writes them to the saved model<br>• Investigate splits a multi-part question into Ask and Research sub-runs and claim-checks the combined answer |
| **Delivery** | **Report pipeline** | Eleven fixed steps (S1–S11), with the LLM only for events, forecast proposals (optionally voted across runs), debates and the write-up. Exports a note, a workbook whose formulas recalculate to Python's values, and a saved model version. A report, with its rating and price target, stays a draft until a human approves it |
| | **Web app** | FastAPI with server-sent events and a React UI: chat with a live trace, source drawer and Research's view and proposed changes, plus report generation and review |

</details>

<details>
<summary><b>Design rules in action: one Ask query, end to end</b></summary>

**Query:** `"What was Uber's gross bookings growth in Q2 2026 and what drove it?"` (`as_of = 2026-11-12`)

1. **Look up the KPI (point-in-time data)**<br>Reads Q2 2026 and Q2 2025 gross bookings from the KPIs extracted from Uber's earnings releases. The AsOf filter hides anything filed on or after 2026-11-12.
2. **Compute growth (code-only math)**<br>Calls the calculator for year-over-year growth. The LLM does no arithmetic itself.
3. **Search for drivers**<br>Searches the Q2 2026 release for what drove growth: trips, monthly active consumers and segments.
4. **Answer with citations**<br>Submits a typed answer in which every number cites a `kpi_id` or `chunk_id`.
5. **Check claims (claim-checked numbers)**<br>Checks each number against its source and tags it `verified`, `calculated`, `cited` or `unverified`. Failed claims get one revision, and any still failing are shown as unverified.

</details>

---

## Quickstart

| Requirement | Details |
|---|---|
| **System** | Linux or macOS, Python 3.12 with [uv](https://docs.astral.sh/uv/) |
| **GPU** | About 32 GB for the default 27B model in INT4 |
| **Model server** | [vLLM](https://docs.vllm.ai/) on `PATH` |
| **Web UI** | Node.js and npm |
| **Keys** | Free Tiingo and FRED keys, and an SEC User-Agent (your name and email) |
| **Disk** | About 10 GB, plus the downloaded data |
| **Report export** | LibreOffice and Chrome or Chromium, for the note PDF and workbook check |

**1. Install**

```bash
git clone https://github.com/Michae1Park/equity-research-agent.git && cd equity-research-agent
uv sync --extra local --extra chunking
source .venv/bin/activate
era setup                              # SEC, Tiingo and FRED keys (gitignored)
export ERA_COMPANIES=companies.yaml    # the eight companies
```

**2. Build the data** (keep the GPU free for the embed stage)

```bash
era fetch && era fetch --market
era build --stage chunk --stage load --stage facts --stage market --stage embed
```

**3. Start the model and extract KPIs**

In terminal 1, start the model server and wait for `Application startup complete`. It splits the model across two GPUs by default. On one GPU, prefix the command with `TP_27B=1`.

```bash
scripts/serve_vllm.sh qwen3.6-27b-int4
```

In terminal 2, from the repository folder:

```bash
source .venv/bin/activate && export ERA_COMPANIES=companies.yaml
python experiments/v4/extract_pilot.py --releases all
era build --stage kpis
```

**4. Run**

```bash
scripts/launch.sh                              # web UI at http://localhost:5173
era research report UBER --as-of 2026-08-06    # or a draft note from the CLI, in output/reports/
docker compose up --build                      # or everything in containers, at http://localhost:8000
```

`docker compose` starts its own model server, so stop the one from step 3 first.
