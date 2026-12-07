"""Five kinds of failure, five different answers.

The seven chaos faults are not one thing wearing seven hats, so nothing here collapses them into
a single "it failed". Each fault is classified into exactly one kind, and each kind has one answer:
where the stage ends up, what the attempt becomes, and whether anything may be retried, repaired or
reduced. The classification is a pure function of the error and what the provider told us; applying
it is one place, so a caller cannot invent a sixth answer.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import psycopg

from . import attempts, db, state
from .adapters.base import MalformedResponse, TransportError
from .quota import QuotaExhausted

CAPACITY = "capacity"
TRANSIENT = "transient"
AMBIGUOUS = "ambiguous"
INVALID_OUTPUT = "invalid_output"
CONTEXT_OVERFLOW = "context_overflow"
KINDS = (CAPACITY, TRANSIENT, AMBIGUOUS, INVALID_OUTPUT, CONTEXT_OVERFLOW)

RETRY_BOUND = 3
BACKOFF_SECONDS = (2, 8, 30)
REPAIRS_ALLOWED = 2


def _stage_row(conn: psycopg.Connection, stage_id: Any) -> dict[str, Any]:
    row = db.q1(conn, "SELECT * FROM stage WHERE id = %s", (stage_id,))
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
    repair: bool = False
    reduced: bool = False
    reason: str = ""


def classify(error: BaseException, *, resets_at: datetime | None = None,
             now: datetime | None = None, repairs_used: int = 0) -> Answer:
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
        if 500 <= int(status) < 600:
            return Answer(kind=TRANSIENT, stage_state="waiting_provider",
                          attempt_status="provider_error", error_class="provider_unavailable",
                          retry_at=moment + timedelta(seconds=BACKOFF_SECONDS[0]),
                          retry_counted=True,
                          reason=f"the provider answered {status}; a bounded retry, then waiting_provider")
    if isinstance(error, MalformedResponse):
        if repairs_used < REPAIRS_ALLOWED:
            return Answer(kind=INVALID_OUTPUT, stage_state="repairing", attempt_status="invalid_output",
                          error_class="output_invalid", repair=True,
                          reason=f"repair {repairs_used + 1} of {REPAIRS_ALLOWED}")
        return Answer(kind=INVALID_OUTPUT, stage_state="failed", attempt_status="invalid_output",
                      error_class="output_invalid",
                      reason="the repair budget is spent, so the stage fails")
    if isinstance(error, ContextOverflow):
        return Answer(kind=CONTEXT_OVERFLOW, stage_state="failed", attempt_status="context_overflow",
                      error_class="context_overflow", reduced=error.reduced,
                      reason=error.reason)
    raise FailureRefused(f"{type(error).__name__} has no place in the five answers: {error}")


class ContextOverflow(RuntimeError):
    """The context did not fit. ``reduced`` says whether a reduced pack was used."""

    def __init__(self, reason: str, *, reduced: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.reduced = reduced


def apply(conn: psycopg.Connection, *, stage: dict[str, Any], attempt: dict[str, Any],
          answer: Answer, now: datetime | None = None) -> dict[str, Any]:
    """Write the answer down: the attempt's status, the stage's state, and what happens next."""
    moment = now or datetime.now(timezone.utc)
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
    db.x(conn, "UPDATE attempt SET status = %s, error_class = %s, retry_count = %s, finished_at = now() "
               "WHERE id = %s",
         (answer.attempt_status, answer.error_class, retry_count, attempt["id"]))
    db.x(conn, "UPDATE stage SET waiting_reason = %s, next_attempt_at = %s WHERE id = %s",
         (answer.reason, answer.retry_at, stage["id"]))
    current = _stage_row(conn, stage["id"])
    if current["state"] != answer.stage_state:
        current = state.transition(conn, current, answer.stage_state, actor="orchestrator",
                                   reason=answer.reason)
    return {"answer": answer, "attempt": db.q1(conn, "SELECT * FROM attempt WHERE id = %s",
                                               (attempt["id"],)), "stage": current}
