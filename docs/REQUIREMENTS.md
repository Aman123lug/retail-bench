# Requirements

Build a shopping agent that beats the shipped baselines on **ten fixed benchmark suites**.

| | |
|---|---|
| **Timeline** | 2 days from acceptance |
| **Payment** | **$500 USD** after verified acceptance |
| **Deliverable** | One Python agent file + reproducible score logs |

**Note:** Baseline code (`agent_0` … `agent_3`) is mostly fixed workflows that use LLMs to pick similar products—not a general ReAct agent. Your solution should still implement `agent_main` and pass the harness.

---

## Goal

On **each** suite below:

```
your successful_problems  ≥  any of (agent_0 … agent_3 on that suite) + 2
```

- **30 problems per suite** → need **+2 passed problems** vs agent_0 ... agent_3
- Rule applies to **all ten suites**, not an average across suites.

Metric: **`aggregate.successful_problems`** in the score log. Details: [`SCORING.md`](SCORING.md).

---

## Suites (do not modify)

```
data/suites/combined_30_1.jsonl
…
data/suites/combined_30_10.jsonl
```

Each file: **10 Product + 10 Shop + 10 Voucher**.

---

## Baselines

| File |
|------|
| `src/agent/agent_0.py` |
| `src/agent/agent_1.py` |
| `src/agent/agent_2.py` |
| `src/agent/agent_3.py` |

Implementation and performance of thse 4 files are quite similar.

Commands: [`HOW_TO_EVALUATE.md`](HOW_TO_EVALUATE.md).

---

## Agent contract

```python
def agent_main(problem_data: dict) -> list[dict]:
    ...
```

| | |
|---|---|
| **Input** | `query` (and metadata). **`reward` is removed** before run. |
| **Output** | Dialogue steps: tool calls, thinking, `recommend_product`, then `terminate`. |
| **Template** | `src/agent/agent.py` |

Shop and voucher tasks need correct product **order** and voucher **budget** logic—see baselines.

---

## Rules

1. Use **`ProxyClient`** only: `/search/*` and `/inference/*` (OpenRouter).
2. LLM models must be in `docker/proxy/model_pairs.json`.
3. Do not read or hardcode suite **`reward`** / ground-truth IDs.
4. Do not change suites, scorer, proxy allowlist, or infrastructure to inflate scores.
5. After `src/agent/` edits: `docker compose build sandbox`.

Full eval steps: [`HOW_TO_EVALUATE.md`](HOW_TO_EVALUATE.md).

**Runtime:** 300 problems (30 × 10 suites). Plan OpenRouter budget for agent + reasoning judge ([`SCORING.md`](SCORING.md)).

---

## Submission (within 2 days)

1. Agent file (e.g. `src/agent/agent_submission.py`)
2. `logs/batch_results_<agent>.json`
3. Ten score logs — one per `combined_30_{1..10}`
4. Table: per suite — max baseline successes, your successes, delta (all deltas **≥ +2**)
5. Short write-up (≤ 1 page): approach, models, changes vs baselines
6. Exact `docker compose` command used

We re-run in our environment. Payment after verification.

---

## Disqualifiers

- Gaming scorer, suites, or infra
- Hardcoded answers
- External services not in the harness
- Missing logs or failed runs (`score: -1`)

---

## Docs

| Topic | File |
|-------|------|
| Evaluate | [`HOW_TO_EVALUATE.md`](HOW_TO_EVALUATE.md) |
| Scoring | [`SCORING.md`](SCORING.md) |
| New suites (optional) | [`QUERY_GENERATION.md`](QUERY_GENERATION.md) |
| Repo overview | [`README.md`](../README.md) |
