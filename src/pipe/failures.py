"""Five kinds of failure, five different answers.

The seven chaos faults are not one thing wearing seven hats, so nothing here collapses them into
a single "it failed". Each fault is classified into exactly one kind, and each kind has one answer:
where the stage ends up, what the attempt becomes, and whether anything may be retried, repaired or
reduced. The classification is a pure function of the error and what the provider told us; applying
it is one place, so a caller cannot invent a sixth answer.
"""
from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import psycopg

from . import attempts, db, state
from .adapters.base import MalformedResponse, TransportError
from .quota import QuotaExhausted

CAPACITY = "capacity"
CAPACITY_UNKNOWN = "capacity_unknown"
TRANSIENT = "transient"
AMBIGUOUS = "ambiguous"
INVALID_OUTPUT = "invalid_output"
CONTEXT_OVERFLOW = "context_overflow"
CLIENT_ERROR = "client_error"
KINDS = (CAPACITY, CAPACITY_UNKNOWN, TRANSIENT, AMBIGUOUS, INVALID_OUTPUT, CONTEXT_OVERFLOW,
         CLIENT_ERROR)

# three retries after the initial call, not three calls in total
RETRY_BOUND = 3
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
        if "no automatic retry" in reason:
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
    if isinstance(error, QuotaExhausted):
        reset = resets_at or getattr(error, "resets_at", None)
        if reset is not None:
            return Answer(kind=CAPACITY, stage_state="waiting_capacity", attempt_status="parked",
                          error_class="quota_exhausted", retry_at=reset,
                          reason=f"no capacity until {reset.isoformat()}")
        # no reset to wait for: held, never retried on its own, and never called an ambiguous timeout
        return Answer(kind=CAPACITY_UNKNOWN, stage_state="waiting_capacity", attempt_status="parked",
                      error_class="capacity_unknown", retry_at=None,
                      reason="capacity refused with no known reset: held with no automatic retry")
    if isinstance(error, TransportError):
        status = getattr(error, "status", None)
        if status == 429:
            return Answer(kind=CAPACITY, stage_state="waiting_capacity", attempt_status="parked",
                          error_class="rate_limited", retry_at=resets_at,
                          reason="the provider asked us to wait")
        if status is None:
            return Answer(kind=AMBIGUOUS, stage_state="waiting_reconciliation",
                          attempt_status="ambiguous", error_class="ambiguous_timeout",
                          reason="the call may have run, so it is reconciled, never retried blind")
        if 400 <= int(status) < 500:
            # R9-1: a client error the taxonomy does not name is recorded and parked, not fatal.
            # The request itself was refused, so the call certainly did not run: it is not
            # ambiguous, and waiting will not fix a request the provider will not accept, so
            # nothing is scheduled. The stage parks in waiting_provider with the status on the
            # attempt, which is a disposition a person can read and act on.
            return Answer(kind=CLIENT_ERROR, stage_state="waiting_provider",
                          attempt_status="provider_error",
                          error_class=f"client_error_{int(status)}", retry_at=None,
                          reason=f"the provider refused the request with {int(status)}; recorded and "
                                 "parked with no automatic retry")
        if 500 <= int(status) < 600:
            # a retry is still available, so the stage is not sent to a waiting state yet
            return Answer(kind=TRANSIENT, stage_state="",
                          attempt_status="provider_error", error_class="provider_unavailable",
                          retry_at=moment + timedelta(seconds=backoff(retries_used + 1, rng)),
                          retry_counted=True, retry_number=retries_used + 1,
                          reason=f"the provider answered {status}; a bounded retry, then waiting_provider")
    if isinstance(error, MalformedResponse):
        if repairs_used < REPAIRS_ALLOWED:
            return Answer(kind=INVALID_OUTPUT, stage_state="repairing", attempt_status="invalid_output",
                          error_class="output_invalid", repair=True,
                          reason=f"repair {repairs_used + 1} of {REPAIRS_ALLOWED}")
        return Answer(kind=INVALID_OUTPUT, stage_state="repairing", attempt_status="invalid_output",
                      error_class="output_invalid",
                      reason="the inner repair budget is spent, so the stage repairs")
    if isinstance(error, ContextOverflow):
        # the attempt fails; the stage is not moved, because no legal edge leads out of the state
        # a context failure is detected in (authoring or gating) and the plan does not name one
        return Answer(kind=CONTEXT_OVERFLOW, stage_state="", attempt_status="context_overflow",
                      error_class="context_overflow", reduced=error.reduced,
                      reason=error.reason)
    raise FailureRefused(f"{type(error).__name__} has no place in the five answers: {error}")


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


def apply(conn: psycopg.Connection, *, stage: dict[str, Any], attempt: dict[str, Any],
          answer: Answer, now: datetime | None = None,
          rng: Callable[[], float] | None = None) -> dict[str, Any]:
    """Write the answer down: the attempt's status, the stage's state, and what happens next.

    The repair budget is read from the stage row (``inner_repairs_used``), so it survives a
    restart and a transport retry cannot hand the stage a fresh allowance.
    """
    moment = now or datetime.now(timezone.utc)
    if answer.repair:
        used = int(stage.get("inner_repairs_used") or 0)
        if used >= REPAIRS_ALLOWED:
            answer = Answer(kind=INVALID_OUTPUT, stage_state="repairing",
                            attempt_status="invalid_output", error_class="output_invalid",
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
    db.x(conn, "UPDATE attempt SET status = %s, error_class = %s, retry_count = %s, finished_at = now() "
               "WHERE id = %s",
         (answer.attempt_status, answer.error_class, retry_count, attempt["id"]))
    db.x(conn, "UPDATE stage SET waiting_reason = %s, next_attempt_at = %s WHERE id = %s",
         (answer.reason, answer.retry_at, stage["id"]))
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
