"""M2 step 6, plan 3.3's seven chaos faults, each asserting its own row of the table.

The plan is explicit that the seven faults are not equivalent and the code must not treat them as
one, so there is no shared "it parked" assertion here: each test names its fault, asserts the
answer that fault gets, and asserts the facts that would be wrong if two faults were confused.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from pipe import db, failures, projects
from pipe.adapters.base import MalformedResponse, TransportError
from pipe.quota import QuotaExhausted

MOMENT = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)


def _stage_and_attempt(conn, project, *, state: str = "authoring") -> tuple[dict, dict]:
    stage = projects.stage_row(conn, project["id"], "requirements")
    db.x(conn, "UPDATE stage SET state = %s WHERE id = %s", (state, stage["id"]))
    stage = projects.stage_row(conn, project["id"], "requirements")
    attempt_id = "00000000-0000-0000-0000-00000000c001"
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES (%s, %s, 1, 0, 'author', 'T1', 'local-stub', 'stub-author-v1', 'p', 'i', %s, 'parked')
        """, (attempt_id, stage["id"], attempt_id))
    return stage, db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))


def test_fault_1_rate_limit_parks_until_the_reset_it_names(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    reset = MOMENT + timedelta(minutes=90)
    answer = failures.classify(TransportError("429 too many requests", status=429),
                               resets_at=reset, now=MOMENT)
    assert answer.kind == failures.CAPACITY
    outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, now=MOMENT)
    assert outcome["stage"]["state"] == "waiting_capacity"
    assert outcome["stage"]["next_attempt_at"] == reset
    assert outcome["attempt"]["error_class"] == "rate_limited"
    assert outcome["attempt"]["status"] == "parked"


def test_fault_2_daily_quota_exhaustion_parks_and_is_not_a_provider_outage(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    reset = MOMENT + timedelta(hours=9)
    answer = failures.classify(QuotaExhausted("daily window empty", window_kind="day", resets_at=reset),
                               now=MOMENT)
    assert answer.kind == failures.CAPACITY
    outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, now=MOMENT)
    assert outcome["stage"]["state"] == "waiting_capacity"
    assert outcome["stage"]["state"] != "waiting_provider", "a quota wall is not an outage"
    assert outcome["stage"]["next_attempt_at"] == reset
    assert outcome["attempt"]["retry_count"] == 0, "parking is not a retry"


def test_fault_3_a_five_hundred_burst_is_retried_with_a_jittered_interval(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    answer = failures.classify(TransportError("503", status=503), now=MOMENT, retries_used=0,
                               rng=lambda: 0.0)
    outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, now=MOMENT,
                             rng=lambda: 0.0)
    assert outcome["attempt"]["retry_count"] == 1
    assert outcome["attempt"]["error_class"] == "provider_unavailable"
    delay = (outcome["stage"]["next_attempt_at"] - MOMENT).total_seconds()
    assert delay == pytest.approx(failures.BACKOFF_SECONDS[0] * 0.5), "the recorded time is the jittered one"
    assert outcome["stage"]["state"] != "waiting_capacity", "a 5xx is never parked as capacity"


def test_fault_4_a_full_outage_ends_in_waiting_provider_and_stops_calling(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    calls = 0
    while True:
        answer = failures.classify(TransportError("503", status=503), now=MOMENT)
        outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, now=MOMENT)
        stage, attempt = outcome["stage"], outcome["attempt"]
        calls += 1
        if stage["state"] == "waiting_provider":
            break
        assert calls < 10, "the retry loop must terminate"
    assert calls == failures.RETRY_BOUND + 1, "the initial call plus three retries, then it stops"
    assert attempt["retry_count"] == failures.RETRY_BOUND
    assert stage["state"] == "waiting_provider"
    assert "retry bound" in stage["waiting_reason"]


def test_fault_5_a_timeout_is_quarantined_not_retried(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    answer = failures.classify(TransportError("read timed out"), now=MOMENT)
    assert answer.kind == failures.AMBIGUOUS
    outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, now=MOMENT)
    assert outcome["attempt"]["status"] == "ambiguous"
    assert outcome["stage"]["state"] == "waiting_reconciliation"
    assert outcome["stage"]["next_attempt_at"] is None, "nothing is scheduled: a person reconciles"
    assert outcome["attempt"]["retry_count"] == 0
    from pipe import attempts as attempts_mod
    assert attempts_mod.is_unresolved(conn, attempt["id"])
    with pytest.raises(attempts_mod.UnresolvedAttempt):
        attempts_mod.require_resolved(conn, attempt["id"])


def test_fault_6_malformed_output_repairs_twice_and_never_writes_an_artifact(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project, state="gating")
    for expected in (1, 2):
        outcome = failures.apply(conn, stage=stage, attempt=attempt,
                                 answer=failures.classify(MalformedResponse("not json")), now=MOMENT)
        assert outcome["stage"]["inner_repairs_used"] == expected
        assert outcome["stage"]["state"] == "repairing"
        stage = outcome["stage"]
        db.x(conn, "UPDATE attempt SET status = 'parked' WHERE id = %s", (attempt["id"],))
    outcome = failures.apply(conn, stage=stage, attempt=attempt,
                             answer=failures.classify(MalformedResponse("not json")), now=MOMENT)
    assert outcome["stage"]["inner_repairs_used"] == failures.REPAIRS_ALLOWED
    assert outcome["stage"]["state"] != "waiting_capacity", "malformed output never parks"
    assert outcome["attempt"]["status"] == "invalid_output"
    assert db.scalar(conn, "SELECT count(*) FROM artifact_version") == 0, "nothing was published"


def test_fault_7_context_overflow_fails_the_attempt_and_keeps_the_stage_recoverable(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    outcome = failures.apply(conn, stage=stage, attempt=attempt,
                             answer=failures.classify(failures.ContextOverflow("did not fit")),
                             now=MOMENT)
    assert outcome["attempt"]["status"] == "context_overflow"
    assert outcome["stage"]["state"] == "authoring", "recoverable, not terminal"
    assert outcome["stage"]["next_attempt_at"] is None, "overflow is not a park"
    assert db.scalar(conn, "SELECT count(*) FROM artifact_version") == 0
