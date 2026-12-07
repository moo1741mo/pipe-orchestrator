"""M2 step 6: five kinds of failure, five different answers, each asserted on its own row."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from pipe import db, failures, projects
from pipe.adapters.base import MalformedResponse, TransportError
from pipe.quota import QuotaExhausted

MOMENT = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)


def _stage_and_attempt(conn, project) -> tuple[dict, dict]:
    stage = projects.stage_row(conn, project["id"], "requirements")
    db.x(conn, "UPDATE stage SET state = 'authoring' WHERE id = %s", (stage["id"],))
    stage = projects.stage_row(conn, project["id"], "requirements")
    attempt_id = "00000000-0000-0000-0000-00000000a001"
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES (%s, %s, 1, 0, 'author', 'T1', 'local-stub', 'stub-author-v1', 'p', 'i', %s, 'parked')
        """, (attempt_id, stage["id"], attempt_id))
    return stage, db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))


def test_a_capacity_failure_with_a_known_reset_parks_until_the_reset(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    reset = MOMENT + timedelta(hours=3)
    error = QuotaExhausted("no room", window_kind="day", resets_at=reset)
    answer = failures.classify(error, now=MOMENT)
    assert answer.kind == failures.CAPACITY
    assert answer.retry_at == reset
    outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, now=MOMENT)
    assert outcome["stage"]["state"] == "waiting_capacity"
    assert outcome["stage"]["next_attempt_at"] == reset
    assert outcome["attempt"]["status"] == "parked"
    assert "no capacity until" in outcome["stage"]["waiting_reason"]


def test_a_transport_error_with_no_status_is_ambiguous_not_capacity(conn) -> None:
    answer = failures.classify(TransportError("connection reset"), now=MOMENT)
    assert answer.kind != failures.CAPACITY, "with nothing to wait for it is not a capacity park"
    assert answer.kind == failures.AMBIGUOUS


def test_a_five_hundred_burst_is_a_bounded_retry_then_waiting_provider(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    answer = failures.classify(TransportError("upstream 503", status=503), now=MOMENT)
    assert answer.kind == failures.TRANSIENT
    assert answer.retry_counted is True
    outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, now=MOMENT)
    assert outcome["attempt"]["retry_count"] == 1
    assert outcome["stage"]["next_attempt_at"] is not None

    for expected in range(2, failures.RETRY_BOUND + 2):
        outcome = failures.apply(conn, stage=outcome["stage"], attempt=outcome["attempt"],
                                 answer=failures.classify(TransportError("upstream 503", status=503),
                                                          now=MOMENT), now=MOMENT)
        assert outcome["attempt"]["retry_count"] == min(expected, failures.RETRY_BOUND)
    assert outcome["stage"]["state"] == "waiting_provider"
    assert "retry bound" in outcome["stage"]["waiting_reason"]


def test_a_timeout_is_ambiguous_and_is_never_retried_blind(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    answer = failures.classify(TransportError("timed out"), now=MOMENT)
    assert answer.kind == failures.AMBIGUOUS
    assert answer.retry_at is None
    outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, now=MOMENT)
    assert outcome["attempt"]["status"] == "ambiguous"
    assert outcome["stage"]["state"] == "waiting_reconciliation"
    assert outcome["stage"]["next_attempt_at"] is None, "nothing is scheduled: a person reconciles"


def test_malformed_output_repairs_twice_and_then_fails_the_stage(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    first = failures.classify(MalformedResponse("not json"), repairs_used=0)
    assert first.kind == failures.INVALID_OUTPUT and first.repair is True
    assert first.stage_state == "repairing"
    second = failures.classify(MalformedResponse("not json"), repairs_used=1)
    assert second.stage_state == "repairing"
    third = failures.classify(MalformedResponse("not json"), repairs_used=2)
    assert third.repair is False
    assert third.stage_state == "failed", "the repair budget is bounded at two"


def test_context_overflow_never_looks_like_a_success(conn) -> None:
    answer = failures.classify(failures.ContextOverflow("protected content did not fit", reduced=False))
    assert answer.kind == failures.CONTEXT_OVERFLOW
    assert answer.stage_state == "failed"
    assert answer.error_class == "context_overflow"
    reduced = failures.classify(failures.ContextOverflow("reduced", reduced=True))
    assert reduced.reduced is True


def test_the_five_kinds_are_five_different_answers() -> None:
    answers = {
        failures.CAPACITY: failures.classify(QuotaExhausted("x", window_kind="day", resets_at=MOMENT)),
        failures.TRANSIENT: failures.classify(TransportError("x", status=500)),
        failures.AMBIGUOUS: failures.classify(TransportError("x")),
        failures.INVALID_OUTPUT: failures.classify(MalformedResponse("x")),
        failures.CONTEXT_OVERFLOW: failures.classify(failures.ContextOverflow("x")),
    }
    assert set(answers) == set(failures.KINDS)
    pairs = {(a.stage_state, a.attempt_status) for a in answers.values()}
    assert len(pairs) == 5, "no two kinds share an answer"


def test_an_error_outside_the_taxonomy_is_refused_rather_than_guessed(conn) -> None:
    with pytest.raises(failures.FailureRefused, match="no place in the five answers"):
        failures.classify(ValueError("something else"))
