from __future__ import annotations

import json
from dataclasses import replace
from decimal import Decimal

import pytest
from _support import answer_dict, order_dict, raw_answer, raw_json, raw_orders

from sub_qperator.engine import ask_until, call_answered, read, worth_asking_again
from sub_qperator.engine.client import RawAnswer
from sub_qperator.engine.limits import MAX_OUTPUT_TOKENS, BudgetExceeded, BudgetGuard, TokenGate, worst_case_usd
from sub_qperator.engine.prompt import Request

REQUEST = Request(messages=[{"role": "user", "content": "mail"}], cache_key="cd-test", prompt_version="2", history_format="csv")


class FakeClient:
    """Hands out the given answers in order and counts the calls."""

    def __init__(self, *answers: RawAnswer) -> None:
        self.answers = list(answers)
        self.calls = 0

    def complete(self, messages, *, response_format, effort, max_tokens, cache_key) -> RawAnswer:
        self.calls += 1
        return self.answers.pop(0)


def _empty(usage: dict[str, int] | None = None) -> RawAnswer:
    return raw_answer(json.dumps({"summary": "nothing", "orders": []}), usage=usage)


def _cut(content: str = '{"summary": "x", "ord') -> RawAnswer:
    return replace(raw_answer(content), finish_reason="length")


def test_worth_asking_again_reads_the_answer(profile):
    assert not worth_asking_again(raw_json(profile))
    assert not worth_asking_again(raw_answer(None, error="HTTP 500"))
    assert worth_asking_again(_empty())
    assert worth_asking_again(_cut(json.dumps(answer_dict(profile))))
    assert worth_asking_again(raw_answer(None))
    assert worth_asking_again(raw_answer("not json"))
    assert worth_asking_again(raw_answer("[1, 2]"))


def _loads(profile, loads: int | None, orders: int = 1, usage: dict[str, int] | None = None) -> RawAnswer:
    answer = answer_dict(profile, *[order_dict(profile, f"Load {i}") for i in range(1, orders + 1)])
    if loads is None:
        del answer["loads"]
    else:
        answer["loads"] = loads
    return raw_answer(json.dumps(answer), usage=usage)


def test_worth_asking_again_when_the_orders_disagree_with_the_loads(profile):
    assert worth_asking_again(_loads(profile, 6))
    assert worth_asking_again(_loads(profile, 1, orders=2))
    assert not worth_asking_again(_loads(profile, 1))
    assert not worth_asking_again(raw_orders(profile, order_dict(profile, "A"), order_dict(profile, "B")))
    assert not worth_asking_again(_loads(profile, None))
    assert not worth_asking_again(_loads(profile, 3, orders=3))


def test_a_count_of_zero_loads_is_asked_again(profile):
    # a mail that reaches Savant asks for at least one order, so 0 against one order disagrees
    assert worth_asking_again(_loads(profile, 0))
    assert worth_asking_again(_loads(profile, 0, orders=2))
    assert not worth_asking_again(_loads(profile, None, orders=2))


def test_zero_loads_leads_to_one_more_call_and_adds_its_usage(profile):
    second = _loads(profile, 1, usage={"prompt_tokens": 100, "completion_tokens": 7})
    client = FakeClient(_loads(profile, 0, usage={"prompt_tokens": 90, "completion_tokens": 3}), second,
                        raw_json(profile))
    raw = call_answered(profile, REQUEST, client)
    assert client.calls == 2
    assert raw.content == second.content and raw.attempts == 2
    assert raw.usage == {"prompt_tokens": 190, "completion_tokens": 10}


def test_zero_loads_twice_is_kept_with_no_third_call(profile):
    second = _loads(profile, 0)
    client = FakeClient(_loads(profile, 0), second, raw_json(profile))
    raw = ask_until(REQUEST, client, {}, "low", worth_asking_again)
    assert client.calls == 2 and raw.content == second.content


def test_a_load_count_mismatch_is_asked_once_and_the_later_answer_kept(profile):
    second = _loads(profile, 2, orders=2, usage={"prompt_tokens": 100, "completion_tokens": 7})
    client = FakeClient(_loads(profile, 2, usage={"prompt_tokens": 90, "completion_tokens": 3}), second)
    raw = call_answered(profile, REQUEST, client)
    assert client.calls == 2
    assert raw.content == second.content and len(json.loads(raw.content)["orders"]) == 2
    assert raw.usage == {"prompt_tokens": 190, "completion_tokens": 10}
    assert raw.latency_ms == 24 and raw.attempts == 2


def test_a_matching_load_count_is_not_asked_again(profile):
    first = _loads(profile, 2, orders=2)
    client = FakeClient(first, raw_json(profile))
    assert call_answered(profile, REQUEST, client) is first
    assert client.calls == 1


def test_a_second_mismatch_is_kept_with_no_third_call(profile):
    second = _loads(profile, 6, orders=3)
    client = FakeClient(_loads(profile, 6), second, raw_json(profile))
    raw = call_answered(profile, REQUEST, client)
    assert client.calls == 2
    assert raw.content == second.content and raw.attempts == 2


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
    assert not worth_asking_again(raw)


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


def test_read_asks_again_and_shapes_the_second_answer(profile, desk, mail):
    client = FakeClient(_cut(), raw_json(profile))
    reading, raw, request = read(profile, desk, mail, client, effort="low")
    assert client.calls == 2 and raw.attempts == 2
    assert reading.error is None and len(reading.orders) == 1
    assert reading.request.cache_key == request.cache_key and request.est_tokens > 0


class Watching:
    """A client that sees what the gate and the budget hold while it is called."""

    def __init__(self, answer: RawAnswer, gate: TokenGate, budget: BudgetGuard) -> None:
        self.answer, self.gate, self.budget, self.seen = answer, gate, budget, []

    def complete(self, messages, *, response_format, effort, max_tokens, cache_key) -> RawAnswer:
        self.seen.append((self.gate.in_flight, self.budget._reserved, max_tokens))
        return self.answer


def test_read_holds_the_gate_and_the_worst_case_only_while_it_calls(profile, desk, mail, tmp_path):
    gate, budget = TokenGate(), BudgetGuard(tmp_path / "ledger.jsonl", cap_usd=Decimal(10))
    client = Watching(raw_json(profile), gate, budget)
    _, _, request = read(profile, desk, mail, client, effort="low", gate=gate, budget=budget)
    assert client.seen == [((1, request.est_tokens), worst_case_usd(request.est_tokens), MAX_OUTPUT_TOKENS)]
    assert gate.in_flight == (0, 0) and budget._reserved == 0


def test_read_refused_by_the_budget_never_calls(profile, desk, mail, tmp_path):
    client = FakeClient(raw_json(profile))
    with pytest.raises(BudgetExceeded):
        read(profile, desk, mail, client, effort="low", budget=BudgetGuard(tmp_path / "l.jsonl", cap_usd=Decimal(0)))
    assert client.calls == 0


class Raising:
    model = "broken"

    def complete(self, messages, **kw) -> RawAnswer:
        raise ConnectionError("no route")


def test_a_client_that_raises_gives_a_reading_with_the_error(profile, desk, mail):
    reading, raw, _ = read(profile, desk, mail, Raising(), effort="low")
    assert raw.error == "ConnectionError: no route" and raw.model == "broken"
    assert reading.error == raw.error and reading.orders == []


def test_the_call_sends_the_request_codes_in_the_schema(profile):
    seen = []

    class Recording(FakeClient):
        def complete(self, messages, *, response_format, **kw) -> RawAnswer:
            seen.append(response_format)
            return super().complete(messages, response_format=response_format, **kw)

    request = replace(REQUEST, codes={"customers": ["ACME01"]})
    call_answered(profile, request, Recording(raw_json(profile)))
    value = seen[0]["json_schema"]["schema"]["properties"]["orders"]["items"]["properties"]["customer_code"]["properties"]["value"]
    assert value["enum"] == ["ACME01", ""]
