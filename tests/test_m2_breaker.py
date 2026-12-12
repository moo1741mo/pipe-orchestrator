"""The circuit breaker: three consecutive transient failures, five minutes, one probe.

Two things are planted here, and they are the two ways a breaker goes wrong.

The first is the one it exists for: a circuit that stays closed through three consecutive transient
failures would leave a failing provider being called, and the row is red.

The second is the one that looks like correct behaviour: a circuit that opens on a refusal this
pipeline made on purpose. A quota wall, a data-class refusal or an unmeasured usage is our own gate
working, and a breaker that trips on those hides the provider failures it exists to expose.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from pipe import breaker, db, failures, quota

PROVIDER, MODEL = "local-stub", "stub-author-v1"
NOW = datetime(2026, 12, 12, 9, 0, tzinfo=timezone.utc)


def _window(conn) -> None:
    db.x(conn, """
        INSERT INTO quota_state (provider_id, model_id, window_kind, used, reserved, "limit",
                                 resets_at)
        VALUES (%s, %s, 'day', 0, 0, NULL, %s)
        ON CONFLICT (provider_id, model_id, window_kind) DO NOTHING
        """, (PROVIDER, MODEL, NOW + timedelta(days=1)))


def test_three_consecutive_transient_failures_open_the_circuit(conn) -> None:
    _window(conn)
    for index in range(breaker.THRESHOLD):
        assert breaker.state(conn, PROVIDER, MODEL, at=NOW)["circuit"] != "open"
        breaker.record_transient_failure(conn, PROVIDER, MODEL,
                                         at=NOW + timedelta(seconds=10 * index))
    current = breaker.state(conn, PROVIDER, MODEL, at=NOW + timedelta(seconds=30))
    assert current["circuit"] == "open", current
    assert current["consecutive_failures"] == 3
    assert current["opened_at"] == NOW + timedelta(seconds=20)
    assert current["resets_at"] == NOW + timedelta(seconds=20) + breaker.OPEN_FOR
    with pytest.raises(breaker.CircuitOpen) as refused:
        breaker.refuse_if_open(conn, PROVIDER, MODEL, at=NOW + timedelta(seconds=30))
    assert "3 consecutive transient failures" in str(refused.value)
    assert refused.value.resets_at == NOW + timedelta(seconds=20) + breaker.OPEN_FOR


def test_a_refusal_of_our_own_does_not_open_the_circuit(conn) -> None:
    """The second plant: a circuit that trips on a quota wall hides the failures it exists to show.

    A quota wall is recorded through the quota path, which is not the breaker's counter at all: this
    test drives three real capacity refusals through quota.reserve and asserts the circuit is still
    closed afterwards.
    """
    _window(conn)
    db.x(conn, 'UPDATE quota_state SET "limit" = 2, used = 2 WHERE provider_id = %s '
               "AND model_id = %s AND window_kind = 'day'", (PROVIDER, MODEL))
    for _ in range(3):
        with pytest.raises(quota.QuotaExhausted):
            quota.reserve(conn, provider_id=PROVIDER, model_id=MODEL, tokens_in=1, tokens_out=1,
                          at=NOW)
    assert breaker.state(conn, PROVIDER, MODEL, at=NOW)["circuit"] == "closed", (
        "our own quota wall must not open the provider's circuit")
    breaker.refuse_if_open(conn, PROVIDER, MODEL, at=NOW)


def test_failures_spread_past_the_window_restart_the_count(conn) -> None:
    _window(conn)
    breaker.record_transient_failure(conn, PROVIDER, MODEL, at=NOW)
    breaker.record_transient_failure(conn, PROVIDER, MODEL, at=NOW + timedelta(minutes=1))
    # The last failure was at +1 minute, so +7 is more than the five-minute window away.
    current = breaker.record_transient_failure(
        conn, PROVIDER, MODEL, at=NOW + timedelta(minutes=7))
    assert current["circuit"] == "closed" and current["consecutive_failures"] == 1, current


def test_a_success_closes_the_circuit_and_clears_the_count(conn) -> None:
    _window(conn)
    for index in range(breaker.THRESHOLD):
        breaker.record_transient_failure(conn, PROVIDER, MODEL,
                                         at=NOW + timedelta(seconds=index))
    breaker.record_success(conn, PROVIDER, MODEL)
    current = breaker.state(conn, PROVIDER, MODEL)
    assert current["circuit"] == "closed" and current["consecutive_failures"] == 0
    assert current["opened_at"] is None


def test_an_open_circuit_parks_the_stage_the_way_a_quota_wall_does(conn) -> None:
    """The refusal is a capacity answer with its reset time, so the existing park path resumes it."""
    _window(conn)
    for index in range(breaker.THRESHOLD):
        breaker.record_transient_failure(conn, PROVIDER, MODEL,
                                         at=NOW + timedelta(seconds=index))
    refused = breaker.CircuitOpen(PROVIDER, MODEL, "open", NOW + timedelta(minutes=5))
    answer = failures.classify(refused)
    assert answer.kind == failures.CAPACITY
    assert answer.stage_state == "waiting_capacity" and answer.attempt_status == "parked"
    assert answer.error_class == "circuit_open"
    assert answer.retry_at == NOW + timedelta(minutes=5)
    assert answer.retry_policy == "scheduled"


def test_the_window_reopening_gives_one_probe_and_no_more(conn) -> None:
    """After the open window the circuit is half-open: a call may probe, and the probe decides."""
    _window(conn)
    for index in range(breaker.THRESHOLD):
        breaker.record_transient_failure(conn, PROVIDER, MODEL,
                                         at=NOW + timedelta(seconds=index))
    after = NOW + breaker.OPEN_FOR + timedelta(seconds=5)
    assert breaker.state(conn, PROVIDER, MODEL, at=after)["circuit"] == "half_open"
    breaker.refuse_if_open(conn, PROVIDER, MODEL, at=after)
    breaker.record_success(conn, PROVIDER, MODEL)
    assert breaker.state(conn, PROVIDER, MODEL, at=after)["circuit"] == "closed"
