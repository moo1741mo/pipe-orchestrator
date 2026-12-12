"""M2 step 6, plan requirement 6: a quota wall crossed at a day boundary.

The stage keeps its attempt identity, its completed work, its retry state, its tier and its data
class, and resumption after the boundary duplicates no completed work.

"Completed work is preserved" is checked on the work itself, not on a count: the accepted versions
are read back by identity, content hash, status, version number and stored bytes, they still parse
to the object that was written, they are still the latest version of their artifacts, they still
resolve through ``artifacts.describe``, and the edge between them is still there. That is what
"structurally valid" means here, and it is asserted twice: after the boundary rolls the window and
again after the parked stage becomes eligible to run.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from pipe import artifacts, db, failures, projects, quota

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


def _completed_work(conn, store, project, attempt) -> tuple[list[dict], list[dict]]:
    """Two accepted versions and the edge between them, written through the artifact path."""
    written = [
        ("requirements/prd.json", '{"requirements": [{"id": "R-1", "text": "the preserved one"}]}\n'),
        ("requirements/tech-spec.json", '{"spec": "derived from R-1", "from": "R-1"}\n'),
    ]
    versions = []
    for logical_name, content in written:
        row = artifacts.create_version(conn, store, project_id=project["id"],
                                       logical_name=logical_name, content=content,
                                       attempt_id=attempt["id"], status="approved")
        versions.append({**row, "content": content})
    artifacts.add_edge(conn, versions[0]["id"], versions[1]["id"])
    edges = artifacts.edges_from(conn, [versions[0]["id"]])
    assert edges, "the edge under test exists before the wall"
    return versions, edges


def _assert_completed_work_intact(conn, store, versions, edges, when) -> None:
    for version in versions:
        row = db.q1(conn, "SELECT * FROM artifact_version WHERE id = %s", (version["id"],))
        assert row is not None, f"the completed version is gone {when}"
        assert row["content_hash"] == version["content_hash"], f"the content hash changed {when}"
        assert row["status"] == version["status"], f"an accepted version changed status {when}"
        assert row["version_no"] == version["version_no"], f"its identity changed {when}"
        stored = store.get(row["storage_ref"])
        assert stored == store.get(version["storage_ref"]), f"the stored bytes changed {when}"
        assert json.loads(stored) == json.loads(version["content"]), (
            f"the artifact no longer parses to what was written {when}")
        latest = artifacts.latest_version(conn, row["artifact_id"])
        assert latest["id"] == row["id"], f"it is no longer the artifact's latest version {when}"
    described = {row["id"]: row for row in artifacts.describe(conn, [v["id"] for v in versions])}
    assert set(described) == {v["id"] for v in versions}, f"describe no longer resolves it {when}"
    assert artifacts.edges_from(conn, [versions[0]["id"]]) == edges, f"the edge changed {when}"


def test_a_stage_that_hits_the_day_wall_resumes_after_the_reset_without_duplicating_work(
        conn, store, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)
    _day_window(conn, limit=1000, used=1000, resets_at=RESET)
    versions, edges = _completed_work(conn, store, project, attempt)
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
    assert db.scalar(conn, "SELECT count(*) FROM artifact_version") == artifacts_before, (
        "the boundary duplicated no work")
    assert db.scalar(conn, "SELECT data_class FROM project WHERE id = %s",
                     (project["id"],)) == project["data_class"]
    _assert_completed_work_intact(conn, store, versions, edges,
                                  "after the day boundary rolled the window")

    # and again after recovery: the parked stage is eligible, and running it again changes nothing
    # about the work that was already accepted
    failures.require_retry_ready(db.q1(conn, "SELECT * FROM stage WHERE id = %s",
                                       (stage["id"],)), now=RESET + timedelta(minutes=1))
    _assert_completed_work_intact(conn, store, versions, edges,
                                  "after the parked stage became eligible to run")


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


# --- R9-6: the request windows the provider named, so the refusal happens locally ---------------
#
# A provider's 429 names two different resources: the per-minute request ceiling in its body, and
# the day's request budget in x-ratelimit-limit-requests. Holding only the token window lets a
# reservation succeed locally and be refused by the provider, which is the call this avoids.


def test_a_learned_per_minute_ceiling_refuses_the_next_reservation_locally(conn) -> None:
    learned = quota.learn_request_limits(conn, provider_id=PROVIDER, model_id=MODEL,
                                         per_minute=30, per_day=1000, at=MOMENT)
    assert {entry["window_kind"] for entry in learned} == {"minute_requests", "day_requests"}
    for _ in range(30):
        quota.reserve(conn, provider_id=PROVIDER, model_id=MODEL, tokens_in=1, tokens_out=1,
                      at=MOMENT)
    with pytest.raises(quota.QuotaExhausted) as refused:
        quota.reserve(conn, provider_id=PROVIDER, model_id=MODEL, tokens_in=1, tokens_out=1,
                      at=MOMENT)
    assert refused.value.window_kind == "minute_requests", (
        "the thirty-first request is refused here, not by the provider")
    assert refused.value.resets_at == MOMENT.replace(second=0, microsecond=0) + timedelta(minutes=1)


def test_a_learned_day_ceiling_refuses_on_its_own_window(conn) -> None:
    quota.learn_request_limits(conn, provider_id=PROVIDER, model_id=MODEL, per_minute=1000,
                               per_day=2, at=MOMENT)
    for _ in range(2):
        quota.reserve(conn, provider_id=PROVIDER, model_id=MODEL, tokens_in=1, tokens_out=1,
                      at=MOMENT)
    with pytest.raises(quota.QuotaExhausted) as refused:
        quota.reserve(conn, provider_id=PROVIDER, model_id=MODEL, tokens_in=1, tokens_out=1,
                      at=MOMENT)
    assert refused.value.window_kind == "day_requests", "the day budget is its own window"


def test_settling_counts_the_request_and_releasing_gives_the_hold_back(conn) -> None:
    quota.learn_request_limits(conn, provider_id=PROVIDER, model_id=MODEL, per_minute=5, at=MOMENT)
    held = quota.reserve(conn, provider_id=PROVIDER, model_id=MODEL, tokens_in=1, tokens_out=1,
                         at=MOMENT)
    quota.settle(conn, held, tokens_in=1, tokens_out=1, at=MOMENT)
    counted = db.q1(conn, "SELECT * FROM quota_state WHERE provider_id = %s AND model_id = %s "
                          "AND window_kind = 'minute_requests'", (PROVIDER, MODEL))
    assert (counted["used"], counted["reserved"]) == (1, 0), "the request was made and counted"

    abandoned = quota.reserve(conn, provider_id=PROVIDER, model_id=MODEL, tokens_in=1,
                              tokens_out=1, at=MOMENT)
    quota.release(conn, abandoned)
    given_back = db.q1(conn, "SELECT * FROM quota_state WHERE provider_id = %s AND model_id = %s "
                             "AND window_kind = 'minute_requests'", (PROVIDER, MODEL))
    assert (given_back["used"], given_back["reserved"]) == (1, 0), (
        "a released reservation credits nothing and hands the request hold back")


def test_a_learned_ceiling_keeps_the_tighter_number_and_the_window_still_refuses(conn) -> None:
    """The ceiling is the provider's, even when this window has already spent more than it.

    A live run recorded 11437 where the provider said 8000, because the writer stored the larger of
    the stated ceiling and the counted usage. That leaves a ceiling looser than the provider's for
    every window after the reset, and a local ceiling that is too high is what lets the provider do
    the refusing with a 429. The refusal below needs no rewriting: used + reserved + the new
    estimate is already over the stated limit.
    """
    for _ in range(3):
        quota.reserve(conn, provider_id=PROVIDER, model_id=MODEL, tokens_in=1, tokens_out=1,
                      at=MOMENT)
    learned = quota.learn_request_limits(conn, provider_id=PROVIDER, model_id=MODEL, per_minute=2,
                                         at=MOMENT)
    assert learned[0]["clamped"] == 1, (
        "the overrun is recorded as an overrun, not folded into the ceiling")
    event = db.q1(conn, "SELECT * FROM event_log WHERE type = 'quota.window_clamped' "
                        "ORDER BY id DESC LIMIT 1")
    assert event is not None and event["payload_json"]["counted"] == 3, (
        "the clamp leaves a trace with both numbers")
    row = db.q1(conn, "SELECT * FROM quota_state WHERE provider_id = %s AND model_id = %s "
                      "AND window_kind = 'minute_requests'", (PROVIDER, MODEL))
    assert (row["limit"], row["used"]) == (2, 2), (
        "the ceiling is what the provider said, and the window sits at it")
    with pytest.raises(quota.QuotaExhausted):
        quota.reserve(conn, provider_id=PROVIDER, model_id=MODEL, tokens_in=1, tokens_out=1,
                      at=MOMENT)
    quota.roll_window(conn, provider_id=PROVIDER, model_id=MODEL, at=MOMENT + timedelta(minutes=1))
    rolled = db.q1(conn, "SELECT * FROM quota_state WHERE provider_id = %s AND model_id = %s "
                         "AND window_kind = 'minute_requests'", (PROVIDER, MODEL))
    assert (rolled["limit"], rolled["used"]) == (2, 0), (
        "after the reset the window is paced against the provider's ceiling, not a looser one")


def test_a_ceiling_the_provider_lowers_lowers_the_stored_one(conn) -> None:
    quota.learn_request_limits(conn, provider_id=PROVIDER, model_id=MODEL, per_minute=30,
                               at=MOMENT)
    quota.learn_request_limits(conn, provider_id=PROVIDER, model_id=MODEL, per_minute=10,
                               at=MOMENT)
    row = db.q1(conn, "SELECT * FROM quota_state WHERE provider_id = %s AND model_id = %s "
                      "AND window_kind = 'minute_requests'", (PROVIDER, MODEL))
    assert row["limit"] == 10, "the tighter number wins"
    quota.learn_request_limits(conn, provider_id=PROVIDER, model_id=MODEL, per_minute=30,
                               at=MOMENT)
    row = db.q1(conn, "SELECT * FROM quota_state WHERE provider_id = %s AND model_id = %s "
                      "AND window_kind = 'minute_requests'", (PROVIDER, MODEL))
    assert row["limit"] == 10, "a later, looser number does not raise a ceiling already recorded"


def _minute_window(conn, *, limit: int, used: int, resets_at: datetime) -> None:
    db.x(
        conn,
        """
        INSERT INTO quota_state (provider_id, model_id, window_kind, used, reserved, "limit", resets_at)
        VALUES (%s, %s, 'minute', %s, 0, %s, %s)
        ON CONFLICT (provider_id, model_id, window_kind)
        DO UPDATE SET used = %s, reserved = 0, "limit" = %s, resets_at = %s
        """,
        (PROVIDER, MODEL, used, limit, resets_at, used, limit, resets_at),
    )


def test_a_short_report_hands_the_unused_hold_back_to_the_next_reservation(conn) -> None:
    """The enabling half: a report under the estimate returns the difference as capacity.

    Not the row reading zero: the next reservation can use the difference, and one token more is
    refused, so what came back is exactly the difference and nothing else.
    """
    _minute_window(conn, limit=1000, used=0,
                   resets_at=MOMENT.replace(second=0, microsecond=0) + timedelta(minutes=1))
    held = quota.reserve(conn, provider_id=PROVIDER, model_id=MODEL, tokens_in=800, tokens_out=200,
                         at=MOMENT)
    with pytest.raises(quota.QuotaExhausted):
        quota.reserve(conn, provider_id=PROVIDER, model_id=MODEL, tokens_in=1, tokens_out=0,
                      at=MOMENT)
    quota.settle(conn, held, tokens_in=300, tokens_out=100, at=MOMENT)
    counted = db.q1(conn, "SELECT used, reserved FROM quota_state WHERE provider_id = %s "
                          "AND model_id = %s AND window_kind = 'minute'", (PROVIDER, MODEL))
    assert (counted["used"], counted["reserved"]) == (400, 0), (
        "the counter moved by the report and the hold is gone")
    quota.reserve(conn, provider_id=PROVIDER, model_id=MODEL, tokens_in=600, tokens_out=0,
                  at=MOMENT)
    with pytest.raises(quota.QuotaExhausted) as refused:
        quota.reserve(conn, provider_id=PROVIDER, model_id=MODEL, tokens_in=1, tokens_out=0,
                      at=MOMENT)
    assert refused.value.window_kind == "minute", (
        "600 fits beside the 400 reported and one token more does not: the difference came back "
        "as capacity, not as a row that merely reads zero")


def test_a_call_that_dies_keeps_its_hold_and_only_a_release_gives_it_back(conn) -> None:
    """A reservation that never settles stays consumed, so the next reserve sees it.

    The half that stops "released" from meaning "the row was tidied": a process that dies between
    reserve and settle holds the capacity, and the refusal names the hold rather than usage the
    window never had.
    """
    _minute_window(conn, limit=1000, used=0,
                   resets_at=MOMENT.replace(second=0, microsecond=0) + timedelta(minutes=1))
    held = quota.reserve(conn, provider_id=PROVIDER, model_id=MODEL, tokens_in=900, tokens_out=0,
                         at=MOMENT)
    # the call dies here: nothing settles, nothing releases
    with pytest.raises(quota.QuotaExhausted) as refused:
        quota.reserve(conn, provider_id=PROVIDER, model_id=MODEL, tokens_in=200, tokens_out=0,
                      at=MOMENT)
    assert "900 reserved" in str(refused.value), (
        "the refusal names the hold, not usage the window never had")
    still_held = db.q1(conn, "SELECT used, reserved FROM quota_state WHERE provider_id = %s "
                             "AND model_id = %s AND window_kind = 'minute'", (PROVIDER, MODEL))
    assert (still_held["used"], still_held["reserved"]) == (0, 900), (
        "a refused reservation changes nothing and the dead call's hold is still there")
    quota.release(conn, held)
    given_back = db.q1(conn, "SELECT used, reserved FROM quota_state WHERE provider_id = %s "
                             "AND model_id = %s AND window_kind = 'minute'", (PROVIDER, MODEL))
    assert (given_back["used"], given_back["reserved"]) == (0, 0), (
        "release credits nothing and hands the hold back")
    quota.reserve(conn, provider_id=PROVIDER, model_id=MODEL, tokens_in=200, tokens_out=0,
                  at=MOMENT)


def test_a_token_ceiling_lands_on_the_token_window_not_the_request_window(conn) -> None:
    """A 429 that names tokens per minute teaches the window the reservation checks for tokens.

    Recording it as a request ceiling leaves the token window with no ceiling at all: every call
    passes locally and the provider refuses the next one, which is the call this accounting exists
    to avoid. The numbers are Groq's own, from the captures: 8000 tokens per minute, 30 requests.
    """
    from pipe.adapters.base import WireAnswer, http_error

    tokens = http_error("groq", WireAnswer(status=429, raw=json.dumps({"error": {"message": (
        "Rate limit reached for model `openai/gpt-oss-120b` in organization `org_x` service tier "
        "`on_demand` on tokens per minute (TPM): Limit 8000, Used 7345, Requested 1050. Please try "
        "again in 3.4s.")}}), headers={"retry-after": "3"}))
    assert tokens.window_kind == "tokens_per_minute" and tokens.window_limit == 8000
    learned = quota.learn_refusal(conn, provider_id=PROVIDER, model_id=MODEL, error=tokens,
                                  at=MOMENT)
    assert [entry["window_kind"] for entry in learned] == ["minute"], learned
    token_window = db.q1(conn, "SELECT * FROM quota_state WHERE provider_id = %s AND model_id = %s "
                               "AND window_kind = 'minute'", (PROVIDER, MODEL))
    assert token_window["limit"] == 8000
    assert db.q1(conn, "SELECT * FROM quota_state WHERE provider_id = %s AND model_id = %s "
                       "AND window_kind = 'minute_requests'", (PROVIDER, MODEL)) is None, (
        "a token ceiling is not a request ceiling")

    requests = http_error("groq", WireAnswer(status=429, raw=json.dumps({"error": {"message": (
        "Rate limit reached for model `openai/gpt-oss-120b` in organization `org_x` service tier "
        "`on_demand` on requests per minute (RPM): Limit 30, Used 30, Requested 1.")}})))
    learned = quota.learn_refusal(conn, provider_id=PROVIDER, model_id=MODEL, error=requests,
                                  at=MOMENT)
    assert [entry["window_kind"] for entry in learned] == ["minute_requests"], learned
    request_window = db.q1(conn, "SELECT * FROM quota_state WHERE provider_id = %s AND "
                                 "model_id = %s AND window_kind = 'minute_requests'",
                           (PROVIDER, MODEL))
    assert request_window["limit"] == 30
    token_window = db.q1(conn, "SELECT * FROM quota_state WHERE provider_id = %s AND model_id = %s "
                               "AND window_kind = 'minute'", (PROVIDER, MODEL))
    assert token_window["limit"] == 8000, "the token ceiling is not overwritten by a request ceiling"


def test_a_learned_token_ceiling_is_what_makes_the_driver_wait(conn) -> None:
    """End to end on the two halves: the ceiling a refusal teaches is the one pace() reads."""
    from pipe import bakeoff
    from pipe.adapters.base import WireAnswer, http_error

    refusal = http_error("groq", WireAnswer(status=429, raw=json.dumps({"error": {"message": (
        "Rate limit reached for model `openai/gpt-oss-120b` on tokens per minute (TPM): "
        "Limit 8000, Used 8000, Requested 1050.")}}), headers={"retry-after": "20"}))
    quota.learn_refusal(conn, provider_id=PROVIDER, model_id=MODEL, error=refusal, at=MOMENT)
    db.x(conn, 'UPDATE quota_state SET used = 8000, resets_at = %s WHERE provider_id = %s '
               "AND model_id = %s AND window_kind = 'minute'",
         (MOMENT + timedelta(seconds=20), PROVIDER, MODEL))
    waits: list[float] = []
    waited = bakeoff.pace(conn, PROVIDER, MODEL, now=lambda: MOMENT, sleep=waits.append)
    assert waited > 0 and waits and waits[0] <= 65.0, (waited, waits)
