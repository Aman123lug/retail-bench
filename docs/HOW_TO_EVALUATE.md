# How to evaluate your code

Run everything from the **`retail-bench/`** folder.

---

## What you need

| Requirement | Notes |
|-------------|--------|
| Docker + Compose v2 | |
| `./.env` | `OPENROUTER_API_KEY` set ([`.env.example`](../.env.example)) |
| Your agent file | Must define `agent_main(problem_data) -> list` |

**No local `./indexes/` needed for evaluation.** The pulled image `erenhex/retailbench-search-server` already includes the search index. Optional: rebuild indexes via Datapipeline — see [`QUERY_GENERATION.md`](QUERY_GENERATION.md).

---

## One-time setup

```bash
cp .env.example .env          # add OPENROUTER_API_KEY
mkdir -p logs
sudo chown -R 1000:1000 logs  # sandbox writes as UID 1000

docker compose up -d search-server proxy
docker compose build sandbox
docker compose --profile test build test
```

If `search-server` and `proxy` are already running, you can skip `up` and use `--no-deps` on eval runs below.

**After editing `src/agent/`:** `docker compose build sandbox`

**After editing `retailbench/` or scorer code:** also `docker compose --profile test build test`

---

## Evaluate one suite (quick test)

```bash
docker compose --profile test run --no-deps test \
  --agent-file src/agent/YOUR_AGENT.py \
  --problem-file data/suites/combined_30_1.jsonl \
  --max-workers 30
```

Replace `YOUR_AGENT.py` and the suite path as needed.

**Recommendation** Add --skip-reasoning to time and cost efficient when needed.
---

## Evaluate all ten required suites

```bash
docker compose --profile test run --no-deps \
  --entrypoint .venv/bin/python \
  test -m retailbench.batch_test_runner \
  --agent-file src/agent/YOUR_AGENT.py \
  --suite-glob 'data/suites/combined_30_{1,2,3,4,5,6,7,8,9,10}.jsonl' \
  --results-file logs/batch_results_YOUR_AGENT.json \
  --max-workers 30
```

---

## Where results go

| Output | Meaning |
|--------|---------|
| `logs/{agent}_{suite}_0.json` | Per-suite score log (30 problems) |
| `logs/batch_results_*.json` | Summary across suites (batch runner) |
| Terminal | `successful_problems`, `final_score`, pass/fail per problem |

**Check success:** `aggregate.successful_problems` in each suite log (out of 30).

**Headline score:** `final_score` = success rate × reasoning coefficient — see [`SCORING.md`](SCORING.md).

Re-running the same agent + suite creates `_1.json`, `_2.json`, …

---

## Useful flags

Pass these after `test` in the single-suite command:

| Flag | Effect |
|------|--------|
| `--problem-file PATH` | Suite JSONL (default: `data/suites/problem_suite_v3.json`) |
| `--max-workers N` | Parallel problems (e.g. 15–30) |
| `--timeout SECONDS` | Per-suite sandbox timeout (default 1800) |
| `--skip-reasoning` | No reasoning judge → faster, cheaper; `final_score` = success rate only |

Agent LLM models must be in `docker/proxy/model_pairs.json`.

---

## Compare to baselines

```bash
for agent in agent_0 agent_1 agent_2 agent_3; do
  docker compose --profile test run --no-deps \
    --entrypoint .venv/bin/python \
    test -m retailbench.batch_test_runner \
    --agent-file src/agent/${agent}.py \
    --suite-glob 'data/suites/combined_30_{1,2,3,4,5,6,7,8,9,10}.jsonl' \
    --results-file logs/batch_results_${agent}.json \
    --max-workers 30
done
```

For each suite, your agent should beat **max(baseline successful_problems) + 2**. Details: [`REQUIREMENTS.md`](REQUIREMENTS.md).

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `search-server` unhealthy | Wait for healthcheck; `docker compose pull search-server` and restart. Only if you run a **local** search-server build: ensure `indexes/` was built (Datapipeline) |
| Permission denied on `logs/` | `sudo chown -R 1000:1000 logs` |
| Agent changes ignored | `docker compose build sandbox` |
| No API key | Set `OPENROUTER_API_KEY` in `.env` |

---

## See also

- [`SCORING.md`](SCORING.md) — what the numbers mean  
- [`REQUIREMENTS.md`](REQUIREMENTS.md) — acceptance rules  
- [`README.md`](../README.md) — repo overview and services  
