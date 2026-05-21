"""Tests for ProxyClient — covers per-attempt request logging."""

import json
import os
import tempfile
from unittest.mock import patch, MagicMock

import pytest
import requests

from src.agent.proxy_client import ProxyClient, RequestLog


def _read_jsonl(path) -> list[dict]:
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


@pytest.fixture
def log_path(tmp_path):
    return str(tmp_path / "request_log.jsonl")


@pytest.fixture
def client(log_path, monkeypatch):
    monkeypatch.setenv("REQUEST_LOG_FILE", log_path)
    return ProxyClient(proxy_url="http://proxy:80", max_retries=3, retry_delay=0)


def _ok_response(payload=None):
    r = MagicMock(spec=requests.Response)
    r.status_code = 200
    r.json.return_value = payload or {"ok": True}
    return r


def _status_response(code: int):
    r = MagicMock(spec=requests.Response)
    r.status_code = code
    r.json.return_value = {}
    return r


def test_post_logs_one_attempt_on_success(client, log_path):
    with patch("src.agent.proxy_client.requests.post", return_value=_ok_response()):
        client.post("/inference/chat", json_data={"messages": []})

    entries = _read_jsonl(log_path)
    attempts = [e for e in entries if e["kind"] == "attempt"]
    summaries = [e for e in entries if e["kind"] == "summary"]

    assert len(attempts) == 1
    assert attempts[0]["attempt"] == 0
    assert attempts[0]["status_code"] == 200
    assert attempts[0]["method"] == "POST"
    assert attempts[0]["path"] == "/inference/chat"
    assert "error_class" not in attempts[0]
    assert len(summaries) == 1


def test_post_logs_attempt_per_retry_on_5xx(client, log_path):
    responses = [_status_response(503), _status_response(503), _ok_response()]
    with patch("src.agent.proxy_client.requests.post", side_effect=responses), \
         patch("src.agent.proxy_client.time.sleep"):
        client.post("/inference/chat", json_data={"messages": []})

    attempts = [e for e in _read_jsonl(log_path) if e["kind"] == "attempt"]
    assert [a["attempt"] for a in attempts] == [0, 1, 2]
    assert [a["status_code"] for a in attempts] == [503, 503, 200]


def test_post_records_error_class_on_timeout(client, log_path):
    """A hung HTTP call surfaces as an attempt with error_class=ReadTimeout."""
    with patch(
        "src.agent.proxy_client.requests.post",
        side_effect=requests.exceptions.ReadTimeout("read timed out"),
    ), patch("src.agent.proxy_client.time.sleep"):
        result = client.post("/inference/chat", json_data={"messages": []})

    assert result is None
    attempts = [e for e in _read_jsonl(log_path) if e["kind"] == "attempt"]
    assert len(attempts) == 3
    for a in attempts:
        assert a["status_code"] is None
        assert a["error_class"] == "ReadTimeout"
        assert "duration_ms" in a


def test_attempt_duration_ms_present_per_call(client, log_path):
    """Each attempt entry carries its own duration_ms (not a cumulative roll-up)."""
    with patch(
        "src.agent.proxy_client.requests.post",
        side_effect=[_status_response(503), _ok_response()],
    ), patch("src.agent.proxy_client.time.sleep"):
        client.post("/search/find_product")

    attempts = [e for e in _read_jsonl(log_path) if e["kind"] == "attempt"]
    assert len(attempts) == 2
    for a in attempts:
        assert isinstance(a["duration_ms"], (int, float))
        assert a["duration_ms"] >= 0


def test_get_logs_attempts_too(client, log_path):
    with patch("src.agent.proxy_client.requests.get", return_value=_ok_response()):
        client.get("/search/find_product", params={"q": "shoes"})

    attempts = [e for e in _read_jsonl(log_path) if e["kind"] == "attempt"]
    assert len(attempts) == 1
    assert attempts[0]["method"] == "GET"
    assert attempts[0]["path"] == "/search/find_product"


def test_summary_entry_still_written(client, log_path):
    """Existing per-call summary entry is preserved (judge consumes it)."""
    with patch("src.agent.proxy_client.requests.post", return_value=_ok_response()):
        client.post("/search/find_product")

    summaries = [e for e in _read_jsonl(log_path) if e["kind"] == "summary"]
    assert len(summaries) == 1
    assert summaries[0]["path"] == "/search/find_product"
    assert summaries[0]["status_code"] == 200


def test_request_log_disabled_when_no_file(monkeypatch):
    """No env var -> attempts and summaries are silently skipped."""
    monkeypatch.delenv("REQUEST_LOG_FILE", raising=False)
    rl = RequestLog(None)
    rl.record_attempt("POST", "/inference/chat", 0, 100.0, status_code=200)
    rl.record("POST", "/inference/chat", duration_ms=100.0, status_code=200)
    # No assertions on file content — call must just not raise.


class TestRequestLog:
    """Tests for proxy call request logging."""

    def test_inference_body_preserved(self):
        with tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False) as f:
            path = f.name
        try:
            log = RequestLog(log_file=path)
            messages = [{"role": "user", "content": "very long prompt..."}]
            log.record(
                method="POST",
                path="/inference/chat/completions",
                json_data={
                    "model": "gpt-4",
                    "messages": messages,
                    "temperature": 0.7,
                },
                status_code=200,
                duration_ms=2000.0,
            )

            with open(path) as f:
                entry = json.loads(f.readline())

            assert entry["json_data"]["messages"] == messages
            assert entry["json_data"]["model"] == "gpt-4"
            assert entry["json_data"]["temperature"] == 0.7
        finally:
            os.unlink(path)

    def test_large_response_preserved(self):
        with tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False) as f:
            path = f.name
        try:
            log = RequestLog(log_file=path)
            large_body = {"data": "x" * 3000}
            log.record(
                method="GET",
                path="/search/find_product",
                status_code=200,
                response_body=large_body,
                duration_ms=100.0,
            )

            with open(path) as f:
                entry = json.loads(f.readline())

            assert entry["response"] == large_body
            assert "response_truncated" not in entry
            assert "response_length" not in entry
        finally:
            os.unlink(path)

    def test_find_product_extracts_result_ids_alongside_full_response(self):
        with tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False) as f:
            path = f.name
        try:
            log = RequestLog(log_file=path)
            large_results = [
                {"product_id": f"pid-{i}", "title": "x" * 300, "price": 100.0}
                for i in range(10)
            ]
            log.record(
                method="GET",
                path="/search/find_product",
                params={"q": "laptop"},
                status_code=200,
                response_body=large_results,
                duration_ms=100.0,
            )

            with open(path) as f:
                entry = json.loads(f.readline())

            assert entry["response"] == large_results
            assert entry["result_product_ids"] == [f"pid-{i}" for i in range(10)]
            assert "response_truncated" not in entry
        finally:
            os.unlink(path)

    def test_inference_response_preserves_usage_for_judge(self):
        """Regression: judge reads response.usage.completion_tokens; truncation
        used to strip the entire response body, breaking token tracking."""
        with tempfile.NamedTemporaryFile(suffix=".jsonl", delete=False) as f:
            path = f.name
        try:
            log = RequestLog(log_file=path)
            full_inference_response = {
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "y" * 5000},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 800,
                    "completion_tokens": 1200,
                    "total_tokens": 2000,
                },
            }
            log.record(
                method="POST",
                path="/inference/chat/completions",
                status_code=200,
                response_body=full_inference_response,
                duration_ms=2500.0,
            )

            with open(path) as f:
                entry = json.loads(f.readline())

            assert entry["response"]["usage"]["completion_tokens"] == 1200
            assert entry["response"]["choices"][0]["finish_reason"] == "stop"
        finally:
            os.unlink(path)
