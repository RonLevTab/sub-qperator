"""One request per mail: build it, call Savant, shape the answer.

``build_messages`` and ``shape`` are pure; only ``LLMClient.complete`` touches the network, so a
stored raw answer can be shaped and scored again for free.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from contextlib import nullcontext
from typing import Any

from sub_qperator.engine.client import RUNAWAY, LLMClient, RawAnswer
from sub_qperator.engine.limits import MAX_OUTPUT_TOKENS, BudgetGuard, TokenGate, worst_case_usd
from sub_qperator.engine.prompt import HistoryFormat, Request, build_messages
from sub_qperator.engine.schema import response_format
from sub_qperator.engine.shape import shape
from sub_qperator.types import Desk, Mail, Profile, Reading

log = logging.getLogger(__name__)
CUT_OFF = frozenset({"length", RUNAWAY})  # an answer the output cap or the runaway guard cut off


def ask(request: Request, client: LLMClient, fmt: dict[str, Any], effort: str) -> RawAnswer:
    """One call to Savant. A failed call is an answer with an error, never a lost reading."""
    try:
        return client.complete(request.messages, response_format=fmt, effort=effort, max_tokens=MAX_OUTPUT_TOKENS,
                               cache_key=request.cache_key)
    except Exception as exc:
        log.exception("model call failed")
        return RawAnswer(model=getattr(client, "model", "unknown"), error=f"{type(exc).__name__}: {exc}")




def worth_asking_again(raw: RawAnswer) -> bool:
    """A cut-off, unreadable or empty answer, or one whose orders disagree with its own count of loads (a count of
    0 too: a mail that reaches Savant asks for at least one order). Not an error: the client already retried it."""
    if raw.error:
        return False
    if raw.finish_reason in CUT_OFF or not raw.content:
        return True
    try:
        answer = json.loads(raw.content)
        orders, loads = answer.get("orders"), answer.get("loads")
    except (ValueError, AttributeError):
        return True
    return not orders or (isinstance(loads, int) and loads != len(orders))


def _added(earlier: RawAnswer, again: RawAnswer) -> RawAnswer:
    """The later answer, carrying the usage, latency and attempts of both."""
    keys = earlier.usage.keys() | again.usage.keys()
    again.usage = {k: (earlier.usage.get(k) or 0) + (again.usage.get(k) or 0) for k in keys}
    again.latency_ms += earlier.latency_ms
    again.attempts += earlier.attempts
    return again


def ask_until(request: Request, client: LLMClient, fmt: dict[str, Any], effort: str,
              again: Callable[[RawAnswer], bool], attempts: int = 2) -> RawAnswer:
    """Ask, and ask once more while ``again`` finds the answer worth it."""
    raw = ask(request, client, fmt, effort)
    for _ in range(attempts - 1):
        if not again(raw):
            break
        raw = _added(raw, ask(request, client, fmt, effort))
    return raw


def call_answered(profile: Profile, request: Request, client: LLMClient, *, effort: str = "low",
                  attempts: int = 2) -> RawAnswer:
    """A mail that reaches Savant asks for at least one order, so an answer worth asking again is asked once more."""
    return ask_until(request, client, response_format(profile, request.codes), effort, worth_asking_again, attempts)


def read(
    profile: Profile,
    desk: Desk,
    mail: Mail,
    client: LLMClient,
    *,
    effort: str,
    blobs: dict[str, bytes] | None = None,
    note: str | None = None,
    previous: list[dict[str, Any]] | None = None,
    history_format: HistoryFormat = "csv",
    stable: str | None = None,
    gate: TokenGate | None = None,
    budget: BudgetGuard | None = None,
) -> tuple[Reading, RawAnswer, Request]:
    """Read one mail: build the request, reserve its worst case in the budget and its tokens at the gate,
    ask Savant, and shape the answer. Raises ``BudgetExceeded`` when the budget refuses the call."""
    request = build_messages(
        profile, desk, mail, history_format=history_format, note=note, previous=previous, blobs=blobs, stable=stable
    )
    tokens = request.est_tokens
    reserved = budget.reserved(worst_case_usd(tokens)) if budget is not None else nullcontext()
    held = gate.held(tokens) if gate is not None else nullcontext()
    with reserved, held:
        raw = call_answered(profile, request, client, effort=effort)
    return shape(profile, desk, mail, raw, request, effort=effort), raw, request


__all__ = ["CUT_OFF", "ask", "ask_until", "build_messages", "call_answered", "read", "shape", "worth_asking_again"]
