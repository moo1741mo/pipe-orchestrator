"""The circuit breaker: three consecutive transient provider failures open it for five minutes.

The state lives on the provider-and-model row it belongs to, in ``quota_state.circuit`` and
``quota_state.circuit_opened_at`` with the count and the last failure beside them, because a breaker
is a fact about one provider and one model and not about the process that happened to notice.

Only a transient provider failure counts. A quota wall, a data-class refusal, an unmeasured usage
and a malformed response are refusals this pipeline made on purpose, and a circuit that trips on our
own gates would hide the thing it exists to expose: a provider that is failing. That distinction is
the whole of the design, and it is the one the tests plant against.

A refusal while the circuit is open is raised before any transport is constructed, so an open
circuit costs nothing and cannot send anything. It is raised as a capacity answer with the reset
time, which is the same answer a quota wall gives: the stage parks in ``waiting_capacity`` with a
retry time and resumes through the path that already exists, rather than through a second parking
mechanism built for this one.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import psycopg

from . import db

THRESHOLD = 3
FAILURE_WINDOW = timedelta(minutes=5)
OPEN_FOR = timedelta(minutes=5)


class CircuitOpen(RuntimeError):
    """A call refused because the provider's circuit is open. Carries the time it reopens."""

    def __init__(self, provider_id: str, model_id: str, reason: str,
                 resets_at: datetime) -> None:
        super().__init__(reason)
        self.provider_id = provider_id
        self.model_id = model_id
        self.reason = reason
        self.resets_at = resets_at


def _row(conn: psycopg.Connection, provider_id: str, model_id: str) -> dict[str, Any] | None:
    return db.q1(
        conn,
        """
        SELECT * FROM quota_state WHERE provider_id = %s AND model_id = %s
         ORDER BY window_kind LIMIT 1
        """,
        (provider_id, model_id),
    )


def state(conn: psycopg.Connection, provider_id: str, model_id: str, *,
          at: datetime | None = None) -> dict[str, Any]:
    """The breaker's state for one provider and model, as it stands now.

    A circuit that has been open past its window is reported as half-open: one probe is allowed, and
    what it does decides whether the circuit closes or opens again for another window.
    """
    row = _row(conn, provider_id, model_id)
    if row is None:
        return {"circuit": "closed", "consecutive_failures": 0, "last_failure_at": None,
                "opened_at": None, "resets_at": None}
    moment = at or datetime.now(timezone.utc)
    opened_at = row.get("circuit_opened_at")
    circuit = str(row.get("circuit") or "closed")
    resets_at = opened_at + OPEN_FOR if opened_at is not None else None
    if circuit == "open" and resets_at is not None and resets_at <= moment:
        circuit = "half_open"
    return {"circuit": circuit, "consecutive_failures": int(row.get("consecutive_failures") or 0),
            "last_failure_at": row.get("last_failure_at"), "opened_at": opened_at,
            "resets_at": resets_at}


def record_transient_failure(conn: psycopg.Connection, provider_id: str, model_id: str, *,
                             at: datetime | None = None) -> dict[str, Any]:
    """Count one transient provider failure, and open the circuit on the third inside the window.

    The count is consecutive and it is timed: a failure older than the window restarts the count at
    one, because three failures spread over an hour are not a provider that is down.
    """
    moment = at or datetime.now(timezone.utc)
    current = state(conn, provider_id, model_id, at=moment)
    previous = current["last_failure_at"]
    count = current["consecutive_failures"] + 1
    if previous is not None and moment - previous > FAILURE_WINDOW:
        count = 1
    opened_at = moment if count >= THRESHOLD else current["opened_at"]
    circuit = "open" if count >= THRESHOLD else current["circuit"]
    if circuit == "half_open":
        circuit = "open"
    db.x(
        conn,
        """
        UPDATE quota_state
           SET consecutive_failures = %s, last_failure_at = %s, circuit = %s,
               circuit_opened_at = %s
         WHERE provider_id = %s AND model_id = %s
        """,
        (count, moment, circuit, opened_at, provider_id, model_id),
    )
    return {"circuit": circuit, "consecutive_failures": count, "opened_at": opened_at,
            "resets_at": opened_at + OPEN_FOR if opened_at is not None else None}


def record_success(conn: psycopg.Connection, provider_id: str, model_id: str) -> None:
    """A call that answered closes the circuit and clears the count: the probe that worked."""
    db.x(
        conn,
        """
        UPDATE quota_state
           SET circuit = 'closed', circuit_opened_at = NULL, consecutive_failures = 0,
               last_failure_at = NULL
         WHERE provider_id = %s AND model_id = %s
        """,
        (provider_id, model_id),
    )


def refuse_if_open(conn: psycopg.Connection, provider_id: str, model_id: str, *,
                   at: datetime | None = None) -> None:
    """Raise when the circuit is open, before any adapter or transport is built."""
    moment = at or datetime.now(timezone.utc)
    current = state(conn, provider_id, model_id, at=moment)
    if current["circuit"] != "open":
        return
    resets_at = current["resets_at"] or (moment + OPEN_FOR)
    raise CircuitOpen(
        provider_id, model_id,
        (f"the circuit for {provider_id}/{model_id} is open after "
         f"{current['consecutive_failures']} consecutive transient failures; it reopens at "
         f"{resets_at.isoformat()} and one probe decides whether it closes"),
        resets_at)
