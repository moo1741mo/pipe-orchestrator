"""M2 step 6: the client-failure classes proved on the bytes the provider actually sends.

The first version of these classes was blocked because its fixtures were bodies the provider does
not send: the 1010 block was built as Cloudflare API JSON, and the 413 ceiling was supplied as a
JSON key. The captures in ``fixtures/adapters/groq-live-captures.json`` are what arrived at the
socket on 2026-12-09, triggered deliberately and recorded, not reconstructed.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from pipe import adapters, budget, failures
from pipe.adapters.base import (
    Request,
    TransportError,
    WireAnswer,
    http_error,
    minute_request_limit,
    provider_error_code,
    request_ceiling,
)
from pipe.adapters.transport import FixtureTransport

ROOT = Path(__file__).resolve().parents[1]
MOMENT = datetime(2026, 12, 9, 10, 34, tzinfo=timezone.utc)

CAPTURES = json.loads(
    (ROOT / "fixtures" / "adapters" / "groq-live-captures.json").read_text(encoding="utf-8"))

REQUEST = Request(
    model_id="openai/gpt-oss-120b",
    system_prompt="You are a stage author. Answer only in the given schema.",
    context='{"prd": "a synthetic requirements document"}',
    response_schema={"type": "object", "properties": {"summary": {"type": "string"}},
                     "required": ["summary"], "additionalProperties": False},
    max_output_tokens=1024,
)


def _capture(case: str) -> WireAnswer:
    held = CAPTURES["captures"][case]
    return WireAnswer(held["status"], held["body"], dict(held["headers"]))


def _through_the_adapter(case: str) -> TransportError:
    """The capture replayed through the real adapter, so the code under test is the shipped one."""
    adapter = adapters.build("groq")
    url = adapter.prepare(REQUEST).url
    held = CAPTURES["captures"][case]
    adapter.transport = FixtureTransport({url: (held["status"], held["body"])},
                                         headers={url: dict(held["headers"])})
    with pytest.raises(TransportError) as raised:
        adapter.call(REQUEST)
    return raised.value


# --- the 1010 block: seventeen bytes of text/plain, not JSON ------------------------------------


def test_the_banned_browser_signature_fixture_is_the_seventeen_bytes_that_arrived() -> None:
    held = _capture("banned_browser_signature")
    assert held.status == 403
    assert held.raw == "error code: 1010\n", "the bytes that arrived, not a description of them"
    assert len(held.raw.encode("utf-8")) == 17
    assert held.header("content-type") == "text/plain; charset=UTF-8"


def test_the_1010_block_classifies_as_client_identity_through_the_real_adapter() -> None:
    error = _through_the_adapter("banned_browser_signature")
    assert error.status == 403
    assert str(error.provider_code) == "1010", "the code is read from the body that arrived"
    answer = failures.classify(error, now=MOMENT)
    assert answer.kind == failures.CLIENT_IDENTITY
    assert answer.error_class == "client_identity_cloudflare_1010"
    assert "User-Agent" in answer.reason
    assert answer.retry_at is None


def test_the_text_plain_form_is_only_read_under_text_plain() -> None:
    assert provider_error_code("error code: 1010\n", "text/plain; charset=UTF-8") == 1010
    assert provider_error_code("error code: 1010\n", None) is None, (
        "without the content type the body is not claimed to be the text/plain form")
    assert provider_error_code("error code: 1010\n", "text/html") is None
    assert provider_error_code("<html><body>error code: 1010</body></html>", "text/html") is None
    assert provider_error_code("blocked: error code: 1010\n", "text/plain") is None, (
        "the whole body has to be the code; a sentence scrape would swallow the principle")
    assert provider_error_code('{"error": {"code": 1010}}', "application/json") == 1010


# --- the 413: the ceiling is the number after Limit, not the number after Requested --------------


def test_the_413_ceiling_is_the_number_after_limit_in_both_captured_sentences() -> None:
    first = _capture("request_too_large")
    second = _capture("request_too_large_second")
    assert "Requested 10888" in first.raw, "each capture carries its own requested number"
    assert "Requested 12103" in second.raw
    assert request_ceiling(first.raw) == 8000
    assert request_ceiling(second.raw) == 8000, (
        "the requested number differs between requests and the ceiling does not")
    assert request_ceiling(first.raw) != 10888, "the number after Requested is never the ceiling"
    assert request_ceiling(second.raw) != 12103


def test_the_real_413_shrinks_to_the_ceiling_and_waits_for_the_providers_own_retry_after() -> None:
    error = _through_the_adapter("request_too_large")
    assert error.ceiling == 8000
    assert error.retry_after == 22.0, "the 413 names when the window reopens"
    answer = failures.classify(error, now=MOMENT)
    assert answer.kind == failures.REQUEST_TOO_LARGE
    assert answer.shrink_to == 8000
    assert answer.retry_at == MOMENT + timedelta(seconds=22), (
        "the retry waits for the provider's window, not for now: a retry inside the same minute "
        "would come back as a 429 the taxonomy then parks")
    assert answer.retry_counted is True


def test_the_shrink_arithmetic_leaves_the_prompt_what_the_ceiling_does_not_give_the_answer() -> None:
    # the ceiling covers prompt plus completion, and the completion is the answer plus headroom
    assert budget.prompt_allowance(8000, 1024, budget.REASONING_HEADROOM_TOKENS) == 3976
    assert budget.prompt_allowance(8000, 1024, 0) == 6976
    assert budget.prompt_allowance(8000, 9000, 0) == 0, "a request that cannot fit gets no prompt"


# --- the 429: the wait is Retry-After, the per-minute ceiling is the body's ---------------------


def test_the_429_wait_comes_from_retry_after_and_never_from_a_made_up_number() -> None:
    error = _through_the_adapter("rate_limited_per_minute")
    assert error.retry_after == 2.0
    answer = failures.classify(error, now=MOMENT)
    assert answer.kind == failures.CAPACITY
    assert answer.retry_at == MOMENT + timedelta(seconds=2)


def test_the_429_names_both_ceilings_and_they_are_read_from_where_each_one_lives() -> None:
    error = _through_the_adapter("rate_limited_per_minute")
    assert error.minute_limit == 30, "the body's own sentence names the per-minute ceiling"
    assert error.day_limit == 1000, "the header names the day's budget"
    assert error.minute_limit != error.day_limit, "two windows, two numbers, neither standing in for the other"


def test_the_per_minute_ceiling_comes_from_the_body_not_from_the_daily_header() -> None:
    held = _capture("rate_limited_per_minute")
    assert held.header("x-ratelimit-limit-requests") == "1000", "the header is the per-day budget"
    assert minute_request_limit(held.raw) == 30, "the body names the per-minute ceiling"
    answer = failures.classify(http_error("groq", held), now=MOMENT)
    # the number's one consumer is the request window the refusal teaches (routed_call does that
    # from the error, before classification); the answer records it in the reason it leaves behind
    assert "per-minute ceiling is 30" in answer.reason
    assert "1000" not in answer.reason, "a per-minute policy must not read the per-day header"
