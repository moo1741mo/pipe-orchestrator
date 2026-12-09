"""The single execution path: one place that decides, reserves and dials.

Every stage call in this build leaves through ``run``. The order is the guarantee, and it is the
order ck65 asked for rather than a description of one:

    pin -> authorization -> decision -> (stub, no transport) | (reservation -> adapter ->
    transport -> provider call -> accounting)

A pin that names a provider this build has no adapter for is the stub path: it produces recorded
fixture output, and there is no transport anywhere on it, so it cannot reach a provider. A pin that
names an implemented provider is the live path, and it cannot proceed without a decision that
allows the call, a reservation that the quota module minted, and a transport that refuses to exist
without both.

There is no parameter here that carries an authorization, a transport, a factory, an adapter or a
reservation, and no function in this module takes one. A caller hands material: the prompt this
pipeline built, the answer budget, and whether the attempt is a repair. The test suite substitutes
by patching ``LiveTransport`` in this module and ``adapters.build``, from a helper under ``tests/``,
which no module in ``src/`` imports.

Accounting is not optional and not best-effort: the reservation is settled in a ``finally``, so a
call that raises releases its estimate and a call that answers moves the counters by what the
provider reported. A provider that reports no usage settles as unavailable rather than as a zero
that reconciles.
"""
from __future__ import annotations

from typing import Any

import psycopg

from . import adapters, db, events, pins, prompt, quota, routed_call, router
from .adapters.transport import LiveTransport
from .stubs import StubAgents


def _record_headroom(conn: psycopg.Connection, attempt_id: str, applied: int) -> None:
    """Store the headroom added to this call, on a schema that has the column."""
    present = db.q1(
        conn,
        "SELECT 1 AS present FROM information_schema.columns "
        "WHERE table_name = 'attempt' AND column_name = 'reasoning_headroom'",
    )
    if present is not None:
        db.x(conn, "UPDATE attempt SET reasoning_headroom = %s WHERE id = %s", (applied, attempt_id))


def _estimate(request: Any) -> tuple[int, int]:
    """What the call is expected to cost, before it is made. A reservation needs a number."""
    prompt_length = f"{request.system_prompt}\n{request.context}"
    return max(len(prompt_length) // 4, 1), max(int(request.max_output_tokens), 1)


def run(conn: psycopg.Connection, *, attempt: dict[str, Any], stage_key: str, role: str,
        project: dict[str, Any], prompt_text: str | None = None, max_output_tokens: int = 1024,
        stubs: StubAgents | None = None, defects: list[str] | None = None,
        reasoning_effort: str | None = None, headroom: int | None = None) -> dict[str, Any]:
    """Route, reserve and make one call for one attempt. Nothing here takes its own authority.

    A caller hands material, not a mechanism: the prompt this pipeline built, the answer budget,
    and whether the attempt is a repair. How that becomes a request is decided here, once, so the
    shape a provider is asked for and the shape a stub answers in cannot be two different contracts.

    ``defects`` marks a repair: the stub path answers with the repair output, and the live path
    asks the provider to answer in the repair shape.
    """
    pin_row = pins.pin(conn, stage_key, role)
    authorization = routed_call.authorization_for(pin_row["provider_id"])
    # One decision per attempt: a retry re-reads the decision it already has rather than writing a
    # second one, so the decision still precedes the reservation and the transport exactly once.
    decision = db.q1(conn, "SELECT * FROM routing_decision WHERE attempt_id = %s", (attempt["id"],))
    if decision is None:
        decision = pins.record_decision(conn, attempt_id=attempt["id"], stage_key=stage_key,
                                        role=role, activation=authorization, project=project)
    provider_id = str(pin_row["provider_id"])
    if provider_id not in adapters.IMPLEMENTED:
        return _stub(conn, attempt=attempt, stage_key=stage_key, stubs=stubs, defects=defects,
                     decision=decision, provider_id=provider_id)
    if not prompt_text:
        raise routed_call.CallRefused(
            f"the pin names {provider_id!r}, which is a live provider: a call on it must carry the "
            "prompt to send, and this one carried none")
    if decision["decision"] != "allowed":
        raise routed_call.CallRefused(
            f"refused before any transport was constructed: {decision['reason']}")
    model_row = db.q1(conn, "SELECT * FROM model_registry WHERE id = %s",
                      (pin_row["primary_model_id"],))
    if model_row is None:
        raise routed_call.CallRefused(
            f"the pinned model {pin_row['primary_model_id']!r} has no registry row")
    request = prompt.author_request(prompt_text=prompt_text, model_id=str(pin_row["model_id"]),
                                    stage_key=stage_key, max_output_tokens=max_output_tokens,
                                    repair=defects is not None,
                                    reasoning_effort=reasoning_effort, headroom=headroom)
    # R9-11: the headroom this call was actually asked for is written on the attempt, so the
    # assumption and the reasoning the provider reports back sit on the same row and can be compared.
    _record_headroom(conn, attempt["id"],
                     int(request.max_output_tokens) - int(max_output_tokens))
    tokens_in, tokens_out = _estimate(request)
    quota.record_estimate(conn, attempt["id"], tokens_in=tokens_in, tokens_out=tokens_out)
    stage = routed_call.stage_row(conn, attempt)
    held: dict[str, Any] = {}

    def _authorized_call() -> Any:
        # The reservation comes first: a call that cannot reserve never gets an adapter or a
        # transport, so there is nothing to dial with when the window is full.
        held["reservation"] = quota.reserve(
            conn, provider_id=provider_id, model_id=str(model_row["model_id"]),
            tokens_in=tokens_in, tokens_out=tokens_out, tier=pin_row["tier"],
            data_class=project["data_class"])
        adapter = router.adapter_for(model_row, authorization)
        transport = LiveTransport(
            activation=authorization, reservation=held["reservation"],
            endpoint=getattr(adapter, "endpoint", None) or None,
            credential_env=getattr(adapter, "credential_env", None) or None)
        held["transport"] = transport
        held["adapter"] = adapter
        adapter.transport = transport
        return adapter.call(request)

    response = None
    try:
        response = routed_call.call_classified(conn, attempt=attempt, stage=stage,
                                               call=_authorized_call)
    finally:
        _settle(conn, attempt=attempt, held=held, response=response,
                project_id=project["id"], stage_id=stage["id"])
    usage = response.usage
    return {"decision": decision, "output": response.parsed, "response": response,
            "serving_transport": "live",
            "tokens_in": usage.input_tokens if usage.input_tokens is not None else 0,
            "tokens_out": usage.output_tokens if usage.output_tokens is not None else 0,
            "reasoning_tokens": usage.reasoning_tokens,
            # the wire id, because attempt.pinned_model_id is the wire id and the deviation check
            # compares the two: recording the registry handle here made every retry read as a
            # model switch, and renaming ids to hide it would also hide a real fallback
            "serving_model_id": pin_row["model_id"], "serving_provider_id": provider_id,
            "provider_id": provider_id, "adapter": held.get("adapter"), "transport": None,
            "reservation": held.get("reservation"), "called": True}


def _stub(conn: psycopg.Connection, *, attempt: dict[str, Any], stage_key: str,
          stubs: StubAgents | None, defects: list[str] | None, decision: dict[str, Any],
          provider_id: str) -> dict[str, Any]:
    """Recorded fixture output. No adapter, no transport, no provider, so no reservation."""
    source = stubs or StubAgents()
    if defects is None:
        call = lambda: source.author_output(stage_key)  # noqa: E731 - one call, named once
    else:
        wanted = [{"id": defect_id} for defect_id in defects]
        call = lambda: source.repair_output(stage_key, wanted)  # noqa: E731
    output = routed_call.call_classified(conn, attempt=attempt,
                                         stage=routed_call.stage_row(conn, attempt), call=call)
    return {"decision": decision, "output": output, "response": None,
            "serving_transport": "stub", "tokens_in": None, "tokens_out": None,
            "reasoning_tokens": None,
            "serving_model_id": None, "serving_provider_id": None,
            "provider_id": provider_id, "adapter": None, "transport": None,
            "reservation": None, "called": True}


def _settle(conn: psycopg.Connection, *, attempt: dict[str, Any], held: dict[str, Any],
            response: Any, project_id: str, stage_id: str) -> None:
    """Close the transport and settle the reservation, whether the call answered or raised."""
    transport = held.get("transport")
    if transport is not None:
        transport.close()
    reservation = held.get("reservation")
    if reservation is None:
        # nothing was reserved: the refusal happened before the reservation existed
        return
    if response is None:
        quota.release(conn, reservation)
        events.log_event(conn, "orchestrator", "call.released",
                         {"provider": reservation.provider_id, "model": reservation.model_id,
                          "tokens_estimated": reservation.tokens,
                          "reason": "the call did not produce an answer"},
                         project_id=project_id, stage_id=stage_id)
        return
    usage = response.usage
    valid = usage.status == usage.VALID
    tokens_in = usage.input_tokens if usage.input_tokens is not None else 0
    tokens_out = usage.output_tokens if usage.output_tokens is not None else 0
    quota.record_usage(conn, attempt["id"], tokens_in=tokens_in, tokens_out=tokens_out,
                       usage_available=valid, reasoning_tokens=usage.reasoning_tokens)
    quota.settle(conn, reservation, tokens_in=tokens_in, tokens_out=tokens_out,
                 usage_available=valid)
    events.log_event(conn, "orchestrator", "call.settled",
                     {"provider": reservation.provider_id, "model": reservation.model_id,
                      "tokens_estimated": reservation.tokens,
                      "tokens_reported": tokens_in + tokens_out if valid else None,
                      "usage_available": valid,
                      "provider_request_id": response.provider_request_id},
                     project_id=project_id, stage_id=stage_id)
