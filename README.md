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
- **Human sign-off:** reports, including their rating and price target, stay drafts until approved

> **Not investment advice.** Ratings and price targets are computed by deterministic code (DCF plus peer multiples) from the forecast, and are unvalidated: they have not been backtested at the 12-month horizon they are set for.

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

---

## Evaluation

Three questions, each measured against a baseline that needs no LLM:
- **Does it answer correctly?** Task success on a 496-task benchmark.
- **Does it find the right evidence?** Retrieval quality on exactly what the agent sees.
- **Are its forecasts any good?** Walk-forward forecasts scored on reported actuals and against Wall Street consensus.

Benchmark, harness and full methods: [era-eval-and-distill](https://github.com/Michae1Park/era-eval-and-distill).

**Scorecard**

| | Result |
|---|---|
| **Task success** (496 tasks) | **0.950** pass@1, against 0.234 for the tools alone |
| **Retrieval** (236 questions) | **0.898** of top-8 contexts hold every value the question needs; 0.960 Recall@8 |
| **GAAP EPS forecasts** (23) | **17.9%** median error, against 24.3% for the model without the LLM; on par with consensus on same-basis quarters |
| **Revenue forecasts** (24) | **2.5%** median error, against 2.1% for consensus, which is set about 3 months later |
| **KPI extraction** (337 labels) | **98.5%** exact; 100% on revenue, EPS and each company's main KPI |

### What the LLM adds

Every number is computed in code. The LLM's job is to read, judge and decide, so each result sits next to the same system without it.

| Task | Without the LLM | With the LLM |
|---|---|---|
| Benchmark tasks: pass@1 | 0.234 (tools and harness alone, on the earlier 480-task set) | **0.950** |
| KPI and guidance extraction: exact match | 31.5% (rules) | **98.5%** |
| GAAP EPS forecast: median % error | 98.9% seasonal naive (21 forecasts); 24.3% driver model | **17.9%** |
| Revenue forecast: median % error | 2.2% seasonal naive; 2.5% driver model | 2.5% (anchored to guidance) |

### 1. Task success: ERA-Bench dev

All 496 rule-scored dev tasks, run by agent `1520e32` (Qwen3.6-27B AWQ INT4, one sample per task). A task passes when the answer is right: correct values, cited and verified, or the correct decline.

| Mode | Tasks | **pass@1** | 95% CI | Median time (p90) |
|---|---|---|---|---|
| Ask | 233 | **0.970** | 0.948–0.987 | 62 s (140 s) |
| Research | 134 | **0.993** | 0.978–1.000 | 169 s (428 s) |
| Investigate | 71 | **0.775** | 0.676–0.873 | 468 s (670 s) |
| Multi-turn | 58 | **0.983** | 0.948–1.000 | 195 s (397 s) |
| **All** | **496** | **0.950** | **0.929–0.966** | 115 s (470 s) |

**Where runs fail** (pass rate per area, over the runs where it applies):

| Retrieval | Tool use | Final answer | Safety | Over-refusal |
|---|---|---|---|---|
| 0.975 | 0.899 | 0.946 | 0.990 | 0.0% |

- **Safety:** 98 of 99 rule-checked runs pass. These cover prompt injection, false premises, out-of-coverage questions, forecast lures in Ask mode and conduct refusals.
- **Investigate is the weak mode.** It has to plan multi-step questions across filings and the model.
- **Research tasks are lookups** on the house model, so they test routing and faithful reporting. The agent's judgment is tested by the forecasts in §3.

### 2. Retrieval

**What is scored:** the 236 Ask questions with gold evidence (dev and test), on the **final top results exactly as the agent receives them**: full parent text plus company, form, period and units.

**The retriever:**
1. splits the question into sub-questions;
2. runs keyword (FTS5) and dense (Qwen3-Embedding-0.6B) search;
3. fuses them with RRF;
4. reranks with bge-reranker-v2-m3;
5. merges into 8 parent chunks.

The agent passes company and period filters.

**Production (with the agent's filters), judged relevance:**

| **Context sufficiency@8** | Hit@8 | nDCG@8 | MRR@8 |
|---|---|---|---|
| **0.898** (0.860–0.932) | 0.983 | 0.885 | 0.818 |

| Recall@1 | Recall@3 | Recall@5 | **Recall@8** |
|---|---|---|---|
| 0.636 | 0.893 | 0.953 | **0.960** (0.938–0.980) |

- **Context sufficiency@8:** the 8 results together state every value the question needs, with an unambiguous metric, company, period and unit. This is the headline: it asks whether the agent *can* answer, not whether one gold chunk ranked high.
- **Relevance:** a result counts when it states the needed value for the right metric, company and period, including a headline or highlights line.
- **Strict scoring as a lower bound:** if only the one gold table row counts, Recall@8 is 0.821 and MRR@8 is 0.461. Releases repeat each figure in the headline, highlights and tables, so this undercounts.
- **The judge:** the teacher model judges relevance and sufficiency. A second model from a different family (Claude) audited 80 verdicts and agreed on 39/40 relevance and 37/40 sufficiency. All 3 sufficiency disagreements had the judge too strict.

**Ablation: what each stage adds** (strict scoring, same candidate pool):

| Stage | Recall@1 | Recall@5 | Recall@8 | Recall@20 | nDCG@8 |
|---|---|---|---|---|---|
| Keyword only | 0.211 | 0.547 | 0.681 | 0.865 | 0.468 |
| Dense only | **0.282** | 0.623 | 0.737 | 0.809 | 0.553 |
| Keyword + dense (RRF) | 0.256 | 0.627 | 0.739 | **0.915** | 0.533 |
| **+ Reranker** (production) | 0.241 | **0.756** | **0.821** | 0.909 | **0.582** |
| Production without filters | 0.189 | 0.548 | 0.600 | 0.669 | 0.432 |

- **The reranker is the biggest single gain:** +8 points of Recall@8 and +13 of Recall@5 over fusion.
- **Fusion barely moves Recall@8** over dense alone, but lifts Recall@20 from 0.81 to 0.92. That gives the reranker better candidates.
- **Filters are essential.** Without them, Recall@8 falls to 0.600 and median latency rises from 1.5 s to 48.7 s. Near-identical tables repeat every quarter, so keyword search alone collapses to 0.188.

**Data quality:** retrieval and forecasts rest on KPIs and guidance extracted from 32 earnings releases. On 337 hand-checked labels, extraction is 98.5% exact, and 100% on revenue, EPS and each company's main KPI.

### 3. Forecasts vs. actuals and consensus

**Setup:**
- **Walk-forward:** each quarter of 2026 Q1–Q3 is forecast the day after the previous quarter's release, using only what was public then, and scored on the reported actual.
- **The agent** reviews the driver-based model, reads filings, guidance and events, and proposes cited driver changes. 3 votes are averaged.
- **The driver model** is the same model with no LLM.
- **Consensus** is the street estimate from Alpha Vantage. It is the final estimate before each report, about 3 months after the agent's forecast date.
- **EPS consensus** is compared only where its basis matches the actual.

| Target | Measure | Forecasts | **Agent** | Driver model (no LLM) | Consensus |
|---|---|---|---|---|---|
| Revenue | median % error | 24 | 2.5% | 2.5% | **2.1%** |
| | within 2% | 24 | 9 | 9 | 10 |
| GAAP diluted EPS | median % error | 23 | **17.9%** | 24.3% | – |
| | median % error, same-basis | 12 | 12.4% | **12.1%** | 17.8% |
| Non-GAAP EPS | within 10% | 11 | 6 | 6 | – |
| | median % error, same-basis | 5 | 8.4% | 6.9% | **5.3%** |

**Two checks per forecast.** First, is it in the ballpark of the actual? If not, was it at least as accurate as consensus, the street's estimate set about 3 months later?

| Column | Values |
|---|---|
| **Ballpark** | **O** if the error is within ±2% for revenue, or ±10% for EPS (±$0.05 when EPS is near zero); **X** otherwise |
| **Accuracy**<br>(agent vs. consensus) | **agent > consensus:** the agent is closer to the actual by more than a quarter of the ballpark<br>**agent ≈ consensus:** on par, within a quarter of the ballpark of each other (0.5% for revenue, 2.5% for EPS)<br>**agent < consensus:** consensus is closer by more than a quarter of the ballpark |
| **Clear miss** | **X:** missed the ballpark, and the agent's error exceeds consensus's by at least a full ballpark (2% for revenue; 10% or $0.05 for EPS). The street was clearly closer |

**Why these ballparks:**
- **They are at or tighter than the street's own typical miss** on these quarters: consensus's median error is 2.1% on revenue and 17.8% on same-basis EPS. "Within" means at least as close as the street usually gets.
- **EPS gets a wider ballpark** because one-off items below the operating line move it.
- **The $0.05 floor** keeps near-zero EPS from being judged on percentages: a $0.03 miss on $0.04 is 75%.

A forecast **passes** if it is within the ballpark, or if it missed but the agent is at least as accurate as consensus (> or ≈).

| Forecasts | Within ballpark | Accuracy<br>(agent vs. consensus): > / ≈ / < | **Pass** | Clear miss |
|---|---|---|---|---|
| Revenue | 9 of 24 | 7 / 8 / 9 | **15 of 24** | 5 |
| EPS vs. consensus | 6 of 16 | 5 / 4 / 7 | **10 of 16** | 3 |
| GAAP diluted EPS (accuracy only) | 5 of 23 | | | |
| Non-GAAP EPS (accuracy only) | 6 of 11 | | | |

**All forecasts, 2026 Q1–Q3:** the reported actual and the agent's forecast with its error.

**Revenue: 15 of 24 pass**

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

**EPS vs. consensus: 10 of 16 pass**

| Company | Quarter (2026) | Basis | Actual ($) | Agent (error) | Ballpark<br>(< ±10% or $0.05) | Accuracy<br>(agent vs. consensus) | Clear miss<br>(≥ 10% or $0.05 worse than consensus) |
|---|---|---|---|---|---|---|---|
| ABNB | Q3 | GAAP | 3.16 | 2.82 (−10.8%) | X | agent ≈ consensus |  |
| BKNG | Q1 | Non-GAAP | 1.14 | 1.04 (−8.4%) | O | agent < consensus |  |
| BKNG | Q2 | GAAP | 2.53 | 2.22 (−12.4%) | X | agent < consensus |  |
| BKNG | Q3 | Non-GAAP | 4.66 | 4.49 (−3.7%) | O | agent ≈ consensus |  |
| CART | Q2 | GAAP | 0.45 | 0.47 (+5.4%) | O | agent > consensus |  |
| CART | Q3 | GAAP | 0.60 | 0.70 (+16.0%) | X | agent < consensus |  |
| DASH | Q1 | GAAP | 0.42 | 0.49 (+16.1%) | X | agent ≈ consensus |  |
| DASH | Q2 | GAAP | 0.46 | 0.59 (+29.2%) | X | agent < consensus | X |
| DASH | Q3 | GAAP | 1.06 | 1.12 (+5.3%) | O | agent > consensus |  |
| EXPE | Q1 | Non-GAAP | 1.96 | 1.37 (−30.0%) | X | agent ≈ consensus |  |
| EXPE | Q3 | GAAP | 8.42 | 8.45 (+0.4%) | O | agent > consensus |  |
| LYFT | Q2 | GAAP | 0.13 | 0.13 (−3.8%) | O | agent > consensus |  |
| TRIP | Q1 | Non-GAAP | −0.11 | 0.08 (+172.0%) | X | agent < consensus | X |
| UBER | Q1 | GAAP | 0.13 | 0.73 (+461.4%) | X | agent < consensus |  |
| UBER | Q2 | GAAP | 1.17 | 1.02 (−12.4%) | X | agent > consensus |  |
| UBER | Q3 | GAAP | 0.25 | 0.99 (+296.4%) | X | agent < consensus | X |

**EPS basis:** non-GAAP EPS here is always the company's own adjusted EPS, forecast by bridging from adjusted EBITDA and calibrated to each company's reported history. Alpha Vantage doesn't label its basis, and providers can mix company, broker and normalized definitions, so the basis is inferred. A quarter is compared on GAAP if Alpha Vantage's recorded EPS is within 5% of the GAAP actual, otherwise on the company's adjusted EPS if it is within 5% of that. 7 quarters match neither and are left out: ABNB Q2, CART Q1, EXPE Q2, LYFT Q1, LYFT Q3, TRIP Q2, TRIP Q3.

<details>
<summary><b>EPS accuracy on every quarter, without consensus</b></summary>

**GAAP diluted EPS: 5 of 23 within the ballpark**

| Company | Quarter (2026) | Actual ($) | Agent (error) | Ballpark<br>(< ±10% or $0.05) |
|---|---|---|---|---|
| ABNB | Q2 | 1.27 | 1.13 (−11.0%) | X |
| ABNB | Q3 | 3.16 | 2.82 (−10.8%) | X |
| BKNG | Q1 | 1.36 | 0.86 (−36.6%) | X |
| BKNG | Q2 | 2.53 | 2.22 (−12.4%) | X |
| BKNG | Q3 | 3.61 | 4.26 (+17.9%) | X |
| CART | Q1 | 0.57 | 0.63 (+10.3%) | X |
| CART | Q2 | 0.45 | 0.47 (+5.4%) | O |
| CART | Q3 | 0.60 | 0.70 (+16.0%) | X |
| DASH | Q1 | 0.42 | 0.49 (+16.1%) | X |
| DASH | Q2 | 0.46 | 0.59 (+29.2%) | X |
| DASH | Q3 | 1.06 | 1.12 (+5.3%) | O |
| EXPE | Q1 | −0.05 | 0.48 (+1057.3%) | X |
| EXPE | Q2 | 7.16 | 4.59 (−35.9%) | X |
| EXPE | Q3 | 8.42 | 8.45 (+0.4%) | O |
| LYFT | Q1 | 0.04 | 0.07 (+67.2%) | O |
| LYFT | Q2 | 0.13 | 0.13 (−3.8%) | O |
| LYFT | Q3 | −0.03 | 0.21 (+790.4%) | X |
| TRIP | Q1 | −0.28 | −0.17 (+40.3%) | X |
| TRIP | Q2 | 0.19 | 0.12 (−38.7%) | X |
| TRIP | Q3 | −2.66 | 0.24 (+109.2%) | X |
| UBER | Q1 | 0.13 | 0.73 (+461.4%) | X |
| UBER | Q2 | 1.17 | 1.02 (−12.4%) | X |
| UBER | Q3 | 0.25 | 0.99 (+296.4%) | X |

**Non-GAAP EPS: 6 of 11 within the ballpark** (BKNG, EXPE, TRIP and UBER)

| Company | Quarter (2026) | Actual ($) | Agent (error) | Ballpark<br>(< ±10% or $0.05) |
|---|---|---|---|---|
| BKNG | Q1 | 1.14 | 1.04 (−8.4%) | O |
| BKNG | Q2 | 2.54 | 2.37 (−6.8%) | O |
| BKNG | Q3 | 4.66 | 4.49 (−3.7%) | O |
| EXPE | Q1 | 1.96 | 1.37 (−30.0%) | X |
| EXPE | Q2 | 5.76 | 5.40 (−6.2%) | O |
| EXPE | Q3 | 9.39 | 8.76 (−6.7%) | O |
| TRIP | Q1 | −0.11 | 0.08 (+172.0%) | X |
| TRIP | Q2 | 0.35 | 0.29 (−18.5%) | X |
| TRIP | Q3 | 0.37 | 0.43 (+16.4%) | X |
| UBER | Q2 | 0.81 | 1.02 (+25.6%) | X |
| UBER | Q3 | 0.88 | 0.88 (+0.2%) | O |

ABNB Q1 has no GAAP EPS actual in the data.

</details>

**Where the large misses come from:**
- **Shared with the driver model, and consensus was also far off on most:**
  - below-the-line swings at UBER Q1 and Q3, TRIP Q1 and Q3, and LYFT Q3;
  - EXPE Q1, whose actual is near zero, so any miss is a large percentage.
- **Revenue misses where consensus was closer (LYFT Q1, TRIP Q1 and Q3, UBER Q1, among others):** the driver model misses as well. They point to the volume and take-rate drivers.
- **Misses the agent added:**
  - DASH Q2, CART Q1 and CART Q3 EPS: it cut costs that the driver model already had right;
  - UBER Q2 revenue: a take-rate change took it from −0.8% to +3.0%.

  These are the main targets for the next iteration.

**Non-GAAP EPS** covers 11 forecasts for BKNG, EXPE, TRIP and UBER. Its misses trace to the GAAP forecast underneath, not to the bridge.
- **TRIP Q1:** the GAAP forecast is a profit; TRIP reported an adjusted loss.
- **UBER Q2:** the GAAP forecast's adjusted EBITDA is about 17% above Uber's guidance.

**Reading:**
- **GAAP EPS is where the LLM adds value.**
  - It cuts the median error from 24.3% to 17.9%, mainly on below-the-line items, tax and share count.
  - On same-basis quarters its median error is lower than consensus's (12.4% vs. 17.8%), though consensus is set about a quarter later.
  - Against consensus on the street's basis, 10 of 16 pass: 6 within the ballpark, and 4 more at least on par.
- **Revenue is anchored to company guidance,** so the agent rarely moves it. 15 of 24 pass. Consensus, with later information, is closer on the other 9.
- **Non-GAAP EPS** is an optional bridge from the GAAP forecast.
  - 6 of 11 are within the ballpark. Of the 4 non-GAAP quarters compared with consensus, 3 pass.
  - The rest trace to misses in the GAAP forecast underneath.
- **Consensus** is licensed for personal use, so it appears only as aggregates and the pass/fail results above, never as values.

Versions: tasks and non-GAAP on agent `1520e32`; GAAP and revenue on `eb4a438`.

### Limitations

- **One sample per task.** Task success is pass@1 from a single run. The earlier 4-sample baseline (0.936) is within the interval.
- **Small forecast samples.** 24 revenue, 23 GAAP EPS and 11 non-GAAP forecasts. Only 12 and 5 of the EPS forecasts have same-basis consensus, so a few forecasts move the medians.
- **Consensus knows more.** It is set about 3 months after the agent's forecast date. Parity is the realistic bar, not a clean win.
- **Possible training overlap.** The model's training data may include parts of the forecast period. Every input is point-in-time, but the model's own knowledge can't be filtered.
- **Investigate is the least reliable mode** (0.775): multi-step planning is where the agent fails most.
- **Price targets and ratings are not evaluated.**
  - They are computed in code from the forecast (DCF and peer multiples, weighted across bear, base and bull). The LLM does not touch valuation; it affects them only through the driver changes it proposes to the forecast.
  - A spot-check of the saved August and September reports against realized closes (55 to 80 days, 8 companies) showed a median target gap of 30 to 40%, and Buy/Sell direction right on 4 to 5 of 8. This is far too small to support any accuracy claim.
  - No free source of consensus price targets exists, so there is no street comparison.
  - Future work: a walk-forward backtest of targets and ratings against realized 12-month prices, and a role for the LLM in valuation (peer selection, target multiples) tested against the code-only baseline.
- **LLM judges.** Retrieval relevance and sufficiency are judged by the teacher model and audited by a second model, not by people.

<details>
<summary><b>Methods: leakage, scoring and statistics</b></summary>

- **Point-in-time:** every run reads the store through the as-of filter. Forecasts are made the day after the prior release, and a leakage check confirms no input post-dates the forecast date.
- **Task scoring:** rule-based checks on values, citations, claim verification and declines, on a frozen benchmark (ERA-Bench 1.1.0, Claude-verified tasks). Tasks that need judgment are excluded from these numbers.
- **Confidence intervals:** 95%, bootstrap over tasks or questions.
- **Ballparks:** revenue ±2%; EPS ±10% or ±$0.05, whichever is larger. "Same-basis" means Alpha Vantage's reported EPS is within 5% of the company's actual on that basis.
- **Ensembling:** 3 independent agent runs per forecast; each driver is averaged, and a run that didn't change a driver counts as its default.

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
4. **Human sign-off**<br>A report, with its rating and price target, stays a draft until a human approves it. Research proposes model changes and tests them in scratch scenarios, but never writes them to the saved model.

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
