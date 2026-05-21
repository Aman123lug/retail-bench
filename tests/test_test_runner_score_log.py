"""Tests for score log path selection and structured scoring output."""

import json
from pathlib import Path
from unittest import mock

import pytest

from retailbench.test_runner import (
    _build_problem_entries,
    _score_output,
    score_log_path,
    write_score_log,
)


def test_score_log_path_first_run(tmp_path):
    agent = tmp_path / "agent_test.py"
    suite = tmp_path / "problem_suite_v3.json"
    agent.touch()
    suite.touch()

    path, run_index = score_log_path(agent, suite, tmp_path)
    assert path.name == "agent_test_problem_suite_v3_0.json"
    assert run_index == 0


def test_score_log_path_increments(tmp_path):
    agent = tmp_path / "agent_test.py"
    suite = tmp_path / "problem_suite_v3.json"
    agent.touch()
    suite.touch()
    (tmp_path / "agent_test_problem_suite_v3_0.json").write_text("{}")

    path, run_index = score_log_path(agent, suite, tmp_path)
    assert path.name == "agent_test_problem_suite_v3_1.json"
    assert run_index == 1


def test_write_score_log_roundtrip(tmp_path):
    result = {
        "final_score": 1.0,
        "agent": "agent_test",
        "problem_file": "problem_suite_v3",
        "run_index": 0,
        "skip_reasoning": True,
        "provider": "openrouter",
        "problems": [],
        "aggregate": None,
        "reasoning_summary": None,
    }
    out = tmp_path / "agent_test_problem_suite_v3_0.json"
    write_score_log(out, result)
    data = json.loads(out.read_text())
    assert data["final_score"] == 1.0
    assert data["agent"] == "agent_test"
    assert "timestamp" in data


def test_build_problem_entries_merges_unscored():
    problems = [
        {"query": "q1", "category": "Product", "reward": {}},
        {"query": "q2", "category": "Product", "reward": {}},
    ]
    scored = {
        "q1": {
            "score_dict": {"gt": 1.0, "rule": 1.0, "format": 0.6},
            "category": "product",
            "query": "q1",
        }
    }
    entries = _build_problem_entries(problems, scored, {})
    assert len(entries) == 2
    assert entries[0]["scored"] is True
    assert entries[0]["passed"] is True
    assert entries[1]["scored"] is False
    assert entries[1]["score"] is None


def test_score_output_structured_result(tmp_path):
    problems = [
        {
            "query": "find red shoes",
            "category": "Product",
            "reward": {"product_id": "1", "title": ["Red Shoes"]},
        }
    ]
    dialogue = [
        {
            "extra_info": {"query": "find red shoes", "step": 1, "timestamp": 1},
            "completion": {"content": "done", "reasoning_content": "", "message": {}},
        }
    ]
    output_file = tmp_path / "sandbox_output.jsonl"
    output_file.write_text(
        json.dumps({"status": "SUCCESS", "dialogue": dialogue}) + "\n"
    )

    mock_score = {"gt": 1.0, "rule": 1.0, "format": 0.8, "product": 1.0}
    with mock.patch("retailbench.test_runner.ProblemScorer") as MockScorer:
        MockScorer.return_value.score_problem.return_value = mock_score
        result = _score_output(
            output_file,
            problems,
            agent_stem="agent_test",
            problem_stem="suite_v1",
            run_index=0,
            skip_reasoning=True,
        )

    assert result["final_score"] == pytest.approx(1.0)
    assert result["aggregate"]["success_rate"] == pytest.approx(1.0)
    assert len(result["problems"]) == 1
    assert result["problems"][0]["scored"] is True
    assert result["problems"][0]["score"]["gt"] == 1.0


def test_score_output_no_dialogues_returns_failure(tmp_path):
    problems = [{"query": "q", "category": "Product", "reward": {}}]
    output_file = tmp_path / "empty.jsonl"
    output_file.write_text("")

    result = _score_output(
        output_file,
        problems,
        agent_stem="a",
        problem_stem="s",
        run_index=0,
        skip_reasoning=True,
    )
    assert result["final_score"] == -1.0
    assert result["problems"] == []
