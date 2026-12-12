from __future__ import annotations

import json
from dataclasses import replace

from _support import answer_dict, raw_answer, raw_json

from contextdesk.engine import answered, call_answered
from contextdesk.engine.client import RawAnswer
from contextdesk.engine.prompt import Request

REQUEST = Request(messages=[{"role": "user", "content": "mail"}], cache_key="cd-test", prompt_version="2", history_format="csv")


class FakeClient:
    """Hands out the given answers in order and counts the calls."""

    def __init__(self, *answers: RawAnswer) -> None:
        self.answers = list(answers)
        self.calls = 0

    def complete(self, messages, *, response_format, effort, max_tokens, cache_key, metadata=None) -> RawAnswer:
        self.calls += 1
        return self.answers.pop(0)


def _empty(usage: dict[str, int] | None = None) -> RawAnswer:
    return raw_answer(json.dumps({"summary": "nothing", "orders": []}), usage=usage)


def _cut(content: str = '{"summary": "x", "ord') -> RawAnswer:
    return replace(raw_answer(content), finish_reason="length")


def test_answered_reads_the_answer(profile):
    assert answered(raw_json(profile))
    assert answered(raw_answer(None, error="HTTP 500"))
    assert not answered(_empty())
    assert not answered(_cut(json.dumps(answer_dict(profile))))
    assert not answered(raw_answer(None))
    assert not answered(raw_answer("not json"))
    assert not answered(raw_answer("[1, 2]"))


def test_an_answer_with_orders_is_one_call(profile):
    first = raw_json(profile)
    client = FakeClient(first)
    assert call_answered(profile, REQUEST, client) is first
    assert client.calls == 1


def test_an_empty_list_is_asked_again_and_usage_adds_up(profile):
    second = replace(raw_json(profile), usage={"prompt_tokens": 100, "completion_tokens": 5, "reasoning_tokens": 2})
    client = FakeClient(_empty({"prompt_tokens": 90, "completion_tokens": 3, "cached_tokens": 80}), second)
    raw = call_answered(profile, REQUEST, client)
    assert client.calls == 2
    assert json.loads(raw.content)["orders"]
    assert raw.usage == {"prompt_tokens": 190, "completion_tokens": 8, "cached_tokens": 80, "reasoning_tokens": 2}
    assert raw.latency_ms == 24
    assert raw.attempts == 2


def test_a_cut_off_answer_is_asked_again(profile):
    client = FakeClient(_cut(), raw_json(profile))
    raw = call_answered(profile, REQUEST, client)
    assert client.calls == 2
    assert raw.finish_reason == "stop"
    assert answered(raw)


def test_cut_off_twice_returns_the_last_answer(profile):
    last = _cut('{"summary": "second')
    client = FakeClient(_cut(), last, raw_json(profile))
    raw = call_answered(profile, REQUEST, client)
    assert client.calls == 2
    assert raw.content == last.content
    assert raw.finish_reason == "length"


def test_an_error_is_not_asked_again(profile):
    client = FakeClient(raw_answer(None, error="RateLimitError: busy"), raw_json(profile))
    raw = call_answered(profile, REQUEST, client)
    assert client.calls == 1
    assert raw.error == "RateLimitError: busy"
