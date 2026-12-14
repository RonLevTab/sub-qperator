"""The streamed client: content, reasoning and usage joined from chunks; blank space running on is cut off."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from _support import raw_answer

from sub_qperator.engine import worth_asking_again
from sub_qperator.engine.changes import _unreadable
from sub_qperator.engine.client import RUNAWAY, RUNAWAY_CHARS, RawAnswer, SubQClient


def chunk(content: str | None = None, reasoning: str | None = None, finish: str | None = None) -> SimpleNamespace:
    delta = SimpleNamespace(content=content, model_extra={"reasoning": reasoning} if reasoning else {})
    return SimpleNamespace(model="subq-savant-1.4", usage=None,
                           choices=[SimpleNamespace(delta=delta, finish_reason=finish)])


def usage_chunk() -> SimpleNamespace:
    usage = SimpleNamespace(prompt_tokens=1000, completion_tokens=40,
                            prompt_tokens_details=SimpleNamespace(cached_tokens=900),
                            completion_tokens_details=SimpleNamespace(reasoning_tokens=25))
    return SimpleNamespace(model="subq-savant-1.4", usage=usage, choices=[])


class FakeStream:
    def __init__(self, chunks: list[SimpleNamespace]) -> None:
        self.chunks, self.closed, self.read = chunks, False, 0

    def __iter__(self):
        for c in self.chunks:
            self.read += 1
            yield c

    def close(self) -> None:
        self.closed = True


def client(monkeypatch, response: Any, **kw: Any) -> tuple[SubQClient, list[dict[str, Any]]]:
    calls: list[dict[str, Any]] = []
    c = SubQClient(api_key="test-key", base_url="http://subq.test/v1", **kw)
    monkeypatch.setattr(c._client.chat.completions, "create", lambda **k: calls.append(k) or response)
    return c, calls


def call(c: SubQClient) -> RawAnswer:
    return c.complete([{"role": "user", "content": "hi"}], response_format=None, effort="low", max_tokens=100)


@pytest.fixture(autouse=True)
def no_stream_env(monkeypatch) -> None:
    monkeypatch.delenv("SUBQ_STREAM", raising=False)


def test_content_and_reasoning_are_joined(monkeypatch):
    stream = FakeStream([chunk(reasoning="think "), chunk(reasoning="more"), chunk('{"a"'), chunk(": 1}", finish="stop"),
                         usage_chunk()])
    c, calls = client(monkeypatch, stream, stream=True)
    answer = call(c)
    assert (answer.content, answer.reasoning) == ('{"a": 1}', "think more")
    assert calls[0]["stream"] is True and calls[0]["stream_options"] == {"include_usage": True}
    assert stream.closed


def test_usage_comes_from_the_final_chunk_and_finish_reason_is_kept(monkeypatch):
    c, _ = client(monkeypatch, FakeStream([chunk("{}", finish="length"), usage_chunk()]), stream=True)
    answer = call(c)
    assert answer.usage == {"prompt_tokens": 1000, "cached_tokens": 900, "completion_tokens": 40, "reasoning_tokens": 25}
    assert answer.finish_reason == "length"
    assert answer.error is None and answer.attempts == 1


def test_blank_space_running_on_is_cut_off_as_a_runaway(monkeypatch):
    blanks = [chunk(" " * 500) for _ in range(RUNAWAY_CHARS // 500 + 2)]
    stream = FakeStream([chunk('{"a": 1}'), *blanks, chunk("never read", finish="stop"), usage_chunk()])
    c, _ = client(monkeypatch, stream, stream=True)
    answer = call(c)
    assert answer.finish_reason == RUNAWAY
    assert stream.closed and stream.read < len(stream.chunks)
    assert "never read" not in (answer.content or "")


def test_blank_space_within_the_limit_is_kept(monkeypatch):
    c, _ = client(monkeypatch, FakeStream([chunk("{" + " " * RUNAWAY_CHARS), chunk("}", finish="stop")]), stream=True)
    answer = call(c)
    assert answer.finish_reason == "stop" and answer.content.endswith("}")


def test_stream_false_keeps_the_plain_call(monkeypatch):
    message = SimpleNamespace(content='{"a": 1}', model_extra={"reasoning": "r"})
    response = SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason="stop")], usage=None, model="m")
    monkeypatch.setenv("SUBQ_STREAM", "1")
    c, calls = client(monkeypatch, response, stream=False)
    answer = call(c)
    assert "stream" not in calls[0]
    assert (answer.content, answer.reasoning, answer.model) == ('{"a": 1}', "r", "m")


@pytest.mark.parametrize(("env", "streams"), [("1", True), ("0", False), (None, False)])
def test_subq_stream_decides_when_stream_is_none(monkeypatch, env, streams):
    if env is not None:
        monkeypatch.setenv("SUBQ_STREAM", env)
    assert SubQClient(api_key="test-key", base_url="http://subq.test/v1").stream is streams


def test_a_runaway_is_asked_again_like_a_cut_off():
    raw = raw_answer('{"orders": [{}], "loads": 1}')
    assert not worth_asking_again(raw)
    raw.finish_reason = RUNAWAY
    assert worth_asking_again(raw)


def test_a_runaway_change_answer_is_unreadable():
    raw = raw_answer('{"summary": "", "changes": []}')
    assert not _unreadable(raw)
    raw.finish_reason = RUNAWAY
    assert _unreadable(raw)
