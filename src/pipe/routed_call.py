"""The routed-call path: authorization first, transport second.

A stage may run without a live provider; a provider may not run without authorization. So the
authorization is settled here, before any transport object exists: the routing decision is written
against the exact attempt, a refusal raises, and only a decision that allows the call reaches the
line that constructs a transport. A check made after construction would be too late, even if
nothing had been sent yet.
"""
from __future__ import annotations

from typing import Any, Callable

import psycopg

from . import activation as activation_mod
from . import db, paths, pins, router
from .adapters.transport import LiveTransport


class CallRefused(RuntimeError):
    """The call may not be made. Nothing was constructed and nothing was sent."""


def _activation_for(provider_id: str) -> Any:
    try:
        return activation_mod.require_activated(paths.ROOT, provider_id)
    except activation_mod.ActivationRefused:
        return None


def execute(conn: psycopg.Connection, *, attempt: dict[str, Any], stage_key: str, role: str,
            project: dict[str, Any], request: Any = None, activation: Any = None,
            transport_factory: Callable[[Any], Any] | None = None,
            adapter_build: Callable[..., Any] | None = None) -> dict[str, Any]:
    """Route one call for one attempt, or refuse before anything exists to dial with.

    The order is the guarantee: decision, then refusal, then transport, then adapter, then the
    call. ``transport_factory`` is how a test watches the construction boundary; in production
    it is a live transport, which itself refuses to exist without a proved activation.
    """
    pin_row = pins.pin(conn, stage_key, role)
    provider_id = pin_row["provider_id"]
    act = activation if activation is not None else _activation_for(provider_id)
    decision = pins.record_decision(conn, attempt_id=attempt["id"], stage_key=stage_key,
                                    role=role, activation=act, project=project)
    if decision["decision"] != "allowed":
        raise CallRefused(
            f"refused before any transport was constructed: {decision['reason']}")
    model_row = db.q1(conn, "SELECT * FROM model_registry WHERE id = %s",
                      (pin_row["primary_model_id"],))
    if model_row is None:
        raise CallRefused(f"the pinned model {pin_row['primary_model_id']!r} has no registry row")
    factory = transport_factory or (lambda authorisation: LiveTransport(activation=authorisation))
    transport = factory(act)
    adapter = router.adapter_for(model_row, act, build=adapter_build, transport=transport)
    response = adapter.call(request) if request is not None else None
    return {"decision": decision, "adapter": adapter, "transport": transport,
            "response": response, "called": request is not None}
