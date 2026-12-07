"""The routed-call path: authorization first, transport second.

A stage may run without a live provider; a provider may not run without authorization. So the
authorization is settled here, before any transport object exists: the routing decision is written
against the exact attempt, a refusal raises, and only a decision that allows the call reaches the
line that constructs a transport. A check made after construction would be too late, even if
nothing had been sent yet.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import psycopg

from . import activation as activation_mod
from . import db, failures, paths, pins, router
from .adapters.base import MalformedResponse, TransportError
from .adapters.transport import LiveTransport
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
CLASSIFIABLE = (TransportError, MalformedResponse, QuotaExhausted, failures.ContextOverflow)


def call_classified(conn: psycopg.Connection, *, attempt: dict[str, Any], stage: dict[str, Any],
                    call: Callable[[], Any], rng: Callable[[], float] | None = None) -> Any:
    """Run one call, and turn a known failure into a written answer before it leaves this module.

    The answer is applied here and exactly once: a caller that catches ``CallFailed`` reports it and
    must not apply it again. Nothing in this function decides whether the call may happen; it runs
    after authorization, decision and refusal, so classification can never become a route around
    them.
    """
    try:
        return call()
    except CLASSIFIABLE as error:
        answer = failures.classify(
            error,
            resets_at=getattr(error, "resets_at", None),
            repairs_used=int(stage.get("inner_repairs_used") or 0),
            retries_used=int(attempt.get("retry_count") or 0),
            rng=rng,
        )
        outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, rng=rng)
        raise CallFailed(outcome) from error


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


def _stage(conn: psycopg.Connection, attempt: dict[str, Any]) -> dict[str, Any]:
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


def execute(conn: psycopg.Connection, *, attempt: dict[str, Any], stage_key: str, role: str,
            project: dict[str, Any], request: Any = None,
            transport_factory: Callable[[Any], Any] | None = None,
            adapter_build: Callable[..., Any] | None = None) -> dict[str, Any]:
    """Route one call for one attempt, or refuse before anything exists to dial with.

    The order is the guarantee: authorization, decision, refusal, transport, adapter, call. There is
    no parameter that carries an authorization, in this function or any other in this module.
    """
    pin_row = pins.pin(conn, stage_key, role)
    authorization = authorization_for(pin_row["provider_id"])
    # One decision per attempt: a retry of the same attempt re-reads the decision it already has
    # rather than writing a second one, so the decision still precedes the transport exactly once.
    decision = db.q1(conn, "SELECT * FROM routing_decision WHERE attempt_id = %s", (attempt["id"],))
    if decision is None:
        decision = pins.record_decision(conn, attempt_id=attempt["id"], stage_key=stage_key,
                                        role=role, activation=authorization, project=project)
    if decision["decision"] != "allowed":
        raise CallRefused(
            f"refused before any transport was constructed: {decision['reason']}")
    model_row = db.q1(conn, "SELECT * FROM model_registry WHERE id = %s",
                      (pin_row["primary_model_id"],))
    if model_row is None:
        raise CallRefused(f"the pinned model {pin_row['primary_model_id']!r} has no registry row")
    factory = transport_factory or (lambda auth: LiveTransport(activation=auth))
    transport = factory(authorization)
    adapter = router.adapter_for(model_row, authorization, build=adapter_build, transport=transport)
    response = (call_classified(conn, attempt=attempt, stage=_stage(conn, attempt), call=lambda: adapter.call(request))
                if request is not None else None)
    return {"decision": decision, "adapter": adapter, "transport": transport,
            "response": response, "called": request is not None}
