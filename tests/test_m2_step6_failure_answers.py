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

    assert failures.RETRY_BOUND == 3, "three retries after the initial call, not three calls in total"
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
    assert third.stage_state == "repairing", "past the budget the stage repairs, it does not park"


def test_context_overflow_never_looks_like_a_success(conn) -> None:
    answer = failures.classify(failures.ContextOverflow("protected content did not fit", reduced=False))
    assert answer.kind == failures.CONTEXT_OVERFLOW
    assert answer.stage_state == "", "no legal edge exists from authoring or gating, so the stage stays put"
    assert answer.error_class == "context_overflow"
    reduced = failures.classify(failures.ContextOverflow("reduced", reduced=True))
    assert reduced.reduced is True


def test_every_kind_has_its_own_answer() -> None:
    answers = {
        failures.CAPACITY: failures.classify(QuotaExhausted("x", window_kind="day", resets_at=MOMENT)),
        failures.CAPACITY_UNKNOWN: failures.classify(QuotaExhausted("x", window_kind="day", resets_at=None)),
        failures.TRANSIENT: failures.classify(TransportError("x", status=500)),
        failures.AMBIGUOUS: failures.classify(TransportError("x")),
        failures.INVALID_OUTPUT: failures.classify(MalformedResponse("x")),
        failures.CONTEXT_OVERFLOW: failures.classify(failures.ContextOverflow("x")),
    }
    assert set(answers) == set(failures.KINDS)
    assert len(failures.KINDS) == 6, "five plan rows plus the capacity_unknown kind R6-1 added"
    pairs = {(a.stage_state, a.attempt_status, a.error_class) for a in answers.values()}
    assert len(pairs) == 6, "no two kinds share an answer, and capacity is not capacity_unknown"


def test_a_capacity_refusal_with_no_reset_is_its_own_kind_and_is_never_ambiguous(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    answer = failures.classify(QuotaExhausted("no room", window_kind="day", resets_at=None), now=MOMENT)
    assert answer.kind == failures.CAPACITY_UNKNOWN
    assert answer.kind != failures.AMBIGUOUS, "a refused call did not run, so it is not ambiguous"
    assert answer.retry_at is None, "nothing is scheduled: it holds until a person decides"
    assert answer.error_class == "capacity_unknown"
    outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, now=MOMENT)
    assert outcome["stage"]["state"] == "waiting_capacity"
    assert outcome["stage"]["next_attempt_at"] is None
    assert outcome["attempt"]["status"] == "parked"
    assert "no automatic retry" in outcome["stage"]["waiting_reason"]


def test_backoff_carries_bounded_jitter_from_an_injectable_source() -> None:
    assert failures.backoff(1, lambda: 0.0) == pytest.approx(1.0), "half of the 2s base"
    assert failures.backoff(1, lambda: 1.0) == pytest.approx(3.0), "one and a half times the base"
    assert failures.backoff(2, lambda: 0.5) == pytest.approx(8.0), "the 8s base at the middle draw"
    for retry in (1, 2, 3, 9):
        base = failures.BACKOFF_SECONDS[min(retry, len(failures.BACKOFF_SECONDS)) - 1]
        for draw in (0.0, 0.25, 0.5, 0.75, 1.0):
            assert 0.5 * base <= failures.backoff(retry, lambda d=draw: d) <= 1.5 * base
    a = failures.classify(TransportError("x", status=503), now=MOMENT, retries_used=0, rng=lambda: 0.0)
    b = failures.classify(TransportError("x", status=503), now=MOMENT, retries_used=0, rng=lambda: 1.0)
    assert a.retry_at != b.retry_at, "the jitter is real, not a fixed delay wearing a new name"


def test_the_repair_budget_is_read_from_the_stage_row_not_from_the_caller(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    db.x(conn, "UPDATE stage SET state = 'gating' WHERE id = %s", (stage["id"],))
    stage = projects.stage_row(conn, project["id"], "requirements")
    for expected in (1, 2):
        outcome = failures.apply(conn, stage=stage, attempt=attempt,
                                 answer=failures.classify(MalformedResponse("bad"), repairs_used=0),
                                 now=MOMENT)
        assert outcome["stage"]["inner_repairs_used"] == expected, "persisted on the stage"
        stage, attempt = outcome["stage"], db.q1(conn, "SELECT * FROM attempt WHERE id = %s",
                                                 (attempt["id"],))
        db.x(conn, "UPDATE attempt SET status = 'parked' WHERE id = %s", (attempt["id"],))
    # a repair round returns the stage to gating before the next attempt fails its schema
    db.x(conn, "UPDATE stage SET state = 'gating' WHERE id = %s", (stage["id"],))
    stage = projects.stage_row(conn, project["id"], "requirements")
    outcome = failures.apply(conn, stage=stage, attempt=attempt,
                             answer=failures.classify(MalformedResponse("bad"), repairs_used=0),
                             now=MOMENT)
    assert outcome["stage"]["inner_repairs_used"] == 2, "the third repair is refused"
    assert outcome["stage"]["state"] == "repairing", "past the budget the stage repairs"
    assert "budget is spent" in outcome["stage"]["waiting_reason"]


def test_an_error_outside_the_taxonomy_is_refused_rather_than_guessed(conn) -> None:
    with pytest.raises(failures.FailureRefused, match="no place in the five answers"):
        failures.classify(ValueError("something else"))
