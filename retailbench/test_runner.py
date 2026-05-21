"""Local agent testing — run an agent against test problems and print score.

Usage (via Docker Compose):
    docker compose run test --agent-file my_agent.py

Usage (direct):
    python -m retailbench.test_runner --agent-file my_agent.py
"""

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypedDict

# Search server URL for ProblemScorer product lookups — must be set BEFORE
# importing ProblemScorer, which reads SEARCH_SERVER_URL at module level.
SEARCH_SERVER_URL = os.environ.get("SEARCH_SERVER_URL", "http://search-server:5632")
os.environ.setdefault("SEARCH_SERVER_URL", SEARCH_SERVER_URL)

from src.agent.problem_scorer import ProblemScorer  # noqa: E402
from src.agent.scoring import is_problem_successful, compute_aggregate  # noqa: E402
from src.agent.reasoning_scorer import score_reasoning_quality  # noqa: E402
from src.agent.scoring import reasoning_coefficient, blend_final_score  # noqa: E402
from src.agent.types import AggregateScore, ScoreDict  # noqa: E402

from retailbench.sandbox import (  # noqa: E402
    SANDBOX_IMAGE,
    HOST_PROJECT_DIR,
    host_path,
    load_problems,
    build_sandbox_command,
    attach_title_embeddings,
)

DEFAULT_PROBLEM_FILE = "data/suites/problem_suite_v3.json"


class ReasoningEntry(TypedDict):
    score: float
    explanation: str
    model: str


class ProblemScoreEntry(TypedDict):
    index: int
    query: str
    category: str
    scored: bool
    passed: bool
    score: ScoreDict | None
    reasoning: ReasoningEntry | None


class ReasoningSummary(TypedDict):
    reasoning_quality: float
    reasoning_coefficient: float
    judge_inference_failed: int
    judge_inference_total: int


class ScoreRunResult(TypedDict):
    final_score: float
    agent: str
    problem_file: str
    run_index: int
    skip_reasoning: bool
    provider: str | None
    problems: list[ProblemScoreEntry]
    aggregate: AggregateScore | None
    reasoning_summary: ReasoningSummary | None


def _write_jsonl(problems: list[dict], output_path: Path) -> None:
    """Write problems as JSONL (sandbox expects this format)."""
    with open(output_path, "w") as f:
        for p in problems:
            f.write(json.dumps(p) + "\n")


_OPENROUTER_INFERENCE_BASE_URL = "https://openrouter.ai/api/v1"


def _resolve_inference_credentials() -> tuple[str | None, str | None, str | None]:
    """Resolve (api_key, provider, base_url) for the local test rig (OpenRouter only).

    Returns ``(OPENROUTER_API_KEY, "openrouter", openrouter_base_url)`` when the
    key is set; otherwise ``(None, None, None)``.
    """
    or_key = os.environ.get("OPENROUTER_API_KEY")
    if or_key:
        return or_key, "openrouter", _OPENROUTER_INFERENCE_BASE_URL
    return None, None, None


def score_log_path(agent_path: Path, problem_path: Path, logs_dir: Path) -> tuple[Path, int]:
    """Return the next available score log path and run index."""
    prefix = f"{agent_path.stem}_{problem_path.stem}_"
    run_index = 0
    while (logs_dir / f"{prefix}{run_index}.json").exists():
        run_index += 1
    return logs_dir / f"{prefix}{run_index}.json", run_index


def _problem_category(problem: dict) -> str:
    return problem.get("category", "Product").lower()


def _build_problem_entries(
    problems: list[dict],
    scored_by_query: dict[str, dict],
    reasoning_by_query: dict[str, ReasoningEntry],
) -> list[ProblemScoreEntry]:
    """Merge suite problems with scored results (unscored → score null)."""
    entries: list[ProblemScoreEntry] = []
    for index, problem in enumerate(problems):
        query = problem.get("query", "")
        category = _problem_category(problem)
        scored_item = scored_by_query.get(query)
        score_dict = scored_item["score_dict"] if scored_item else None
        scored = score_dict is not None
        passed = is_problem_successful(score_dict, category) if scored else False
        entries.append(
            {
                "index": index,
                "query": query,
                "category": category,
                "scored": scored,
                "passed": passed,
                "score": score_dict,
                "reasoning": reasoning_by_query.get(query),
            }
        )
    return entries


def write_score_log(path: Path, result: ScoreRunResult) -> None:
    """Persist score run result as JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "agent": result["agent"],
        "problem_file": result["problem_file"],
        "run_index": result["run_index"],
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "skip_reasoning": result["skip_reasoning"],
        "provider": result["provider"],
        "problems": result["problems"],
        "aggregate": result["aggregate"],
        "final_score": result["final_score"],
    }
    if result["reasoning_summary"] is not None:
        payload["reasoning_summary"] = result["reasoning_summary"]
    with open(path, "w") as f:
        json.dump(payload, f, indent=2)


def _score_output(
    output_file: Path,
    problems: list[dict],
    *,
    agent_stem: str,
    problem_stem: str,
    run_index: int,
    api_key: str | None = None,
    provider: str | None = None,
    skip_reasoning: bool = False,
) -> ScoreRunResult:
    """Score agent output using ProblemScorer and reasoning judge."""

    empty_result = ScoreRunResult(
        final_score=-1.0,
        agent=agent_stem,
        problem_file=problem_stem,
        run_index=run_index,
        skip_reasoning=skip_reasoning,
        provider=provider,
        problems=[],
        aggregate=None,
        reasoning_summary=None,
    )

    rewards = {}
    vouchers = {}
    task_for_query = {}
    for p in problems:
        query = p.get("query", "")
        reward = p.get("reward")
        category = _problem_category(p)
        if query and reward:
            attach_title_embeddings(reward, p.get("reward_title_embeddings"))
            rewards[query] = reward
            task_for_query[query] = category
            voucher = p.get("voucher")
            if voucher:
                vouchers[query] = voucher

    scorers = {}
    for task in set(task_for_query.values()):
        task_rewards = {q: r for q, r in rewards.items() if task_for_query[q] == task}
        task_vouchers = {
            q: v for q, v in vouchers.items() if task_for_query.get(q) == task
        }
        scorers[task] = ProblemScorer(
            task=task, rewards=task_rewards, vouchers=task_vouchers
        )

    scores = []
    dialogues = []
    with open(output_file) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parsed = json.loads(line)
            if not parsed:
                continue
            if isinstance(parsed, dict):
                if parsed.get("status") and parsed.get("status") != "SUCCESS":
                    continue
                output = parsed.get("dialogue") or []
            else:
                output = parsed
            if not output:
                continue
            query = output[0].get("extra_info", {}).get("query", "")
            if query not in rewards:
                continue

            task = task_for_query[query]
            score = scorers[task].score_problem(query=query, output=output)
            scores.append({"score_dict": score, "category": task, "query": query})
            dialogues.append(output)

            gt = score.get("gt", 0)
            rule = score.get("rule", 0)
            status = "PASS" if is_problem_successful(score, task) else "FAIL"
            short_query = query[:55] + "..." if len(query) > 55 else query
            print(f"  [{status}] {task:8s} gt={gt:.2f} rule={rule:.2f} | {short_query}")

    if not scores:
        print("Warning: No problems scored", file=sys.stderr)
        return empty_result

    agg = compute_aggregate(scores, total_problems=len(problems))

    categories = sorted(set(s["category"] for s in scores))
    if len(categories) > 1:
        print()
        for cat in categories:
            cat_scores = [s for s in scores if s["category"] == cat]
            cat_pass = sum(1 for s in cat_scores if is_problem_successful(s["score_dict"], cat))
            print(f"  {cat:8s}: {cat_pass}/{len(cat_scores)} passed ({len(cat_scores)} problems)")

    print()
    print(f"Ground truth rate: {agg['ground_truth_rate']:.3f}")
    print(f"Success rate:      {agg['success_rate']:.3f}")
    print(f"Format score:      {agg['format_score']:.3f}")
    print(f"Field matching:    {agg['field_matching']:.3f}")

    success_rate = agg["success_rate"]
    scored_by_query = {s["query"]: s for s in scores}
    reasoning_by_query: dict[str, ReasoningEntry] = {}
    reasoning_summary: ReasoningSummary | None = None
    final_score = success_rate

    if not skip_reasoning and api_key:
        print()
        print("Scoring reasoning quality...")
        reasoning_scores = []
        total_failed = 0
        total_calls = 0
        for i, dialogue in enumerate(dialogues):
            query = scores[i]["query"]
            short_query = query[:55] + "..." if len(query) > 55 else query
            result = score_reasoning_quality(
                dialogue, api_key=api_key, provider=provider or "openrouter"
            )
            reasoning_scores.append(result["score"])
            total_failed += result["inference_failed"]
            total_calls += result["inference_total"]
            reasoning_by_query[query] = {
                "score": result["score"],
                "explanation": result["explanation"],
                "model": result["model"],
            }
            print(f"  [{result['score']:.1f}] {short_query}")

        if reasoning_scores:
            avg_quality = sum(reasoning_scores) / len(reasoning_scores)
            coeff = reasoning_coefficient(avg_quality)
            final_score = blend_final_score(success_rate, avg_quality)
            reasoning_summary = {
                "reasoning_quality": avg_quality,
                "reasoning_coefficient": coeff,
                "judge_inference_failed": total_failed,
                "judge_inference_total": total_calls,
            }

            print()
            print(f"Reasoning quality: {avg_quality:.3f}")
            print(f"Reasoning coeff:   {coeff:.3f}")
            if total_failed > 0:
                print(f"Judge failures:    {total_failed}/{total_calls}")
            print()
            print(
                f"Final score:       {final_score:.4f}  "
                f"(success_rate {success_rate:.3f} × coefficient {coeff:.3f})"
            )

    problem_entries = _build_problem_entries(
        problems, scored_by_query, reasoning_by_query
    )

    return ScoreRunResult(
        final_score=final_score,
        agent=agent_stem,
        problem_file=problem_stem,
        run_index=run_index,
        skip_reasoning=skip_reasoning,
        provider=provider,
        problems=problem_entries,
        aggregate=agg,
        reasoning_summary=reasoning_summary,
    )


def run_test(
    agent_file: str,
    problem_file: str = DEFAULT_PROBLEM_FILE,
    max_workers: int = 3,
    timeout: int = 1800,
    skip_reasoning: bool = False,
) -> float:
    """Run agent against test problems and return score."""
    agent_path = Path(agent_file)
    if not agent_path.is_absolute() and not agent_path.exists():
        for prefix in [Path("/workspace"), Path("/app"), Path(".")]:
            candidate = prefix / agent_file
            if candidate.exists():
                agent_path = candidate
                break
    if not agent_path.exists():
        print(f"Error: Agent file not found: {agent_path}", file=sys.stderr)
        return -1.0

    logs_dir = Path("/app/logs") if HOST_PROJECT_DIR else Path("logs")
    logs_dir.mkdir(parents=True, exist_ok=True)
    eval_id = "local-test"
    output_file = logs_dir / f"sandbox_output_{eval_id}.jsonl"

    if output_file.exists():
        output_file.unlink()

    host_agent = host_path(str(agent_path.resolve()))
    host_logs = host_path(str(logs_dir.resolve()))

    problem_path = Path(problem_file)
    if not problem_path.is_absolute():
        for prefix in [Path("/workspace"), Path("/app"), Path(".")]:
            candidate = prefix / problem_file
            if candidate.exists():
                problem_path = candidate
                break

    if not problem_path.exists():
        print(f"Error: Problem file not found: {problem_file}", file=sys.stderr)
        return -1.0

    problems = load_problems(problem_path)
    if not problems:
        print(f"Error: No problems loaded from {problem_file}", file=sys.stderr)
        return -1.0

    sandbox_problems = logs_dir / "test_problems.jsonl"
    _write_jsonl(problems, sandbox_problems)
    host_problem = host_path(str(sandbox_problems.resolve()))

    print(f"Agent:    {agent_path.name}")
    print(f"Problems: {problem_path.name} ({len(problems)} problems)")
    print(f"Image:    {SANDBOX_IMAGE}")
    print()
    print("Starting sandbox...")

    api_key, provider, base_url = _resolve_inference_credentials()
    print(f"Provider: {provider or '(none)'}")
    cmd = build_sandbox_command(
        agent_host_path=host_agent,
        logs_host_path=host_logs,
        problem_file_arg="/tmp/test_problems.jsonl",
        output_path=f"/app/logs/sandbox_output_{eval_id}.jsonl",
        extra_volumes=[(host_problem, "/tmp/test_problems.jsonl")],
        max_workers=max_workers,
        inference_access_token=api_key,
        inference_base_url=base_url,
    )

    try:
        result = subprocess.run(cmd, timeout=timeout)
    except subprocess.TimeoutExpired:
        print(f"Error: Sandbox timed out ({timeout}s limit)", file=sys.stderr)
        return -1.0
    except Exception as e:
        print(f"Error running sandbox: {e}", file=sys.stderr)
        return -1.0

    if not output_file.exists():
        if result.returncode != 0:
            print(f"Error: Sandbox exited with code {result.returncode}", file=sys.stderr)
        print("Error: No output file produced", file=sys.stderr)
        return -1.0

    if result.returncode != 0:
        print(f"Warning: Sandbox exited with code {result.returncode}, scoring partial results", file=sys.stderr)

    print()
    print("Scoring results...")

    log_path, run_index = score_log_path(agent_path, problem_path, logs_dir)

    score_result = _score_output(
        output_file,
        problems,
        agent_stem=agent_path.stem,
        problem_stem=problem_path.stem,
        run_index=run_index,
        api_key=api_key,
        provider=provider,
        skip_reasoning=skip_reasoning,
    )

    if score_result["final_score"] >= 0:
        write_score_log(log_path, score_result)
        try:
            display_path = log_path.relative_to(Path.cwd())
        except ValueError:
            display_path = log_path
        print(f"Score log: {display_path}")

    return score_result["final_score"]


def main():
    parser = argparse.ArgumentParser(
        prog="test_runner",
        description="Test an agent locally against benchmark problems",
    )
    parser.add_argument(
        "--agent-file",
        required=True,
        help="Path to the agent Python file to test",
    )
    parser.add_argument(
        "--problem-file",
        default=DEFAULT_PROBLEM_FILE,
        help=f"Path to problem file, JSON or JSONL (default: {DEFAULT_PROBLEM_FILE})",
    )
    parser.add_argument(
        "--max-workers",
        type=int,
        default=3,
        help="Maximum parallel workers for sandbox execution (default: 3)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=1800,
        help="Timeout in seconds for sandbox execution (default: 1800)",
    )
    parser.add_argument(
        "--skip-reasoning",
        action="store_true",
        help="Skip reasoning quality scoring to save inference API calls",
    )

    args = parser.parse_args()

    api_key, provider, _ = _resolve_inference_credentials()
    if not api_key:
        print(
            "Error: no OpenRouter API key set.\n"
            "  Set OPENROUTER_API_KEY in your shell or copy .env.example to .env\n"
            "  and fill it in.\n"
            "  Get a key at https://openrouter.ai/.",
            file=sys.stderr,
        )
        sys.exit(2)

    score = run_test(args.agent_file, args.problem_file, args.max_workers, args.timeout, args.skip_reasoning)

    if score < 0:
        print("\nTest FAILED")
        sys.exit(1)

    print()
    print(f"{'═' * 40}")
    print(f"  SCORE: {score:.4f}")
    print(f"{'═' * 40}")
    sys.exit(0)


if __name__ == "__main__":
    main()
