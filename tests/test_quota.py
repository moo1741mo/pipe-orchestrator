"""M2 step 5: quota accounting. Estimate and reported usage stay separate, and are compared."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from pipe import db, projects, quota
from pipe.ids import stable_id


def _attempt(conn, project, *, tier="T1", provider="local-stub", model="stub-author-v1") -> str:
    stage = projects.stage_row(conn, project["id"], "requirements")
    attempt_id = stable_id("attempt", project["id"], "quota", str(datetime.now()))
    db.x(
        conn,
        """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES (%s, %s, 1, 0, 'author', %s, %s, %s, 'p', 'i', %s, 'parked')
        """,
        (attempt_id, stage["id"], tier, provider, model, attempt_id),
    )
    return attempt_id


def test_the_tolerance_starts_as_a_proposal_with_no_run_behind_it(conn) -> None:
    """The settled decision, not the earlier proposal: 10 percent on input estimates and 5 percent
    on output tokens, recorded in docs/m2-reconciliation.md section 4, as one row per direction."""
    in_force = quota.tolerance(conn)
    assert float(in_force["input"]["tolerance_pct"]) == 10.0
    assert float(in_force["output"]["tolerance_pct"]) == 5.0
    assert in_force["input"]["id"] == "initial-input"
    assert in_force["output"]["id"] == "initial-output"
    for row in in_force.values():
        assert row["source"] == "proposal"
        assert row["measured_from_run"] is None
        assert str(row["set_on"]) == "2026-12-11", "the date the choice was made"
    history = db.q(conn, "SELECT * FROM quota_tolerance WHERE tolerance_pct = 15.00")
    assert history, "the 15 percent row stays as history rather than being deleted"


def test_a_measured_tolerance_must_name_the_run_it_came_from(conn) -> None:
    with pytest.raises(quota.QuotaRefused, match="must name the run"):
        quota.set_tolerance(conn, direction="input", tolerance_pct=11.0, source="measured")
    in_force = quota.set_tolerance(
        conn, direction="input", tolerance_pct=11.0, source="measured",
        measured_from_run="20261207T110954Z-battery-m2-step4b-014322a4")
    assert in_force["input"]["measured_from_run"].endswith("014322a4")
    assert float(in_force["input"]["tolerance_pct"]) == 11.0
    assert float(in_force["output"]["tolerance_pct"]) == 5.0, (
        "measuring one direction does not move the other")


def test_a_reservation_holds_both_windows_and_settling_releases_it(conn) -> None:
    moment = datetime(2026, 12, 7, 12, 0, 15, tzinfo=timezone.utc)
    reservation = quota.reserve(conn, provider_id="local-stub", model_id="stub-author-v1",
                               tokens_in=800, tokens_out=200, at=moment)
    rows = db.q(conn, "SELECT * FROM quota_state WHERE provider_id = 'local-stub' "
                      "AND model_id = 'stub-author-v1' ORDER BY window_kind")
    assert {row["window_kind"] for row in rows} == {"minute", "day"} | set(quota.REQUEST_WINDOWS)
    tokens = [row for row in rows if row["window_kind"] in quota.WINDOWS]
    assert all(row["reserved"] == 1000 and row["used"] == 0 for row in tokens)
    requests = [row for row in rows if row["window_kind"] in quota.REQUEST_WINDOWS]
    assert all(row["reserved"] == 1 and row["used"] == 0 for row in requests), (
        "a request is one request in a window of its own (R9-6), not a token count")
    quota.settle(conn, reservation, tokens_in=700, tokens_out=180, at=moment)
    rows = db.q(conn, "SELECT * FROM quota_state WHERE provider_id = 'local-stub' "
                      "AND model_id = 'stub-author-v1'")
    assert all(row["reserved"] == 0 for row in rows)
    tokens = [row for row in rows if row["window_kind"] in quota.WINDOWS]
    requests = [row for row in rows if row["window_kind"] in quota.REQUEST_WINDOWS]
    assert all(row["used"] == 880 for row in tokens), (
        "used moves by what was reported, not the estimate")
    assert all(row["used"] == 1 for row in requests), "one request, counted once"


def test_a_window_with_no_room_refuses_and_names_its_reset(conn) -> None:
    moment = datetime(2026, 12, 7, 12, 0, 15, tzinfo=timezone.utc)
    db.x(conn, """
        INSERT INTO quota_state (provider_id, model_id, window_kind, used, "limit", resets_at)
        VALUES ('local-stub', 'stub-author-v1', 'minute', 950, 1000, %s)
        """, (moment.replace(second=0, microsecond=0) + timedelta(minutes=1),))
    with pytest.raises(quota.QuotaExhausted) as excinfo:
        quota.reserve(conn, provider_id="local-stub", model_id="stub-author-v1",
                      tokens_in=100, tokens_out=0, at=moment)
    assert excinfo.value.window_kind == "minute"
    assert excinfo.value.resets_at is not None
    rows = db.q(conn, "SELECT * FROM quota_state WHERE provider_id = 'local-stub'")
    assert len(rows) == 1, "a refused reservation writes nothing, not even the window that had room"
    assert rows[0]["reserved"] == 0


def test_t1_capacity_is_reserved_for_synthetic_and_public_work(conn) -> None:
    with pytest.raises(quota.QuotaRefused, match="reserved for synthetic and public work"):
        quota.reserve(conn, provider_id="local-stub", model_id="stub-author-v1", tokens_in=10,
                      tokens_out=10, tier="T1", data_class="confidential")
    quota.reserve(conn, provider_id="local-stub", model_id="stub-author-v1", tokens_in=10,
                  tokens_out=10, tier="T1", data_class="synthetic")


def test_a_call_with_no_estimate_is_unestimated_and_never_counted_as_reconciled(
        conn, project) -> None:
    """A zero estimate is not an estimate of zero: the provider is not blamed for our silence."""
    attempt_id = _attempt(conn, project)
    quota.record_usage(conn, attempt_id, tokens_in=900, tokens_out=400)
    attempt = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))
    outcome = quota.reconcile(conn, attempt)
    assert outcome["status"] == "unestimated", outcome
    assert outcome["counted_as_reconciled"] is False
    for name in ("input", "output"):
        assert outcome["directions"][name]["status"] == "unestimated"
        assert outcome["directions"][name]["delta"] is None
    assert "not fully reconciled" in outcome["reason"]


def test_six_percent_against_a_five_percent_output_tolerance_is_outside_it(conn, project) -> None:
    """Six percent is inside the ten percent input tolerance and outside the five percent output
    one, so the same delta gets two different verdicts. That is why there are two numbers."""
    attempt_id = _attempt(conn, project)
    quota.record_estimate(conn, attempt_id, tokens_in=1000, tokens_out=1000)
    quota.record_usage(conn, attempt_id, tokens_in=1060, tokens_out=1060)
    attempt = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))
    outcome = quota.reconcile(conn, attempt)
    assert outcome["status"] == "outside_tolerance", outcome
    assert outcome["failing"] == ["output"], outcome
    assert outcome["directions"]["output"]["delta_pct"] == 6.0
    assert outcome["directions"]["output"]["status"] == "outside_tolerance"
    assert outcome["directions"]["input"]["delta_pct"] == 6.0
    assert outcome["directions"]["input"]["status"] == "within_tolerance"
    assert outcome["counted_as_reconciled"] is False


def test_eleven_percent_against_the_ten_percent_input_tolerance_is_outside_it(conn, project) -> None:
    attempt_id = _attempt(conn, project)
    quota.record_estimate(conn, attempt_id, tokens_in=1000, tokens_out=1000)
    quota.record_usage(conn, attempt_id, tokens_in=1110, tokens_out=1000)
    attempt = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))
    outcome = quota.reconcile(conn, attempt)
    assert outcome["status"] == "outside_tolerance", outcome
    assert outcome["failing"] == ["input"], outcome
    assert outcome["directions"]["input"]["status"] == "outside_tolerance"
    assert outcome["directions"]["output"]["status"] == "exact"


def test_exact_under_and_over_reported_usage_each_get_their_own_answer(conn, project) -> None:
    for estimated, reported, expected, sides in (
        ((500, 500), (500, 500), "exact", ("exact", "exact")),
        ((500, 500), (450, 480), "within_tolerance", ("within_tolerance", "within_tolerance")),
        ((500, 500), (900, 900), "outside_tolerance", ("outside_tolerance", "outside_tolerance")),
    ):
        attempt_id = _attempt(conn, project)
        quota.record_estimate(conn, attempt_id, tokens_in=estimated[0], tokens_out=estimated[1])
        quota.record_usage(conn, attempt_id, tokens_in=reported[0], tokens_out=reported[1])
        attempt = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))
        outcome = quota.reconcile(conn, attempt)
        assert outcome["status"] == expected, outcome
        assert (outcome["directions"]["input"]["status"],
                outcome["directions"]["output"]["status"]) == sides, outcome
        assert outcome["counted_as_reconciled"] is (expected != "outside_tolerance")


def test_missing_usage_is_unavailable_and_never_a_successful_reconciliation(conn, project) -> None:
    attempt_id = _attempt(conn, project)
    quota.record_estimate(conn, attempt_id, tokens_in=500, tokens_out=500)
    quota.record_usage(conn, attempt_id, tokens_in=0, tokens_out=0, usage_available=False)
    attempt = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))
    outcome = quota.reconcile(conn, attempt)
    assert outcome["status"] == "unavailable"
    assert outcome["counted_as_reconciled"] is False
    for name in ("input", "output"):
        assert outcome["directions"][name]["status"] == "unavailable"
        assert outcome["directions"][name]["reported"] is None
    assert "nothing to reconcile" in outcome["reason"]


def test_an_attempt_cannot_carry_counts_with_no_usage(conn, project) -> None:
    attempt_id = _attempt(conn, project)
    with pytest.raises(quota.QuotaRefused, match="cannot carry token counts"):
        quota.record_usage(conn, attempt_id, tokens_in=5, tokens_out=0, usage_available=False)
    db.x(conn, "UPDATE attempt SET tokens_in = 5 WHERE id = %s", (attempt_id,))
    with pytest.raises(psycopg.errors.CheckViolation, match="attempt_missing_usage_has_no_tokens"):
        db.x(conn, "UPDATE attempt SET usage_available = false WHERE id = %s", (attempt_id,))


def test_the_two_numbers_are_never_written_to_one_column(conn, project) -> None:
    """Settling a call moves `used` by the report and leaves the estimate where it was."""
    attempt_id = _attempt(conn, project)
    moment = datetime(2026, 12, 7, 12, 0, 15, tzinfo=timezone.utc)
    reservation = quota.reserve(conn, provider_id="local-stub", model_id="stub-author-v1",
                               tokens_in=1000, tokens_out=0, at=moment)
    quota.record_estimate(conn, attempt_id, tokens_in=1000, tokens_out=0)
    quota.record_usage(conn, attempt_id, tokens_in=1200, tokens_out=0)
    quota.settle(conn, reservation, tokens_in=1200, tokens_out=0, at=moment)
    attempt = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))
    assert attempt["tokens_estimated_in"] == 1000, "the estimate is not rewritten to match the report"
    assert attempt["tokens_in"] == 1200
    used = db.q1(conn, "SELECT used FROM quota_state WHERE provider_id = 'local-stub' "
                       "AND model_id = 'stub-author-v1' AND window_kind = 'day'")
    assert used["used"] == 1200, "the counter moves by the report, not the estimate"
