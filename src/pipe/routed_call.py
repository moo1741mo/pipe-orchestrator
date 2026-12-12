"""Classification of a routed call, and the authorization it is resolved from.

This module holds the two pieces the execution path uses and nothing that dials: the resolver that
reads the committed allowlist (``authorization_for``), and ``call_classified``, which turns a known
transport or response failure into a written answer exactly once. It no longer executes anything.
The order it used to describe, authorization then transport, is now the whole of
``pipe.execution.run``, which is the single place a call is routed, reserved and made.

``call_classified`` is a helper that runs after authorization, decision and reservation. It holds
no transport, constructs none, and cannot become an alternative execution route: it calls whatever
callable it is given and knows nothing about providers.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import psycopg

from . import activation as activation_mod
from . import breaker, db, egress, events, failures, paths, quota
from .adapters.base import MalformedResponse, TransportError
from .quota import QuotaExhausted


class CallRefused(RuntimeError):
    """The call may not be made. Nothing was constructed and nothing was sent."""


class CallFailed(RuntimeError):
    """A known transport or response failure was classified and applied, once, here.

    It carries the outcome that was written so a caller can report it without applying the same
    failure a second time. The original exception is chained, so the HTTP status and the message are
    not lost on the way.
    """

    def __init__(self, outcome: dict[str, Any]) -> None:
        self.outcome = outcome
        answer = outcome["answer"]
        super().__init__(answer.reason or answer.error_class)


# Only failures the taxonomy knows. An unexpected programming error is not in this tuple, so it
# propagates untouched instead of becoming a retryable provider failure (R8-2, constraint A).
CLASSIFIABLE = (TransportError, MalformedResponse, QuotaExhausted, failures.ContextOverflow,
                failures.ReconciliationUnmeasured, egress.EgressRefused)


def call_classified(conn: psycopg.Connection, *, attempt: dict[str, Any], stage: dict[str, Any],
                    call: Callable[[], Any], rng: Callable[[], float] | None = None) -> Any:
    """Run one call, and turn a known failure into a written answer before it leaves this module.

    The answer is applied here and exactly once: a caller that catches ``CallFailed`` reports it and
    must not apply it again. Nothing in this function decides whether the call may happen; it runs
    after authorization, decision and refusal, so classification can never become a route around
    them.
    """
    try:
        result = call()
    except CLASSIFIABLE as error:
        # a refusal that names the provider's own ceilings teaches the reservation, so the next
        # attempt is refused locally instead of spending a call to be told the same thing
        if (getattr(error, "minute_limit", None) is not None
                or getattr(error, "window_limit", None) is not None
                or getattr(error, "day_limit", None) is not None):
            # The window the refusal named, not a guess: a tokens-per-minute refusal teaches the
            # token window, a requests-per-minute refusal teaches the request window.
            quota.learn_refusal(conn, provider_id=str(attempt["provider_id"]),
                                model_id=str(attempt["model_id"]), error=error)
        answer = failures.classify(
            error,
            resets_at=getattr(error, "resets_at", None),
            repairs_used=int(stage.get("inner_repairs_used") or 0),
            retries_used=int(attempt.get("retry_count") or 0),
            rng=rng,
        )
        outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, rng=rng)
        # The classified answer carries an error class, not what the provider actually said, and a
        # class alone leaves the next reader with nothing to look at. The message travels with it:
        # for a page that answered something other than the requested JSON, this is the only place
        # the page text survives the classification.
        events.log_event(conn, "orchestrator", "call.failed_detail",
                         {"error_class": answer.error_class, "detail": str(error)[:4000]},
                         project_id=stage.get("project_id"), stage_id=stage["id"])
        # Only a transient provider failure counts toward the circuit. A quota wall, a data-class
        # refusal, an unmeasured usage and a malformed response are this pipeline's own gates, and a
        # breaker that tripped on them would hide the provider failures it exists to expose.
        if answer.kind == failures.TRANSIENT:
            breaker.record_transient_failure(conn, str(attempt["provider_id"]),
                                             str(attempt["model_id"]))
        raise CallFailed(outcome) from error
    breaker.record_success(conn, str(attempt["provider_id"]), str(attempt["model_id"]))
    return result


def authorization_for(provider_id: str) -> Any:
    """The only way a routed call learns whether it may dial.

    It reads the committed allowlist and the owner's record through ``pipe.activation``. Nothing in
    this module accepts an authorization from a caller, so there is no path by which a caller can
    supply one; tests substitute this resolver instead, which leaves the production functions
    untouched.
    """
    try:
        return activation_mod.require_activated(paths.ROOT, provider_id)
    except activation_mod.ActivationRefused:
        return None


def stage_row(conn: psycopg.Connection, attempt: dict[str, Any]) -> dict[str, Any]:
    row = db.q1(
        conn,
        """
        SELECT s.*, d.ord, d.tier, d.gate_set, d.needs_approval, d.approval_role,
               d.max_inner_repairs, d.max_outer_rounds, d.title
          FROM stage s JOIN stage_def d ON d.key = s.stage_key
         WHERE s.id = %s
        """,
        (attempt["stage_id"],),
    )
    if row is None:
        raise CallRefused(f"attempt {attempt['id']} has no stage to classify against")
    return row
