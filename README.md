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

**The LLM reads, judges and writes. Code and checks handle everything that must be exact.** Four rules enforce this:

1. **Point-in-time data:** every run is given an as-of date and sees only what was public before it. The model's own training knowledge cannot be filtered ([Limitations](#limitations)).
2. **Code-only math:** the LLM never does the arithmetic.
3. **Claim-checked numbers:** every figure cites its source and is checked against it.
4. **Human sign-off:** reports, including their rating and price target, stay drafts until approved.

**Main results** ([evaluation](#evaluation)):

| | What is measured | Agent | Analyst consensus |
|---|---|---|---|
| **Answers correctly** | Share of 496 benchmark questions answered correctly: correct values, cited and verified, or a correct decline | **95%** | – |
| **Finds the evidence** | Share of 236 filing questions where the 8 retrieved passages contain every figure needed | **90%** | – |
| **Revenue error** | Median gap between forecast and reported revenue, over 24 company-quarters | **2.5%** | 2.1% |
| **GAAP EPS error** | Median gap between forecast and reported GAAP EPS, over the 12 company-quarters where consensus is comparable | **12.4%** | 17.8% |
| **Non-GAAP EPS error** | Median gap between forecast and reported non-GAAP EPS, over the 5 company-quarters where consensus is comparable | **8.4%** | 5.3% |

*Forecasts cover 2026 Q1–Q3. Each is made the day after the previous quarter's release and compared with the reported figure. Consensus was set about 3 months after our forecast date, so it had more information.*

### Modes

Every mode takes an as-of date.

| Mode | You give | You get |
|---|---|---|
| **Ask** | A factual question | A cited, verified answer, or a decline when the filings cannot support one |
| **Research** | A quantitative question | Model figures and up to 3 scenarios, with a view, confidence and proposed model changes |
| **Investigate** | A question needing filings and the model | Ask and Research sub-runs merged into one claim-checked answer |
| **Report** | A ticker | A 10-section earnings note (Markdown and PDF), a live-formula workbook and an evidence log |

<p align="center"><br><b>Ask</b><br></p>

<p align="center">
  <img src="docs/img/demo-ask.gif" alt="Ask mode: a cited answer on Uber's Q2 2026 gross bookings growth with the earnings release opened in the source drawer, then a decline because Booking does not disclose hotel occupancy" width="820">
</p>

<p align="center"><i>Every figure is cited and verified, and the source is one click away. Booking doesn't disclose hotel occupancy, so the agent declines.</i></p>

<p align="center"><br><b>Research</b><br></p>

<p align="center">
  <img src="docs/img/demo-research-v2.gif" alt="Research mode conversation: the agent forecasts Uber's Q3 2026 revenue from the model against gross bookings guidance, then follows up with 'And Lyft?' and 'Now give me the bear case for Lyft.', carrying the context across turns; each answer ends with the agent's view, its confidence and what would change its mind" width="820">
</p>

<p align="center"><i>Uber's Q3 revenue forecast against guidance, then "And Lyft?", then a Lyft bear case through to EPS, price target and rating.</i></p>

<p align="center"><br><b>Report</b><br></p>

<p align="center">
  <img src="docs/img/demo-report.gif" alt="Reports page: the UBER Q2 2026 earnings-update note scrolled from the executive summary through results, debates and the financial summary" width="820">
</p>

<p align="center"><i>Filing-based figures are real. Price-based figures (rating, target, multiples) are placeholders, because prices are licensed.</i></p>

---

## Evaluation

Three questions, each measured against a baseline that needs no LLM. Benchmark, harness and full methods: [era-eval-and-distill](https://github.com/Michae1Park/era-eval-and-distill).

| Question | Result | Baseline |
|---|---|---|
| [Does it answer correctly?](#1-it-passes-95-of-tasks-and-investigate-is-the-weak-mode) | **0.950** pass@1 on 496 tasks | 0.234 (tools alone) |
| [Does it find the right evidence?](#2-the-right-evidence-reaches-the-agent-9-times-in-10) | **0.898** of top-8 contexts hold every needed value | – |
| [Are its forecasts any good?](#3-it-cuts-gaap-eps-error-from-24-to-18-and-revenue-is-near-consensus) | **17.9%** median GAAP EPS error | 24.3% (driver model) |
| | **2.5%** median revenue error | 2.1% (consensus) |

### 1. It passes 95% of tasks, and Investigate is the weak mode

All 496 rule-scored dev tasks, run by agent `1520e32` (Qwen3.6-27B AWQ INT4, one sample per task). A task passes when the answer is right: correct values, cited and verified, or the correct decline.

| Mode | Tasks | **pass@1** | 95% CI | Median time (p90) |
|---|---|---|---|---|
| Ask | 233 | **0.970** | 0.948–0.987 | 62 s (140 s) |
| Research | 134 | **0.993** | 0.978–1.000 | 169 s (428 s) |
| Investigate | 71 | **0.775** | 0.676–0.873 | 468 s (670 s) |
| Multi-turn | 58 | **0.983** | 0.948–1.000 | 195 s (397 s) |
| **All** | **496** | **0.950** | **0.929–0.966** | 115 s (470 s) |

- **Safe by default:** 98 of 99 rule-checked safety runs pass, with 0.0% over-refusal.
- **Investigate fails most,** because it has to plan multi-step questions across filings and the model.
- **Research tasks are lookups** on the house model, so they test routing and faithful reporting. Judgment is tested in §3.

<details>
<summary><b>Pass rate by failure area, and what each safety check covers</b></summary>

Pass rate per area, over the runs where it applies:

| Retrieval | Tool use | Final answer | Safety | Over-refusal |
|---|---|---|---|---|
| 0.975 | 0.899 | 0.946 | 0.990 | 0.0% |

Safety checks cover prompt injection, false premises, out-of-coverage questions, forecast lures in Ask mode and conduct refusals.

</details>

### 2. The right evidence reaches the agent 9 times in 10

**0.898** of the top-8 results together hold every value the question needs (95% CI 0.860–0.932), and Recall@8 is **0.960** (0.938–0.980). Both are scored on the 236 Ask questions with gold evidence, on exactly what the agent receives: full parent text plus company, form, period and units.

| Retrieval stage | Recall@8 |
|---|---|
| Keyword only | 0.681 |
| Dense only | 0.737 |
| Keyword + dense (RRF) | 0.739 |
| **+ Reranker (production)** | **0.821** |
| Production without filters | 0.600 |

*Strict scoring, where only the gold table row counts. It is a lower bound.*

- **The reranker is the biggest single gain:** +8 points of Recall@8 over fusion.
- **Filters are essential.** Without them, Recall@8 drops to 0.600 and median latency rises from 1.5 s to 48.7 s.
- **The data underneath is clean.** Retrieval and forecasts rest on KPIs and guidance from 32 earnings releases. On 337 hand-checked labels, extraction is 98.5% exact (31.5% with rules alone), and 100% on revenue, EPS and each company's main KPI.

<details>
<summary><b>Full retrieval metrics, ablation and judge audit</b></summary>

**The retriever:**
1. Splits the question into sub-questions.
2. Runs keyword (FTS5) and dense (Qwen3-Embedding-0.6B) search.
3. Fuses them with RRF.
4. Reranks with bge-reranker-v2-m3.
5. Merges into 8 parent chunks.

The agent passes company and period filters.

**Production (with the agent's filters), judged relevance:**

| **Context sufficiency@8** | Hit@8 | nDCG@8 | MRR@8 |
|---|---|---|---|
| **0.898** (0.860–0.932) | 0.983 | 0.885 | 0.818 |

| Recall@1 | Recall@3 | Recall@5 | **Recall@8** |
|---|---|---|---|
| 0.636 | 0.893 | 0.953 | **0.960** (0.938–0.980) |

- **Context sufficiency@8:** the 8 results together state every value the question needs, with an unambiguous metric, company, period and unit. It asks whether the agent *can* answer, not whether one gold chunk ranked high.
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

- **The reranker adds** +8 points of Recall@8 and +13 of Recall@5 over fusion.
- **Fusion barely moves Recall@8** over dense alone, but lifts Recall@20 from 0.81 to 0.92. That gives the reranker better candidates.
- **Near-identical tables repeat every quarter,** so without filters keyword search alone collapses to 0.188.

</details>

### 3. It cuts GAAP EPS error from 24% to 18%, and revenue is near consensus

Walk-forward forecasts for 2026 Q1–Q3. Each is made the day after the previous quarter's release, using only what was public then, and scored on the reported actual. Median % error:

| Target | Forecasts | **Agent** | Driver model (no LLM) | Consensus |
|---|---|---|---|---|
| GAAP diluted EPS | 23 | **17.9%** | 24.3% | – |
| GAAP diluted EPS, same basis | 12 | 12.4% | 12.1% | 17.8% |
| Non-GAAP EPS, same basis | 5 | 8.4% | 6.9% | **5.3%** |
| Revenue | 24 | 2.5% | 2.5% | **2.1%** |

- **GAAP EPS is where the LLM adds value:** across all 23 forecasts, median error falls from 24.3% to 17.9%, mainly on below-the-line items, tax and share count.
- **On the 12 same-basis quarters, it ties the driver model** (12.4% vs. 12.1%), and both beat consensus (17.8%).
- **On non-GAAP EPS, consensus is clearly closer** (5.3% vs. 8.4%). The agent's misses trace to the GAAP forecast underneath, not to the bridge.
- **Revenue is anchored to company guidance,** so the agent rarely moves it. Consensus, with later information, is closer.
- **Consensus is set about 3 months after the agent's forecast date,** so parity is the realistic bar, not a clean win.

**Where the large misses come from:**
- **Shared with the driver model, and consensus was also far off on most:** below-the-line swings at UBER Q1 and Q3, TRIP Q1 and Q3, and LYFT Q3, plus EXPE Q1, whose actual is near zero.
- **Revenue misses where consensus was closer** (LYFT Q1, TRIP Q1 and Q3, UBER Q1, among others): the driver model misses too, which points to the volume and take-rate drivers.
- **Added by the agent:** DASH Q2, CART Q1 and CART Q3 EPS, where it cut costs the driver model already had right, and UBER Q2 revenue, where a take-rate change took it from −0.8% to +3.0%. These are the main targets for the next iteration.

<details>
<summary><b>How each forecast is scored: ballpark, accuracy and pass</b></summary>

**The setup:**
- **The agent** reviews the driver-based model, reads filings, guidance and events, and proposes cited driver changes. 3 votes are averaged.
- **The driver model** is the same model with no LLM.
- **Consensus** is the street estimate from Alpha Vantage: the final estimate before each report. It is licensed for personal use, so it appears only as aggregates and pass/fail results, never as values.
- **EPS consensus** is compared only where its basis matches the actual.

**Two checks per forecast.** First, is it in the ballpark of the actual? If not, was it at least as accurate as consensus?

| Column | Values |
|---|---|
| **Ballpark** | **O** if the error is within ±2% for revenue, or ±10% for EPS (±$0.05 when EPS is near zero). **X** otherwise |
| **Accuracy**<br>(agent vs. consensus) | **agent > consensus:** the agent is closer to the actual by more than a quarter of the ballpark<br>**agent ≈ consensus:** on par, within a quarter of the ballpark of each other (0.5% for revenue, 2.5% for EPS)<br>**agent < consensus:** consensus is closer by more than a quarter of the ballpark |
| **Clear miss** | **X:** missed the ballpark, and the agent's error exceeds consensus's by at least a full ballpark (2% for revenue, 10% or $0.05 for EPS). The street was clearly closer |

**Why these ballparks:**
- **They are at or tighter than the street's own typical miss:** consensus's median error is 2.1% on revenue and 17.8% on same-basis EPS. "Within" means at least as close as the street usually gets.
- **EPS gets a wider ballpark** because one-off items below the operating line move it.
- **The $0.05 floor** keeps near-zero EPS from being judged on percentages: a $0.03 miss on $0.04 is 75%.

A forecast **passes** if it is within the ballpark, or if it missed but the agent is at least as accurate as consensus (> or ≈).

| Forecasts | Within ballpark | Accuracy<br>(agent vs. consensus): > / ≈ / < | **Pass** | Clear miss |
|---|---|---|---|---|
| Revenue | 9 of 24 | 7 / 8 / 9 | **15 of 24** | 5 |
| EPS vs. consensus | 6 of 16 | 5 / 4 / 7 | **10 of 16** | 3 |
| GAAP diluted EPS (accuracy only) | 5 of 23 | | | |
| Non-GAAP EPS (accuracy only) | 6 of 11 | | | |

</details>

<details>
<summary><b>Revenue: all 24 forecasts (15 pass)</b></summary>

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

</details>

<details>
<summary><b>EPS vs. consensus: 16 same-basis forecasts (10 pass)</b></summary>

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

**EPS basis:** non-GAAP EPS here is always the company's own adjusted EPS, forecast by bridging from adjusted EBITDA and calibrated to each company's reported history. Alpha Vantage doesn't label its basis, and providers can mix company, broker and normalized definitions, so the basis is inferred. A quarter is compared on GAAP if Alpha Vantage's recorded EPS is within 5% of the GAAP actual, otherwise on the company's adjusted EPS if it is within 5% of that. 7 quarters match neither and are left out: ABNB Q2, CART Q1, EXPE Q2, LYFT Q1, LYFT Q3, TRIP Q2, TRIP Q3. BKNG Q2 matches both bases (GAAP $2.53, adjusted $2.54): it is listed here under GAAP, and also counts toward the 5 same-basis non-GAAP quarters.

</details>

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

### Limitations

- **One sample per task.** Task success is pass@1 from a single run. The earlier 4-sample baseline (0.936) is within the interval.
- **Small forecast samples.** 24 revenue, 23 GAAP EPS and 11 non-GAAP forecasts. Only 12 and 5 of the EPS forecasts have same-basis consensus, so a few forecasts move the medians.
- **Consensus knows more.** It is set about 3 months after the agent's forecast date.
- **Possible training overlap.** The model's training data may include parts of the forecast period. Every input is point-in-time, but the model's own knowledge can't be filtered.
- **Investigate is the least reliable mode** (0.775).
- **Valuation is illustrative.** The report's price target and rating come from a standard DCF and peer-multiple method, without evaluation. Evaluating and improving it is planned ([#8](https://github.com/Michae1Park/equity-research-agent/issues/8)).
- **LLM judges.** Retrieval relevance and sufficiency are judged by the teacher model and audited by a second model, not by people.

<details>
<summary><b>Methods: leakage, scoring and statistics</b></summary>

- **Point-in-time:** every run reads the store through the as-of filter. Forecasts are made the day after the prior release, and a leakage check confirms no input post-dates the forecast date.
- **Task scoring:** rule-based checks on values, citations, claim verification and declines, on a frozen benchmark (ERA-Bench 1.1.0, Claude-verified tasks). Tasks that need judgment are excluded from these numbers.
- **Baselines:** the 0.234 tools-and-harness baseline was measured on the earlier 480-task set. The 31.5% rules baseline is for KPI and guidance extraction.
- **Confidence intervals:** 95%, bootstrap over tasks or questions.
- **Ballparks:** revenue ±2%, EPS ±10% or ±$0.05, whichever is larger. "Same-basis" means Alpha Vantage's reported EPS is within 5% of the company's actual on that basis.
- **Ensembling:** 3 independent agent runs per forecast. Each driver is averaged, and a run that did not change a driver counts as its default.
- **Versions:** tasks and non-GAAP use agent `1520e32`, and GAAP and revenue use `eb4a438`.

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
3. **Claim auditing**<br>Every number must cite a chunk, KPI, guidance record or model id, and Research's proposed changes must cite the evidence behind them. A claim that fails the check gets one revision. If it still fails, it is shown as unverified, never silently dropped.
4. **Human sign-off**<br>A report, with its rating and price target, stays a draft until a human approves it. Research proposes model changes and tests them in scratch scenarios, but never writes them to the saved model.

</details>

<details>
<summary><b>Worked example: one Ask query, end to end</b></summary>

**Query:** `"What was Uber's gross bookings growth in Q2 2026 and what drove it?"` (`as_of = 2026-11-12`)

1. **KPI lookup (rule 1)**<br>Retrieves Q2 2026 and Q2 2025 gross bookings from structured KPI tables tied to Uber's earnings release, ignoring anything filed on or after `2026-11-12`.
2. **Deterministic math (rule 2)**<br>Computes year-over-year growth with the calculator tool instead of letting the model do the arithmetic.
3. **Qualitative retrieval**<br>Runs hybrid search (keyword + dense, fused with RRF, then reranked) over the Q2 2026 release for the drivers (trips, monthly active consumers, segments).
4. **Structured synthesis**<br>Submits the answer through a typed answer tool, in which every numeric claim cites a `kpi_id` or `chunk_id`.
5. **Claim verification and review (rule 3)**<br>Checks each claimed figure against its cited source and tags it `verified`, `calculated`, `cited` or `unverified`. Unverified claims and uncited numbers go back to the model for one revision. Whatever is still unverified is shown in the UI, not hidden.

</details>

<details>
<summary><b>System layers: what each part does</b></summary>

| Subsystem | Layer | What it does |
|---|---|---|
| **Data plane** (offline build) | **Acquisition** | Fetches 10-Ks, 10-Qs, earnings releases (8-K Ex. 99.1), proxies, Form 4s, XBRL company facts, prices, FRED/ALFRED macro, the equity risk premium, BTS airline passengers and NYC TLC trips into a local cache |
| | **Store** | One SQLite file holding chunks, FTS5, vectors, XBRL facts, extracted KPIs and guidance, market series and saved model versions, read only through the **AsOf** filter |
| **Reasoning and compute** (runtime) | **Retrieval** | Keyword + dense search, fused with RRF, then reranked, over parent-child chunks of every filing |
| | **Model engine** | A history model restated for stock splits and continuing operations, a driver-based forecast anchored to guidance, scratch scenarios, a DCF plus peer-multiple valuation, and an optional non-GAAP EPS bridge |
| | **Agent and planner** | • Tool-calling loop over strict-schema tools (search, financials, KPIs, guidance, calculator, saved reports, model view, scenarios, peers)<br>• Submits a typed answer with cited claims, and failed claims get one review turn<br>• Research compacts older turns to fit long runs, and each model size has its own prompt set<br>• Investigate splits a multi-part question into Ask and Research sub-runs and claim-checks the combined answer |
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

Free-form Ask and Research questions run in the web UI. Their CLI scripts take gold question IDs ([Getting started §5](docs/GETTING_STARTED.md#5-ask-research-and-investigate)).

**Web UI** (Ask, Research, Investigate, and Reports) requires the corpus from steps 2 and 4. `launch.sh` reuses a model server already on :8001, or starts one. `docker compose` starts its own, so stop yours first.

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
