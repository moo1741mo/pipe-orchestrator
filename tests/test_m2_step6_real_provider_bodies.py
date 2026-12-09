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
    per_minute_window,
    provider_error_code,
    reasoning_tokens_from,
    request_ceiling,
    service_tier,
    usage_from,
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


# --- the 413: a per-minute window, whose budget is the number after Limit ----------------------
#
# The first version of this class read the window's budget as a per-request ceiling and shrank the
# prompt on it. That is the wrong remedy for the thing that was actually refused: 8000 is how many
# tokens the minute allows, not how large one request may be, and a request that fits the window was
# refused because the window was already spent.


def test_the_captured_413_names_a_window_its_budget_the_request_and_the_tier() -> None:
    first = _capture("request_too_large")
    second = _capture("request_too_large_second")
    assert "Requested 10888" in first.raw, "each capture carries its own requested number"
    assert "Requested 12103" in second.raw
    assert per_minute_window(first.raw) == ("tokens_per_minute", 8000, 10888)
    assert per_minute_window(second.raw) == ("tokens_per_minute", 8000, 12103), (
        "the request differs between the two refusals and the window's budget does not")
    assert service_tier(first.raw) == "on_demand", "the budget belongs to a model on a tier"


def test_the_per_minute_budget_is_never_read_as_a_per_request_ceiling() -> None:
    """The defect this replaces: 8000 was taken as a per-request cap and the prompt was shrunk."""
    assert request_ceiling(_capture("request_too_large").raw) is None, (
        "a window budget is a rate, and a rate is not a size a request has to fit")
    assert request_ceiling(_capture("request_too_large_second").raw) is None
    payload = json.dumps({"error": {"message": "too large", "limit": 4096}})
    assert request_ceiling(payload) == 4096, "a per-request number is still read as one"


def test_the_real_413_is_capacity_in_a_window_and_waits_for_the_providers_own_retry_after() -> None:
    error = _through_the_adapter("request_too_large")
    assert error.retry_after == 22.0, "the 413 names when the window reopens"
    assert error.window_kind == "tokens_per_minute"
    assert error.window_limit == 8000
    assert error.window_requested == 10888
    assert error.service_tier == "on_demand"
    answer = failures.classify(error, now=MOMENT)
    assert answer.kind == failures.CAPACITY, "a full window is capacity, not a size"
    assert answer.error_class == "token_window_exhausted"
    assert answer.retry_at == MOMENT + timedelta(seconds=22), (
        "the retry waits for the provider's window, not for now")
    assert answer.shrink_to == 8000, (
        "this request is larger than the whole window, so the ask has to come down as well")
    assert "no wait can make it fit" in answer.reason
    assert "10888" in answer.reason and "8000" in answer.reason and "on_demand" in answer.reason


def test_a_request_that_fits_the_window_is_retried_unchanged_after_the_wait() -> None:
    """The same captured body with a request the window could hold: nothing is shrunk.

    The bytes are the provider's, with the one number the provider varies between calls changed, so
    the sentence under test is still the sentence that arrived.
    """
    held = _capture("request_too_large")
    raw = held.raw.replace("Requested 10888", "Requested 6000")
    assert "Requested 6000" in raw
    answer = failures.classify(http_error("groq", WireAnswer(413, raw, dict(held.headers))),
                               now=MOMENT)
    assert answer.kind == failures.CAPACITY
    assert answer.shrink_to is None, (
        "a request under the window's budget was refused for the minute, not for its size: "
        "shrinking it would answer a problem it does not have")
    assert answer.retry_at == MOMENT + timedelta(seconds=22)
    assert "sent again unchanged" in answer.reason


def test_a_second_refusal_by_the_same_window_holds_with_the_measurement() -> None:
    error = _through_the_adapter("request_too_large")
    answer = failures.classify(error, now=MOMENT, retries_used=1)
    assert answer.kind == failures.CAPACITY
    assert answer.retry_policy == "held"
    assert answer.retry_at is None, "the wait already ran and did not clear the window"
    assert "the wait did not clear it" in answer.reason


def test_a_window_refusal_that_names_no_wait_does_not_retry_on_a_guess() -> None:
    held = _capture("request_too_large")
    headers = {k: v for k, v in held.headers.items() if k.lower() != "retry-after"}
    answer = failures.classify(http_error("groq", WireAnswer(413, held.raw, headers)), now=MOMENT)
    assert answer.kind == failures.CAPACITY
    assert answer.retry_at is None
    assert answer.retry_policy == "held"
    assert "no time" in answer.reason
    assert answer.shrink_to == 8000, "the window's budget is still recorded for the next attempt"


def test_the_shrink_arithmetic_leaves_the_prompt_what_the_ceiling_does_not_give_the_answer() -> None:
    # the ceiling covers prompt plus completion, and the completion is the answer plus headroom
    assert budget.prompt_allowance(
        8000, budget.output_budget("openai/gpt-oss-120b", 1024)) == 6500, (
        "the completion ask is floored at 1500 for a model that reasons")
    assert budget.prompt_allowance(8000, budget.output_budget("stub-author-v1", 1024)) == 6976
    assert budget.prompt_allowance(8000, 9000) == 0, "a request that cannot fit gets no prompt"


# --- the two 200s that decided the floor and the zero-reasoning branch ---------------------------


def test_the_floor_capture_completed_with_two_thirds_of_its_budget_unspent() -> None:
    """1500 is measured, not only documented: this call finished on its own well inside the ask."""
    held = _capture("completion_at_the_floor")
    body = json.loads(held.raw)
    assert body["choices"][0]["finish_reason"] == "stop", (
        "the model stopped because it was done, not because the budget ran out")
    assert len(body["choices"][0]["message"]["content"]) == 974, "it wrote an answer"
    assert body["usage"]["completion_tokens"] == 359, "of the 1500 it was allowed"
    assert body["usage"]["completion_tokens_details"]["reasoning_tokens"] == 155
    assert body["usage"]["completion_tokens"] < 1500, (
        "reasoning fills the budget only when the budget is too small to finish thinking")


def test_a_non_reasoning_response_parses_with_no_reasoning_count_and_does_not_crash() -> None:
    """The qwen body: usage present, completion_tokens_details ABSENT, and no message.reasoning key.

    A parser that read message.reasoning unconditionally would raise here, and a parser that read a
    missing details block as missing usage would never reach the capability branch.
    """
    held = _capture("non_reasoning_stop")
    body = json.loads(held.raw)
    assert "completion_tokens_details" not in body["usage"], "absent, not null and not zero"
    assert "reasoning" not in body["choices"][0]["message"], (
        "the message is role and content only: reading a reasoning key here is a KeyError")
    usage = usage_from(body["usage"], input_key="prompt_tokens", output_key="completion_tokens",
                       total_key="total_tokens")
    thinking = reasoning_tokens_from(body["usage"], details_key="completion_tokens_details",
                                     reasoning_key="reasoning_tokens")
    assert thinking is None, "the absent details block reads as no count, not as an error"
    assert usage.status == usage.VALID, "the usage block is present and usable"
    assert usage.output_tokens == 2 and usage.input_tokens == 19
    # the content here is not a stage-shaped JSON answer, so this capture proves the usage path and
    # the absent reasoning key, not the adapter's JSON-answer parse.
    assert body["choices"][0]["message"]["content"] == "ok"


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


# --- json_validate_failed: a 400 whose body is a refusal, not a completion ----------------------


def test_the_json_validation_capture_is_the_body_that_arrived_not_a_completion() -> None:
    held = _capture("json_validate_failed")
    assert held.status == 400
    body = json.loads(held.raw)
    assert set(body) == {"error"}, "no usage, no choices, no id: this is not a completion"
    assert body["error"]["code"] == "json_validate_failed"
    assert body["error"]["type"] == "invalid_request_error"
    assert "usage" not in body and "choices" not in body
    assert len(body["error"]["failed_generation"]) == 118, (
        "the model's own text, which is the only record of what it emitted")
    assert len(held.raw.encode("utf-8")) == int(held.header("content-length")), (
        "the body is kept byte for byte: its length is the length the provider declared")


def test_the_json_validation_refusal_is_a_held_refusal_naming_the_providers_own_code() -> None:
    error = _through_the_adapter("json_validate_failed")
    assert error.status == 400
    assert str(error.provider_code) == "json_validate_failed"
    answer = failures.classify(error, now=MOMENT)
    assert answer.kind == failures.CLIENT_ERROR
    assert answer.error_class == "provider_json_validation_failed"
    assert answer.stage_state == "waiting_provider"
    assert answer.retry_at is None, "not a retry path: the same call would fail validation again"
    assert answer.retry_policy == "held"
    assert "json_validate_failed" in answer.reason
    assert "failed_generation" in answer.reason
    assert answer.usage is None, "a body with no usage block is not priced, not priced at zero"
