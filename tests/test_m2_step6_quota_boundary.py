"""M2 step 6, plan requirement 6: a quota wall crossed at a day boundary.

The stage keeps its attempt identity, its completed work, its retry state, its tier and its data
class, and resumption after the boundary duplicates no completed work.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from pipe import db, failures, projects, quota

PROVIDER, MODEL = "local-stub", "stub-author-v1"
MOMENT = datetime(2026, 12, 7, 23, 50, tzinfo=timezone.utc)
RESET = datetime(2026, 12, 8, 0, 0, tzinfo=timezone.utc)


def _day_window(conn, *, limit: int, used: int, resets_at: datetime) -> None:
    db.x(
        conn,
        """
        INSERT INTO quota_state (provider_id, model_id, window_kind, used, reserved, "limit", resets_at)
        VALUES (%s, %s, 'day', %s, 0, %s, %s)
        ON CONFLICT (provider_id, model_id, window_kind)
        DO UPDATE SET used = %s, reserved = 0, "limit" = %s, resets_at = %s
        """,
        (PROVIDER, MODEL, used, limit, resets_at, used, limit, resets_at),
    )


def _stage_and_attempt(conn, project) -> tuple[dict, dict]:
    stage = projects.stage_row(conn, project["id"], "requirements")
    db.x(conn, "UPDATE stage SET state = 'authoring' WHERE id = %s", (stage["id"],))
    stage = projects.stage_row(conn, project["id"], "requirements")
    attempt_id = "00000000-0000-0000-0000-00000000d001"
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES (%s, %s, 1, 0, 'author', 'T1', %s, %s, 'p', 'i', %s, 'parked')
        """, (attempt_id, stage["id"], PROVIDER, MODEL, attempt_id))
    return stage, db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))


def test_a_stage_that_hits_the_day_wall_resumes_after_the_reset_without_duplicating_work(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    _day_window(conn, limit=1000, used=1000, resets_at=RESET)
    artifacts_before = db.scalar(conn, "SELECT count(*) FROM artifact_version")

    with pytest.raises(quota.QuotaExhausted) as refused:
        quota.reserve(conn, provider_id=PROVIDER, model_id=MODEL, tokens_in=50, tokens_out=50,
                      tier="T1", data_class="synthetic", at=MOMENT)
    assert refused.value.resets_at == RESET, "the wall names the reset the code actually uses"

    answer = failures.classify(refused.value, now=MOMENT)
    assert answer.kind == failures.CAPACITY
    outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, now=MOMENT)
    assert outcome["stage"]["state"] == "waiting_capacity"
    assert outcome["stage"]["next_attempt_at"] == RESET

    with pytest.raises(failures.RetryNotDue, match="not before"):
        failures.require_retry_ready(outcome["stage"], now=RESET - timedelta(minutes=1))
    failures.require_retry_ready(outcome["stage"], now=RESET)

    # the boundary: the same provider and model now have room again
    reservation = quota.reserve(conn, provider_id=PROVIDER, model_id=MODEL, tokens_in=50,
                                tokens_out=50, tier="T1", data_class="synthetic",
                                at=RESET + timedelta(seconds=30))
    assert reservation.tokens == 100
    day = db.q1(conn, "SELECT * FROM quota_state WHERE provider_id = %s AND model_id = %s "
                      "AND window_kind = 'day'", (PROVIDER, MODEL))
    assert day["used"] == 0 and day["reserved"] == 100, "the new window starts clean"
    assert day["resets_at"] > RESET, "and names the next reset"

    # identity, work, retry state, tier and data class survive the wall
    after = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt["id"],))
    assert after["id"] == attempt["id"]
    assert after["tier"] == attempt["tier"] == "T1"
    assert after["retry_count"] == attempt["retry_count"] == 0, "a park is not a retry"
    assert db.scalar(conn, "SELECT count(*) FROM artifact_version") == artifacts_before
    assert db.scalar(conn, "SELECT data_class FROM project WHERE id = %s",
                     (project["id"],)) == project["data_class"]


def test_a_reservation_before_the_reset_is_not_credited_with_a_new_window(conn) -> None:
    _day_window(conn, limit=1000, used=900, resets_at=RESET)
    quota.reserve(conn, provider_id=PROVIDER, model_id=MODEL, tokens_in=50, tokens_out=50,
                  tier="T1", data_class="synthetic", at=MOMENT)
    day = db.q1(conn, "SELECT * FROM quota_state WHERE provider_id = %s AND model_id = %s "
                      "AND window_kind = 'day'", (PROVIDER, MODEL))
    assert day["used"] == 900 and day["reserved"] == 100, "mid-window reservations add up"
    assert day["resets_at"] == RESET


def test_the_roll_is_per_window_and_leaves_an_unexpired_one_alone(conn) -> None:
    _day_window(conn, limit=1000, used=1000, resets_at=RESET)
    db.x(conn, "INSERT INTO quota_state (provider_id, model_id, window_kind, used, reserved, "
               "\"limit\", resets_at) VALUES (%s, %s, 'minute', 5, 0, 100, %s)",
         (PROVIDER, MODEL, RESET + timedelta(hours=1)))
    rolled = quota.roll_window(conn, provider_id=PROVIDER, model_id=MODEL, at=RESET)
    assert rolled == ["day"], "only the window whose reset has passed rolls"
    minute = db.q1(conn, "SELECT * FROM quota_state WHERE provider_id = %s AND model_id = %s "
                         "AND window_kind = 'minute'", (PROVIDER, MODEL))
    assert minute["used"] == 5, "an unexpired window keeps its usage"
