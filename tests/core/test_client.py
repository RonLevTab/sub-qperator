from __future__ import annotations

import json
import os

import httpx
import openai
import pytest

from sub_qperator.engine import client as client_module
from sub_qperator.engine.client import SubQClient, load_env

OK_BODY = {
    "id": "c1",
    "object": "chat.completion",
    "created": 0,
    "model": "subq-savant-1.4",
    "choices": [
        {
            "index": 0,
            "finish_reason": "stop",
            "message": {"role": "assistant", "content": '{"summary": "x"}', "reasoning": "thought it over"},
        }
    ],
    "usage": {
        "prompt_tokens": 1000,
        "completion_tokens": 50,
        "total_tokens": 1050,
        "prompt_tokens_details": {"cached_tokens": 900},
        "completion_tokens_details": {"reasoning_tokens": 30},
    },
}


@pytest.fixture
def sleeps(monkeypatch) -> list[float]:
    waits: list[float] = []
    monkeypatch.setattr(client_module.time, "sleep", waits.append)
    return waits


def _client(responses: list[httpx.Response], seen: list[httpx.Request]) -> SubQClient:
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return queue.pop(0)

    c = SubQClient(api_key="test-key", base_url="http://subq.test/v1", max_attempts=5)
    c._client = openai.OpenAI(
        api_key="test-key", base_url="http://subq.test/v1", max_retries=0,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    return c


def _call(c: SubQClient):
    return c.complete([{"role": "user", "content": "hi"}], response_format=None, effort="low", max_tokens=100, cache_key="cd-abc")


def _limited() -> httpx.Response:
    return httpx.Response(429, json={"error": {"message": "Concurrent input tokens limit exceeded"}})


def test_429_twice_then_success(sleeps) -> None:
    seen: list[httpx.Request] = []
    answer = _call(_client([_limited(), _limited(), httpx.Response(200, json=OK_BODY)], seen))
    assert answer.error is None
    assert answer.attempts == 3
    assert len(seen) == 3
    assert len(sleeps) == 2 and all(w > 0 for w in sleeps)
    assert answer.content == '{"summary": "x"}'
    assert answer.finish_reason == "stop"


def test_request_body(sleeps) -> None:
    seen: list[httpx.Request] = []
    _call(_client([httpx.Response(200, json=OK_BODY)], seen))
    body = json.loads(seen[0].content)
    assert body["reasoning_effort"] == "low"
    assert body["prompt_cache_key"] == "cd-abc"
    assert body["max_tokens"] == 100
    assert "response_format" not in body
    assert seen[0].headers["authorization"] == "Bearer test-key"


def test_400_is_not_retried(sleeps) -> None:
    seen: list[httpx.Request] = []
    answer = _call(_client([httpx.Response(400, json={"error": {"message": "bad schema"}})], seen))
    assert answer.error.startswith("HTTP 400")
    assert answer.attempts == 1
    assert answer.content is None
    assert len(seen) == 1 and sleeps == []


def test_server_errors_exhaust_attempts(sleeps) -> None:
    seen: list[httpx.Request] = []
    c = _client([httpx.Response(500, json={"error": {"message": "boom"}}) for _ in range(5)], seen)
    answer = _call(c)
    assert answer.error and "InternalServerError" in answer.error
    assert answer.attempts == 5
    assert len(sleeps) == 4


def test_usage_and_reasoning_read(sleeps) -> None:
    answer = _call(_client([httpx.Response(200, json=OK_BODY)], []))
    assert answer.usage == {"prompt_tokens": 1000, "cached_tokens": 900, "completion_tokens": 50, "reasoning_tokens": 30}
    assert answer.reasoning == "thought it over"
    assert answer.model == "subq-savant-1.4"


def test_usage_without_details(sleeps) -> None:
    body = {**OK_BODY, "usage": {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12}}
    body["choices"] = [{"index": 0, "finish_reason": "length", "message": {"role": "assistant", "content": None}}]
    answer = _call(_client([httpx.Response(200, json=body)], []))
    assert answer.usage == {"prompt_tokens": 10, "cached_tokens": 0, "completion_tokens": 2, "reasoning_tokens": 0}
    assert answer.reasoning is None
    assert answer.finish_reason == "length"


def test_load_env_keeps_existing(tmp_path, monkeypatch) -> None:
    env = tmp_path / ".env"
    env.write_text('# comment\nCD_TEST_NEW="fresh"\nCD_TEST_SET=from-file\nnot a line\n', encoding="utf-8")
    monkeypatch.setenv("CD_TEST_SET", "from-shell")
    monkeypatch.delenv("CD_TEST_NEW", raising=False)
    load_env(env)
    assert os.environ["CD_TEST_NEW"] == "fresh"
    assert os.environ["CD_TEST_SET"] == "from-shell"
    monkeypatch.delenv("CD_TEST_NEW")


def test_load_env_missing_file(tmp_path) -> None:
    load_env(tmp_path / "absent.env")
