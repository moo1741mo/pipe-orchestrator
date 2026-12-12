"""Twelve kinds of failure, twelve different answers.

The chaos faults are not one thing wearing nine hats, so nothing here collapses them into a single
"it failed". Each fault is classified into exactly one kind, and each kind has one answer:
where the stage ends up, what the attempt becomes, and whether anything may be retried, repaired or
reduced. The classification is a pure function of the error and what the provider told us; applying
it is one place, so a caller cannot invent a thirteenth answer.
"""
from __future__ import annotations

import random
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import psycopg

from . import attempts, db, state
from . import headroom as headroom_mod
from .adapters.base import MalformedResponse, RedirectRefused, TransportError, TruncatedCompletion
from .breaker import CircuitOpen
from .budget import COMPLETION_FLOOR_TOKENS, TRUNCATION_MARGIN_TOKENS, is_reasoning_model, output_budget
from .egress import EgressRefused
from .quota import QuotaExhausted, record_usage

CAPACITY = "capacity"
CAPACITY_UNKNOWN = "capacity_unknown"
TRANSIENT = "transient"
AMBIGUOUS = "ambiguous"
INVALID_OUTPUT = "invalid_output"
CONTEXT_OVERFLOW = "context_overflow"
CLIENT_ERROR = "client_error"
REQUEST_TOO_LARGE = "request_too_large"
OUTPUT_TRUNCATED = "output_truncated"
CLIENT_IDENTITY = "client_identity"
# A refusal about the minute's token budget, which is a rate and not a request size. It is capacity,
# not a size the provider measured against the request itself, so it carries its own class inside
# the capacity kind: the remedy is the wait the provider named, and only a request larger than the
# whole window also has to come down.
TOKEN_WINDOW_EXHAUSTED = "token_window_exhausted"
# A call that answered but reported no usage at all. The recorded decision is a hard failure, not a
# note: an unmeasured call cannot be reconciled, and carrying it as "unavailable" is how a stage gets
# signed with tokens nobody counted.
RECONCILIATION_UNMEASURED = "reconciliation_unmeasured"
# A destination the confidential worker is not allowed to reach. Nothing left the process, so
# it is a refusal rather than a failure of the call, and it is held rather than retried: the
# same request would name the same host.
EGRESS_REFUSED = "egress_refused"
KINDS = (CAPACITY, CAPACITY_UNKNOWN, TRANSIENT, AMBIGUOUS, INVALID_OUTPUT, CONTEXT_OVERFLOW,
         CLIENT_ERROR, REQUEST_TOO_LARGE, CLIENT_IDENTITY, OUTPUT_TRUNCATED,
         RECONCILIATION_UNMEASURED, EGRESS_REFUSED)

# The provider's own code for a constrained decode that failed validation. It arrives as a 400 whose
# body is not a completion at all: no usage, no choices, no id, and the model's raw text in
# failed_generation. It is a refusal with a reason, not a transport failure and not a malformed
# completion, so it is held rather than retried or repaired.
PROVIDER_JSON_VALIDATION_FAILED = "json_validate_failed"

# Cloudflare's code for a refused browser signature. It arrives as a 403, which is why a taxonomy
# that maps every 403 to "auth" sends the next engineer to the vault for a credential that is fine.
CLOUDFLARE_BROWSER_SIGNATURE = 1010

# three retries after the initial call, not three calls in total
RETRY_BOUND = 3

# How old a measured minute window may be and still decide a wait. The number is a bound on how long
# a provider's stated limit is trusted, not a measurement: limits change when a plan changes, and a
# months-old row describes a budget that may no longer exist. A window older than this is not used to
# admit or hold a correction, and the reason says so rather than waiting for a limit nobody checked.
WINDOW_MEASURED_MAX_AGE_DAYS = 30
BACKOFF_SECONDS = (2, 8, 30)
REPAIRS_ALLOWED = 2


def backoff(retry_number: int, rng: Callable[[], float] | None = None) -> float:
    """The delay before retry ``retry_number`` (1 for the first retry), with bounded jitter.

    Fixed delays make every project that failed in the same outage come back at the same instant,
    so the base is multiplied by a random factor between a half and one and a half. The source is
    injectable so a test can pin it.
    """
    base = BACKOFF_SECONDS[min(max(retry_number, 1), len(BACKOFF_SECONDS)) - 1]
    draw = (rng or random.random)()
    return base * (0.5 + draw)


def exhaustion_disposition(stage: dict[str, Any]) -> dict[str, Any]:
    """Where a stage goes when a budget is spent, without inventing a state.

    The state machine reaches failed only from in_review, and R7-1 says a failed execution is
    evidence about an attempt, not a terminal decision about the stage. So exhaustion hands the
    decision to the policy that already exists: a spent inner budget means a stage repair, and a
    spent outer budget means the next review escalates, where a round-four failure ends in
    human_takeover rather than a fifth round.
    """
    outer = int(stage.get("outer_round") or 1)
    limit = int(stage.get("max_outer_rounds") or 1)
    if outer > limit:
        return {"next_legal": "escalated",
                "reason": f"the outer budget is spent at round {outer} of {limit}: the next review "
                          "escalates, and a round-four failure ends in human_takeover"}
    return {"next_legal": "repairing",
            "reason": f"a stage repair is still allowed at round {outer} of {limit}"}


class RetryNotDue(RuntimeError):
    """A stage whose retry was scheduled for later cannot be retried now."""


def require_retry_ready(stage: dict[str, Any], now: datetime | None = None) -> None:
    """The gate every retry passes through: not before the recorded time, never for a hold.

    A capacity park names the reset it waits for, and a capacity_unknown hold names nothing at all,
    so neither can be retried by a caller that decides to try again. Only a stage with no scheduled
    time, or one whose time has come, may be retried.
    """
    moment = now or datetime.now(timezone.utc)
    reason = (stage.get("waiting_reason") or "")
    scheduled = stage.get("next_attempt_at")
    if scheduled is None:
        # the policy is a recorded decision, not a phrase in the reason: a 401, a 403 with 1010, a
        # 413 with no ceiling and an unknown 4xx all say "held" without sharing any wording
        if (stage.get("retry_policy") or "") == "held":
            raise RetryNotDue(f"{stage['stage_key']}: held with no automatic retry: {reason}")
        return
    if moment < scheduled:
        raise RetryNotDue(
            f"{stage['stage_key']}: the retry is scheduled for {scheduled.isoformat()}, not before")


def _stage_row(conn: psycopg.Connection, stage_id: Any) -> dict[str, Any]:
    row = db.q1(
        conn,
        """
        SELECT s.*, d.ord, d.tier, d.gate_set, d.needs_approval, d.approval_role,
               d.max_inner_repairs, d.max_outer_rounds, d.title
          FROM stage s JOIN stage_def d ON d.key = s.stage_key
         WHERE s.id = %s
        """,
        (stage_id,),
    )
    if row is None:
        raise FailureRefused(f"no stage {stage_id}")
    return row


class FailureRefused(RuntimeError):
    """An error that cannot be classified, or an answer that cannot be applied."""


@dataclass(frozen=True)
class Answer:
    """What one kind of failure gets, in the terms the rest of the system uses."""

    kind: str
    stage_state: str
    attempt_status: str
    error_class: str
    retry_at: datetime | None = None
    retry_counted: bool = False
    retry_number: int = 0
    repair: bool = False
    reduced: bool = False
    shrink_to: int | None = None
    # what a cut completion reported, so the attempt keeps the measurement instead of dropping it
    usage: Any = None
    # the completion budget a truncation correction earned, when one fits under the ceiling
    corrected_completion: int | None = None
    # which retry of the cut attempt this is, stored on the cut row when the retry is scheduled so
    # the retry's identity is read rather than counted
    retry_index: int | None = None
    # the per-minute window a refusal named, and what the wait it earned is: these travel with the
    # answer so applying it records the window against its model and service tier, and the attempt
    # keeps the wait and what came of it
    service_tier: str | None = None
    window_kind: str | None = None
    window_limit: int | None = None
    window_requested: int | None = None
    waited_seconds: float | None = None
    wait_outcome: str | None = None
    # "scheduled" means a retry is due at retry_at; "held" means nothing retries this stage on its
    # own. It is a field rather than a phrase in the reason, because the gate that decides whether a
    # retry may run reads it, and that gate must not be reading English.
    retry_policy: str = ""
    reason: str = ""


def classify(error: BaseException, *, resets_at: datetime | None = None,
             now: datetime | None = None, repairs_used: int = 0,
             retries_used: int = 0, rng: Callable[[], float] | None = None) -> Answer:
    """The one place a failure becomes an answer.

    A capacity failure with a known reset parks until it; with no known reset it is a transient
    outage, because there is nothing to wait for. A timeout is ambiguous even though it looks
    transient: the call may have run, so it is reconciled rather than retried.
    """
    moment = now or datetime.now(timezone.utc)
    if isinstance(error, CircuitOpen):
        # The circuit is a capacity decision, so it parks the stage the way a quota wall does: same
        # state, same retry time, same resume path, rather than a second parking mechanism.
        return Answer(kind=CAPACITY, stage_state="waiting_capacity", attempt_status="parked",
                      error_class="circuit_open", retry_at=error.resets_at,
                      retry_policy="scheduled", reason=error.reason)
    if isinstance(error, QuotaExhausted):
        reset = resets_at or getattr(error, "resets_at", None)
        if reset is not None:
            return Answer(kind=CAPACITY, stage_state="waiting_capacity", attempt_status="parked",
                          error_class="quota_exhausted", retry_at=reset,
                          retry_policy="scheduled",
                          reason=f"no capacity until {reset.isoformat()}")
        # no reset to wait for: held, never retried on its own, and never called an ambiguous timeout
        return Answer(kind=CAPACITY_UNKNOWN, stage_state="waiting_capacity", attempt_status="parked",
                      error_class="capacity_unknown", retry_at=None,
                      retry_policy="held",
                      reason="capacity refused with no known reset: held with no automatic retry")
    if isinstance(error, RedirectRefused):
        # the provider answered with a redirect and the transport refused to follow it: the call
        # reached the first host and may have been read, so it is held, never retried blind
        return Answer(kind=AMBIGUOUS, stage_state="waiting_reconciliation",
                      attempt_status="ambiguous", error_class="redirect_refused",
                      retry_policy="held",
                      reason="the provider answered with a redirect; this transport is bound to one "
                             "destination, so the call was refused rather than followed, and the "
                             "first host may have read it: held for reconciliation, never retried")
    if isinstance(error, TransportError):
        status = getattr(error, "status", None)
        if status == 429:
            wait = getattr(error, "retry_after", None)
            minute = getattr(error, "minute_limit", None)
            until = resets_at or (moment + timedelta(seconds=wait) if wait is not None else None)
            per_minute = (f" the provider's own per-minute ceiling is {minute}" if minute is not None
                          else "")
            return Answer(kind=CAPACITY, stage_state="waiting_capacity", attempt_status="parked",
                          error_class="rate_limited", retry_at=until,
                          retry_policy="scheduled" if until is not None else "held",
                          reason=(f"the provider asked us to wait {wait:g}s (Retry-After), and the "
                                  "reservation stays held in both the minute and the day window."
                                  f"{per_minute}"
                                  if wait is not None else
                                  "the provider asked us to wait and named no time; held with no "
                                  f"automatic retry.{per_minute}"))
        if status is None:
            if getattr(error, "phase", None) == "connect":
                # nothing was sent: no connection existed to send it on, so a retry cannot spend twice
                return Answer(kind=TRANSIENT, stage_state="", attempt_status="provider_error",
                              error_class="provider_unreachable", retry_policy="scheduled",
                              retry_at=moment + timedelta(seconds=backoff(retries_used + 1, rng)),
                              retry_counted=True, retry_number=retries_used + 1,
                              reason="the call never left the process; a bounded retry with jitter")
            return Answer(kind=AMBIGUOUS, stage_state="waiting_reconciliation",
                          attempt_status="ambiguous", error_class="ambiguous_timeout",
                          retry_policy="held",
                          reason="the call was sent and the answer did not arrive, so it may have "
                                 "run: reconciled, never retried blind")
        if 400 <= int(status) < 500:
            return _client_refusal(error, int(status), moment=moment, retries_used=retries_used)
        if 500 <= int(status) < 600:
            # a retry is still available, so the stage is not sent to a waiting state yet
            return Answer(kind=TRANSIENT, stage_state="",
                          attempt_status="provider_error", error_class="provider_unavailable",
                          retry_policy="scheduled",
                          retry_at=moment + timedelta(seconds=backoff(retries_used + 1, rng)),
                          retry_counted=True, retry_number=retries_used + 1,
                          reason=f"the provider answered {status}; a bounded retry, then waiting_provider")
    if isinstance(error, EgressRefused):
        return Answer(kind=EGRESS_REFUSED, stage_state="waiting_provider",
                      attempt_status="provider_error", error_class="egress_refused",
                      retry_policy="held",
                      reason=(f"the destination {error.host!r} is not on the confidential egress "
                              f"allowlist: {error.reason}"))
    if isinstance(error, ReconciliationUnmeasured):
        return Answer(kind=RECONCILIATION_UNMEASURED, stage_state="waiting_reconciliation",
                      attempt_status="ambiguous", error_class="reconciliation_unmeasured",
                      retry_policy="held",
                      reason="the provider reported no usage for this call, so nothing it spent can "
                             "be reconciled: the attempt fails rather than being carried as "
                             "unavailable, and the call is named in the bundle")
    if isinstance(error, TruncatedCompletion):
        # A cut answer is not a format failure. The model was still writing when the budget ran out,
        # so a repair call is cut at the same budget and proves nothing. It is its own class, held:
        # the only thing that would help is a larger ask, and the headroom is the measured p95 (R9-11),
        # assumption R9-2 records, not a measured number to double blindly.
        # The usage on a cut call is parsed before the raise, so the retry's ask is computed rather
        # than guessed. apply() turns this into a scheduled retry when the corrected ask fits.
        return Answer(kind=OUTPUT_TRUNCATED, stage_state="waiting_provider",
                      attempt_status="provider_error", error_class="output_truncated",
                      retry_policy="held", retry_at=None, usage=getattr(error, "usage", None),
                      reason=f"{error}; no repair, because a repair call is cut at the same budget")
    if isinstance(error, MalformedResponse):
        if repairs_used < REPAIRS_ALLOWED:
            return Answer(kind=INVALID_OUTPUT, stage_state="repairing", attempt_status="invalid_output",
                          error_class="output_invalid", repair=True, retry_policy="scheduled",
                          reason=f"repair {repairs_used + 1} of {REPAIRS_ALLOWED}")
        return Answer(kind=INVALID_OUTPUT, stage_state="repairing", attempt_status="invalid_output",
                      error_class="output_invalid", retry_policy="scheduled",
                      reason="the inner repair budget is spent, so the stage repairs")
    if isinstance(error, ContextOverflow):
        # the attempt fails; the stage is not moved, because no legal edge leads out of the state
        # a context failure is detected in (authoring or gating) and the plan does not name one
        return Answer(kind=CONTEXT_OVERFLOW, stage_state="", attempt_status="context_overflow",
                      error_class="context_overflow", reduced=error.reduced, retry_policy="scheduled",
                      reason=error.reason)
    raise FailureRefused(f"{type(error).__name__} has no place in the taxonomy: {error}")


def _request_budget(conn: psycopg.Connection,
                    attempt: dict[str, Any]) -> tuple[int | None, str]:
    """The request budget a corrected ask has to fit, and where the number came from.

    The measured minute window comes first, because it is a fact about the provider's model on the
    service tier it is served on, and it applies to the first truncation a stage ever has. A stage
    that has never been refused has no per-request ceiling of its own, and reading only that made
    the admission unreachable in exactly the case the retry exists for; the window is written when a
    refusal measures it, so it is a control and not only a record.

    The per-request ceiling a 413 measured is the fallback, and when neither exists the caller holds:
    the model's context window is not this number, and 131072 tokens of context does not stop a
    provider refusing a 20000-token completion.
    """
    tier = attempt.get("provider_service_tier")
    row = db.q1(
        conn,
        """
        SELECT limit_units, service_tier, measured_at, basis FROM provider_window
         WHERE provider_id = %s AND model_id = %s AND window_kind = 'tokens_per_minute'
           AND (%s::text IS NULL OR service_tier = %s)
           AND measured_at >= now() - make_interval(days => %s)
         ORDER BY measured_at DESC
         LIMIT 1
        """,
        (attempt.get("provider_id"), attempt.get("model_id"), tier, tier,
         WINDOW_MEASURED_MAX_AGE_DAYS),
    )
    if row is not None:
        measured = row["measured_at"]
        when = measured.date().isoformat() if hasattr(measured, "date") else str(measured)
        learned = ("proved by a call that was accepted above the old number" if row["basis"]
                   == "accepted_call" else "measured by a refusal")
        return int(row["limit_units"]), (
            f"the {row['limit_units']}-token minute window {learned}, on {when} at service tier "
            f"{row['service_tier']!r}")
    row = db.q1(
        conn,
        """
        SELECT shrink_to FROM attempt
         WHERE stage_id = %s AND error_class IN ('request_too_large', 'token_window_exhausted')
           AND model_id = %s AND shrink_to IS NOT NULL
         ORDER BY finished_at DESC NULLS LAST
         LIMIT 1
        """,
        (attempt.get("stage_id"), attempt.get("model_id")),
    )
    if row is not None and row["shrink_to"] is not None:
        return int(row["shrink_to"]), f"the {row['shrink_to']}-token per-request ceiling a 413 measured"
    return None, ""


def _truncation_correction(conn: psycopg.Connection, stage: dict[str, Any],
                           attempt: dict[str, Any], answer: Answer,
                           moment: datetime) -> Answer:
    """Turn a cut completion into one computed retry, or a hold with the arithmetic in the reason.

    The usage the adapter parsed before raising is recorded on this attempt even though its body
    never parsed: a call that spent 300 tokens thinking before it was cut is the best sample this
    stage will ever give its headroom, and dropping it would leave the sample made only of calls
    that happened to fit. The retry asks for the answer plus the observed reasoning plus a margin,
    and it is admitted only when that ask plus the prompt fits under the ceiling; otherwise the hold
    carries the arithmetic so the decision is visible rather than implied.
    """
    # The numbers this decides on are the ones the request actually sent, so they are read from the
    # row rather than from the dict that was in hand before the call: the estimate and the headroom
    # are written on the attempt when the request is built, which is after that dict was taken.
    fresh = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt["id"],))
    if fresh is not None:
        attempt = fresh
    usage = answer.usage
    model_id = str(attempt.get("model_id") or "")
    usable = usage is not None and getattr(usage, "status", None) == "valid"
    # Whether a missing count is a censored sample or simply not a thing this model does is decided
    # by what the model is declared to be, never by the absence of the number. A model that reasons
    # and reports no count has been cut at the budget with its thinking unmeasured, and there is no
    # number to correct from; a model that does not reason spends nothing of the completion on
    # thinking, so its cut is the answer itself and the count it never reports is not missing.
    reasons = is_reasoning_model(model_id)
    reported = usage.reasoning_tokens if usable else None
    if reported is None and reasons:
        return Answer(**{**answer.__dict__,
                         "reason": f"{answer.reason}; {model_id} is a model that reasons and the "
                                   "provider reported no reasoning count, so the cut is a censored "
                                   "sample with no number in it: the stage holds rather than "
                                   "correcting from a measurement that is not there"})
    if usable:
        record_usage(conn, attempt["id"], tokens_in=usage.input_tokens or 0,
                     tokens_out=usage.output_tokens or 0, usage_available=True,
                     reasoning_tokens=reported or 0)
    asked = int(attempt.get("tokens_estimated_out") or 0)
    headroom = int(attempt.get("reasoning_headroom") or 0)
    wanted = max(asked - headroom, 1)
    # What the cut call spent is a lower bound, not what it needed: on a model that thinks first the
    # budget is spent on thinking and the reasoning count is censored at the ask, so a stage always
    # cut at a small budget would keep correcting to a small number and keep being cut. The stage's
    # own headroom, measured on calls that completed, is the primary number; the cut call sets a
    # floor under it. The retry therefore always carries strictly more room than the call it
    # replaces, whichever number caused the cut.
    retry_index = int(attempt.get("retry_index") or 0) + 1
    # The stage's sample, read now rather than taken from the row that failed: the row carries the
    # headroom the cut call was built with, and the sample can have moved since, because the stage's
    # other calls land in it. A correction built on the stale number repeats the ask that was cut.
    stage_headroom, headroom_basis = headroom_mod.for_stage(
        conn, stage_id=stage["id"], model_id=model_id,
        reasoning_effort=attempt.get("reasoning_effort_applied"),
        exclude_attempt_id=attempt["id"])
    # The ask the retry makes is built the way every other ask is built, so the floor under a
    # reasoning model's completion and the headroom sample both apply, and the margin goes on top of
    # that. A model that does not reason is never floored and never given headroom.
    room = max(stage_headroom, int(reported or 0))
    ask = output_budget(model_id, wanted, headroom=room)
    corrected = ask + TRUNCATION_MARGIN_TOKENS
    prompt = int(attempt.get("tokens_estimated_in") or 0)
    ceiling, ceiling_basis = _request_budget(conn, attempt)
    if reasons:
        basis = (f"answer {wanted} + max(stage headroom {stage_headroom} read fresh ({headroom_basis}), "
                 f"what the cut call spent {reported}, which is a lower bound and not what it "
                 f"needed) under the {COMPLETION_FLOOR_TOKENS}-token floor for a model that reasons "
                 f"+ margin {TRUNCATION_MARGIN_TOKENS}")
    else:
        basis = (f"{model_id} does not reason, so nothing of the completion went to thinking and "
                 f"this is not a sample of zero reasoning: answer {wanted} + margin "
                 f"{TRUNCATION_MARGIN_TOKENS}")
    arithmetic = (f"{basis} = {corrected} completion tokens beside a {prompt}-token prompt, and the "
                  f"call that was cut asked for {asked}")
    if int(attempt.get("retry_count") or 0) >= 1:
        return Answer(**{**answer.__dict__,
                         "reason": f"{answer.reason}; the one truncation retry is already spent, and a "
                                   "second cut at the corrected ask means this stage's headroom sample "
                                   "is missing the shape being run, so the fix is a sample of that "
                                   f"shape and not a larger constant: {arithmetic}"})
    if ceiling is None:
        return Answer(**{**answer.__dict__,
                         "reason": f"{answer.reason}; no minute window and no per-request ceiling "
                                   f"has been measured for {attempt.get('model_id')!r}, and the "
                                   "model's context window is not that number, so the corrected ask "
                                   f"cannot be checked: {arithmetic}"})
    if corrected + prompt > ceiling:
        return Answer(**{**answer.__dict__,
                         "reason": f"{answer.reason}; {arithmetic}, which does not fit "
                                   f"{ceiling_basis}, so the stage holds for a decision"})
    return Answer(**{**answer.__dict__, "retry_policy": "scheduled", "retry_at": moment,
                     "retry_counted": True, "stage_state": "waiting_provider",
                     "corrected_completion": corrected, "retry_index": retry_index,
                     "reason": f"cut at the budget; one retry with {arithmetic}"})


def _token_window_refusal(error: TransportError, *, moment: datetime,
                          retries_used: int) -> Answer:
    """A 413 that is about the minute's token budget: a rate, and the wait is the remedy.

    The provider's sentence names the window ("on tokens per minute"), its budget, the size of the
    request it refused, and the service tier whose budget it is. Those decide the answer. A request
    at or under the budget was refused because the window was already partly spent, so the retry is
    the same request, unchanged, when the window reopens: shrinking it would be an answer to a size
    that was never the problem. A request larger than the whole window can never be made to fit by
    waiting, so the ask comes down to the window's budget as well, and the reason says both numbers.

    Either way the window is recorded against the model and the tier it belongs to, and the attempt
    keeps the wait it honoured and what came of it: a second refusal by the same window after
    waiting is a measurement, not something to wait on again.
    """
    window_kind = str(error.window_kind)
    limit = getattr(error, "window_limit", None)
    requested = getattr(error, "window_requested", None)
    tier = getattr(error, "service_tier", None)
    wait = getattr(error, "retry_after", None)
    window = f"{limit} tokens per minute"
    if tier:
        window = f"{window} at service tier {tier!r}"
    measured = (f"the request was {requested} tokens against a {window} window"
                if requested is not None else f"the window is {window}")
    fits = requested is None or limit is None or int(requested) <= int(limit)
    fields: dict[str, Any] = {"service_tier": tier, "window_kind": window_kind,
                              "window_limit": limit, "window_requested": requested}
    if retries_used >= 1:
        return Answer(kind=CAPACITY, stage_state="waiting_capacity",
                      attempt_status="provider_error", error_class=TOKEN_WINDOW_EXHAUSTED,
                      retry_policy="held", retry_at=None,
                      waited_seconds=None if wait is None else float(wait),
                      wait_outcome="refused_again", **fields,
                      reason=(f"{measured}, and the retry after waiting was refused by the same "
                              "window: the wait did not clear it, so the stage holds with the "
                              "measurement instead of waiting again on a guess"))
    if wait is None:
        return Answer(kind=CAPACITY, stage_state="waiting_capacity",
                      attempt_status="provider_error", error_class=TOKEN_WINDOW_EXHAUSTED,
                      retry_policy="held", retry_at=None,
                      shrink_to=None if fits or limit is None else int(limit), **fields,
                      reason=(f"{measured}, and the provider named no time for the window to "
                              "reopen, so nothing is retried on a guessed wait"))
    until = moment + timedelta(seconds=wait)
    remedy = ("so the same request is sent again unchanged when the window reopens"
              if fits else
              f"and it is larger than the whole window, so no wait can make it fit: the ask comes "
              f"down to the {limit}-token budget as well as waiting for the window")
    return Answer(kind=CAPACITY, stage_state="waiting_capacity", attempt_status="provider_error",
                  error_class=TOKEN_WINDOW_EXHAUSTED, retry_at=until, retry_policy="scheduled",
                  retry_counted=True, retry_number=retries_used + 1,
                  shrink_to=None if fits or limit is None else int(limit),
                  waited_seconds=float(wait), wait_outcome="pending", **fields,
                  reason=(f"{measured}, a window that lasts {wait:g}s more (Retry-After {wait:g}s, "
                          f"it reopens at {until.isoformat()}) {remedy}"))


def _client_refusal(error: TransportError, status: int, *, moment: datetime,
                    retries_used: int) -> Answer:
    """A 4xx: three different things, three different answers.

    413 is a size the provider measured, so the request is shrunk to that number and retried once.
    401, and the 403 Cloudflare reports with code 1010, are client-identity failures: the request
    will be refused exactly as it stands, so nothing is retried and the reason names the header or
    credential at fault. Everything else fails loudly with its status recorded, no retry, and no
    fallback to another model, because the router never falls back.
    """
    code = getattr(error, "provider_code", None)
    if status == 413 and getattr(error, "window_kind", None) == "tokens_per_minute":
        return _token_window_refusal(error, moment=moment, retries_used=retries_used)
    if status == 413:
        ceiling = getattr(error, "ceiling", None)
        if ceiling is not None and retries_used < 1:
            # a 413 says two things: the request is over the ceiling, and the window is in a state.
            # The provider's own retry-after is when that window reopens, so the retry waits for the
            # later of now and that number. It is not jitter: jitter is ours, this is the provider's.
            wait = getattr(error, "retry_after", None)
            due = moment + timedelta(seconds=wait) if wait is not None else moment
            waited = (f", after waiting {wait:g}s as the provider asked (Retry-After)" if wait
                      else "")
            return Answer(kind=REQUEST_TOO_LARGE, stage_state="waiting_provider",
                          attempt_status="provider_error", error_class="request_too_large",
                          retry_at=due, retry_counted=True, retry_number=retries_used + 1,
                          retry_policy="scheduled",
                          shrink_to=int(ceiling),
                          reason=f"the provider measured the request over its ceiling of {ceiling} "
                                 f"tokens: shrunk to that ceiling and retried once{waited}")
        return Answer(kind=CLIENT_ERROR, stage_state="waiting_provider",
                      attempt_status="provider_error", error_class="request_too_large",
                      retry_at=None, retry_policy="held",
                      reason="the provider refused the request as too large and named no ceiling to "
                             "shrink to, so it is not retried blind; no fallback to another model")
    if str(code) == PROVIDER_JSON_VALIDATION_FAILED:
        return Answer(kind=CLIENT_ERROR, stage_state="waiting_provider",
                      attempt_status="provider_error",
                      error_class="provider_json_validation_failed", retry_policy="held",
                      retry_at=None,
                      reason=("the provider refused the call with 400 and its own code "
                              "json_validate_failed: its constrained decode of the model's answer "
                              "failed validation, so the body is a refusal and not a completion, and "
                              "nothing is retried or repaired. The model's raw text is in the body's "
                              "failed_generation, which is the only record of what it emitted"))
    if status == 401:
        return Answer(kind=CLIENT_IDENTITY, stage_state="waiting_provider",
                      attempt_status="provider_error", error_class="client_identity_401",
                      retry_policy="held",
                      retry_at=None,
                      reason="the provider refused the credential (401): the Authorization header "
                             "carries a key it will not accept. No retry, and no fallback to "
                             "another model")
    if status == 403 and str(code) == str(CLOUDFLARE_BROWSER_SIGNATURE):
        return Answer(kind=CLIENT_IDENTITY, stage_state="waiting_provider",
                      attempt_status="provider_error",
                      error_class="client_identity_cloudflare_1010", retry_at=None,
                      retry_policy="held",
                      reason="the provider refused the request's client identity (403 with "
                             "Cloudflare code 1010): the browser signature, the User-Agent header, "
                             "is banned. This is not a credential problem. No retry, and no "
                             "fallback to another model")
    return Answer(kind=CLIENT_ERROR, stage_state="waiting_provider",
                  attempt_status="provider_error", error_class=f"client_error_{status}",
                  retry_policy="held",
                  retry_at=None,
                  reason=f"the provider refused the request with {status} and the taxonomy has no "
                         "policy for it: recorded loudly with its status, no retry, and no fallback "
                         "to another model")


class ReconciliationUnmeasured(RuntimeError):
    """The provider answered but reported no usage, so the call cannot be reconciled.

    Raised from the execution path after the answer arrives, and classified here like every other
    failure: the attempt fails with ``reconciliation_unmeasured``, the stage goes to
    ``waiting_reconciliation``, and nothing retries it on its own. A retry would spend a second call
    blind on a provider that has already shown it will not say what the first one cost.
    """


class ContextOverflow(RuntimeError):
    """The context did not fit. ``reduced`` says whether a reduced pack was used.

    Step 8: a refusal names the protected content that could not fit, and carries the same facts as
    structured fields so a caller or a test does not have to parse the message.
    """

    def __init__(self, reason: str, *, reduced: bool = False,
                 protected_keys: list[str] | None = None,
                 protected_tokens: int | None = None,
                 budget: int | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.reduced = reduced
        self.protected_keys = list(protected_keys or [])
        self.protected_tokens = protected_tokens
        self.budget = budget


def _record_window(conn: psycopg.Connection, attempt: dict[str, Any], answer: Answer,
                   moment: datetime) -> None:
    """Record the window the provider measured, keyed by the model and the service tier.

    A per-minute budget belongs to a model on a tier: on_demand and flex are two numbers for the same
    model, and a refusal on one says nothing about the other. The row is upserted on that key rather
    than appended, so the key holds one current measurement and the attempt that measured it, and the
    wait the refusal named is kept beside it so the window's length is a stored fact.
    """
    db.x(conn, """
        INSERT INTO provider_window (id, provider_id, model_id, service_tier, window_kind,
                                     limit_units, requested_units, retry_after_seconds,
                                     observed_attempt_id, measured_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (provider_id, model_id, service_tier, window_kind) DO UPDATE
           SET limit_units = EXCLUDED.limit_units,
               requested_units = EXCLUDED.requested_units,
               retry_after_seconds = EXCLUDED.retry_after_seconds,
               observed_attempt_id = EXCLUDED.observed_attempt_id,
               measured_at = EXCLUDED.measured_at
        """,
         (str(uuid.uuid4()), attempt["provider_id"], attempt["model_id"],
          answer.service_tier or "unknown", answer.window_kind, answer.window_limit,
          answer.window_requested, answer.waited_seconds, attempt["id"], moment))
    # A refusal for a request at or under the stored budget is the minute being spent by other
    # traffic on the same account, not the budget having moved: the number stays and the contention
    # is counted, so a reader can tell the two apart without reading the reasons.
    if (answer.window_requested is not None and answer.window_limit is not None
            and int(answer.window_requested) <= int(answer.window_limit)):
        db.x(conn, """
            UPDATE provider_window SET contention_count = contention_count + 1
             WHERE provider_id = %s AND model_id = %s AND service_tier = %s AND window_kind = %s
            """, (attempt["provider_id"], attempt["model_id"], answer.service_tier or "unknown",
                  answer.window_kind))


def apply(conn: psycopg.Connection, *, stage: dict[str, Any], attempt: dict[str, Any],
          answer: Answer, now: datetime | None = None,
          rng: Callable[[], float] | None = None) -> dict[str, Any]:
    """Write the answer down: the attempt's status, the stage's state, and what happens next.

    The repair budget is read from the stage row (``inner_repairs_used``), so it survives a
    restart and a transport retry cannot hand the stage a fresh allowance.
    """
    moment = now or datetime.now(timezone.utc)
    if answer.kind == OUTPUT_TRUNCATED:
        answer = _truncation_correction(conn, stage, attempt, answer, moment)
    if answer.repair:
        used = int(stage.get("inner_repairs_used") or 0)
        if used >= REPAIRS_ALLOWED:
            answer = Answer(kind=INVALID_OUTPUT, stage_state="repairing",
                            attempt_status="invalid_output", error_class="output_invalid",
                            retry_policy="scheduled",
                            reason="the inner repair budget is spent, so the stage repairs")
        else:
            db.x(conn, "UPDATE stage SET inner_repairs_used = %s WHERE id = %s",
                 (used + 1, stage["id"]))
            stage = _stage_row(conn, stage["id"])
    if answer.kind == AMBIGUOUS:
        row = attempts.park_ambiguous(conn, attempt["id"], error_class=answer.error_class)
        db.x(conn, "UPDATE stage SET waiting_reason = %s, next_attempt_at = NULL WHERE id = %s",
             (answer.reason, stage["id"]))
        stage = state.transition(conn, _stage_row(conn, stage["id"]), "waiting_reconciliation",
                                 actor="orchestrator", reason=answer.reason)
        return {"answer": answer, "attempt": row, "stage": stage}
    retry_count = int(attempt.get("retry_count") or 0)
    if (answer.kind == CAPACITY and answer.error_class == TOKEN_WINDOW_EXHAUSTED
            and answer.retry_counted):
        # one retry after one named wait; a second refusal by the same window holds with the
        # measurement rather than waiting again
        retry_count += 1
    if answer.kind == REQUEST_TOO_LARGE and answer.retry_counted:
        # the ceiling is a number the provider measured, so the retry is due now rather than after a
        # jittered wait; the count is written so a second 413 cannot shrink a second time
        retry_count += 1
    if answer.kind == OUTPUT_TRUNCATED and answer.retry_counted:
        # one correction retry, counted, so a second truncation at the corrected ask is held
        retry_count += 1
    if answer.kind == TRANSIENT and answer.retry_counted:
        if retry_count + 1 > RETRY_BOUND:
            answer = Answer(kind=TRANSIENT, stage_state="waiting_provider",
                            attempt_status="provider_error",
                            error_class="provider_unavailable", retry_at=answer.retry_at,
                            retry_counted=False,
                            reason=f"the retry bound of {RETRY_BOUND} is spent; waiting for the provider")
        else:
            retry_count += 1
            # the scheduled time is jittered here, where it is written down
            answer = Answer(**{**answer.__dict__,
                               "retry_at": moment + timedelta(seconds=backoff(retry_count, rng))})
    db.x(conn, "UPDATE attempt SET status = %s, error_class = %s, retry_count = %s, "
               "retry_policy = %s, shrink_to = %s, corrected_completion = %s, retry_index = %s, "
               "provider_service_tier = COALESCE(%s, provider_service_tier), "
               "waited_seconds = COALESCE(waited_seconds, 0) + COALESCE(%s, 0), "
               "wait_outcome = COALESCE(%s, wait_outcome), "
               "finished_at = now() WHERE id = %s",
         (answer.attempt_status, answer.error_class, retry_count, answer.retry_policy or None,
          answer.shrink_to, answer.corrected_completion, answer.retry_index, answer.service_tier,
          answer.waited_seconds, answer.wait_outcome, attempt["id"]))
    if answer.window_kind is not None and answer.window_limit is not None:
        _record_window(conn, attempt, answer, moment)
    db.x(conn, "UPDATE stage SET waiting_reason = %s, next_attempt_at = %s, retry_policy = %s "
               "WHERE id = %s",
         (answer.reason, answer.retry_at, answer.retry_policy or None, stage["id"]))
    current = _stage_row(conn, stage["id"])
    if answer.stage_state and current["state"] != answer.stage_state:
        try:
            current = state.transition(conn, current, answer.stage_state, actor="orchestrator",
                                       reason=answer.reason)
        except state.TransitionRefused as refused:
            # no illegal edge is invented and the stage is not left silent: the attempt keeps its
            # classification and the stage records the disposition it will follow
            disposition = exhaustion_disposition(current)
            db.x(conn, "UPDATE stage SET waiting_reason = %s WHERE id = %s",
                 (f"{answer.reason}; {refused}; next legal move: {disposition['next_legal']} "
                  f"({disposition['reason']})", current["id"]))
            current = _stage_row(conn, stage["id"])
    return {"answer": answer, "attempt": db.q1(conn, "SELECT * FROM attempt WHERE id = %s",
                                               (attempt["id"],)), "stage": current}
