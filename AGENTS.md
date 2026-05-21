# retail-bench — agent notes

Local RetailBench harness (Docker Compose: `search-server`, `proxy`, `sandbox`, `test` profile).

## Task requirements

- **`docs/REQUIREMENTS.md`** — beat baselines by **+2 successful problems on each** of `data/suites/combined_30_{1..10}.jsonl` (30 problems/suite). 2 days; $500 on verified acceptance.
- **`docs/HOW_TO_EVALUATE.md`** — Docker setup, single/batch eval commands, log paths, flags.
- **`docs/SCORING.md`** — `final_score = success_rate × reasoning_coefficient`; baselines keep reasoning quality ≥0.8 so score ≈ success rate; judge uses heavy OpenRouter spend.
- **`docs/QUERY_GENERATION.md`** — optional suitegen: `documents.jsonl` + local `indexes/` via Datapipeline; eval uses Docker search image (index prebuilt).
- Baselines: `src/agent/agent_0.py` … `agent_3.py`. Their performance is **similar** (~15–24/30 per suite); acceptance uses **max baseline per suite + 2**, not average across agents.
- Primary metric: `aggregate.successful_problems` in `logs/{agent}_{suite}_{run_index}.json`. Batch eval: `python -m retailbench.batch_test_runner` (see `README.md`).

## Conventions

- Agent entry: `agent_main(problem_data: dict) -> list[dict]`; `reward` stripped at runtime.
- Rebuild sandbox after `src/agent/` edits: `docker compose build sandbox`.
- OpenRouter-only inference; allowlist in `docker/proxy/model_pairs.json`.
- Host pytest: `cd docker/evaluate && uv sync …` then `docker/evaluate/.venv/bin/python -m pytest tests/ -v --ignore=tests/integration` from repo root.
