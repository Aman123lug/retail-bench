# Scoring Mechanism

When you run a benchmark, the harness prints and saves a lot of detail (per-problem scores, field breakdowns, judge notes). **The number that matters for ranking is one formula:**

```
final_score = success_rate × reasoning_coefficient
```

That is the whole headline score. Everything else is there to explain *why* a run passed or failed.

Score logs: `logs/{agent}_{suite}_{run_index}.json` (e.g. `logs/agent_3_combined_30_1_0.json`).

---

## Success rate

**What it is:** How many problems the agent **solved correctly**, divided by the suite size (usually 30).

```
success_rate = successful_problems / total_problems
```

In the log, use **`aggregate.successful_problems`** (count) or **`aggregate.success_rate`** (fraction).

**What “solved” means:** The agent called `recommend_product` with product ID(s). The scorer checks those listings against hidden ground truth (`reward` in the suite file — **not** shown to the agent).

| Problem type | Passes when |
|--------------|-------------|
| **Product** | Recommended product matches all constraints (`rule >= 1`) |
| **Shop** | All required products match **and** come from **one shop** |
| **Voucher** | All products match **and** total price after discount is within budget |

If the agent crashes, times out, or never recommends → that problem counts as **failed**.

**Acceptance:** Uses **`successful_problems`** (+2 vs baseline per suite), which is the same as improving **success rate**.

---

## Reasoning coefficient

**What it is:** A multiplier (roughly **0.3 to 1.0**) based on how good the agent’s **thinking / dialogue** looks, judged by a separate LLM after the run.

```
reasoning_coefficient = f(average reasoning quality across problems)
```

| Average reasoning quality | Coefficient |
|---------------------------|-------------|
| **≥ 0.80** | **1.0** (no penalty) |
| **0.0** | **0.30** |
| Between | Scales linearly between 0.3 and 1.0 |

In the log: **`reasoning_summary.reasoning_quality`** and **`reasoning_summary.reasoning_coefficient`**.

The judge looks at whether the agent actually used search results (product IDs, prices, comparisons), not just long generic text.

**Skip reasoning:** Run with `--skip-reasoning` → coefficient is not applied; `final_score = success_rate`.

---

## Why success rate dominates in practice

The shipped baseline agents (`agent_0.py` … `agent_3.py`) already score **high on reasoning** — typically **reasoning quality above 0.80**, so **`reasoning_coefficient` is 1.0 or very close to 1.0**.

So for baselines (and any agent with similar dialogue quality):

```
final_score ≈ success_rate
```

**Improving the benchmark score mostly means solving more problems**, not tweaking reasoning prose.

---

## OpenRouter budget

A full benchmark run uses OpenRouter in **two places:**

1. **Your agent** — search + pick products (most calls during the run).
2. **Reasoning judge** — one extra LLM call **per problem** after scoring (30 per suite).

The **reasoning judge often uses a large share of total API spend**, especially when you run many suites or high parallelism. Plan budget for **agent + judge**, not agent alone.

---

## Quick reference (log file)

| You care about | Field |
|----------------|--------|
| Headline score | `final_score` |
| Problems solved | `aggregate.successful_problems` |
| Success rate | `aggregate.success_rate` |
| Reasoning multiplier | `reasoning_summary.reasoning_coefficient` |
| Per-problem pass/fail | `problems[].passed` |

---

## More detail (optional)

- Run commands: [`HOW_TO_EVALUATE.md`](HOW_TO_EVALUATE.md)
- Pass rules code: `src/agent/scoring.py`
- Product/shop/voucher checks: `src/agent/problem_scorer.py`
- Reasoning judge: `src/agent/reasoning_scorer.py`
- Acceptance rules: [`REQUIREMENTS.md`](REQUIREMENTS.md)
