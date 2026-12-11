"""M2 step 1: the router's database surface and the two new stage states.

Every check here tries the wrong thing and expects a refusal from the database or the
state machine, so a passing run means the rule holds rather than that the SQL parsed.
"""
from __future__ import annotations

import psycopg
import pytest

from pipe import db, projects, state
from pipe.ids import stable_id

PROJECT = stable_id("project", "step1")


@pytest.fixture()
def stage(conn):
    db.x(conn, "INSERT INTO project (id, name, data_class, pipeline_version) "
               "VALUES (%s, 'step1', 'synthetic', 'm2')", (PROJECT,))
    stage_id = stable_id("stage", PROJECT, "requirements")
    db.x(conn, "INSERT INTO stage (id, project_id, stage_key, state) "
               "VALUES (%s, %s, 'requirements', 'authoring')", (stage_id, PROJECT))
    # status 'active' because the M1 invariant refuses an attempt on a dormant provider;
    # which provider may actually be routed to is the allowlist's job (test_activation.py).
    db.x(conn, "INSERT INTO provider (id, name, allowed_data_classes, terms_url, status) "
               "VALUES ('gemini', 'Gemini', '{synthetic}', 'https://example.invalid', 'active')")
    db.x(conn, "INSERT INTO model_registry (id, tier, provider_id, model_id, family, enabled, "
               "terms_reference, terms_source, terms_checked_on) "
               "VALUES ('gemini-flash', 'T2', 'gemini', 'gemini-2.5-flash', 'gemini', true, "
               "'the clause as this test read it', 'https://example.invalid/model-terms', CURRENT_DATE)")
    return projects.stage_row(conn, PROJECT, "requirements")


def _attempt(conn, stage_row, *, status="ok", **columns) -> str:
    attempt_id = stable_id("test-attempt", stage_row["id"], "author", status, len(columns))
    names = ["id", "stage_id", "outer_round", "inner_index", "kind", "tier", "provider_id",
             "model_id", "prompt_hash", "input_bundle_hash", "idempotency_key", "status"]
    values = [attempt_id, stage_row["id"], 1, 0, "author", "T2", "gemini", "gemini-2.5-flash",
              "p", "i", attempt_id, status]
    for name, value in columns.items():
        names.append(name)
        values.append(value)
    placeholders = ", ".join(["%s"] * len(values))
    db.x(conn, f"INSERT INTO attempt ({', '.join(names)}) VALUES ({placeholders})", tuple(values))
    return attempt_id


# --- the two new stage states -------------------------------------------------

def test_waiting_provider_is_a_legal_parking_state_and_leads_back_to_work() -> None:
    assert state.can_transition("authoring", "waiting_provider")
    assert state.can_transition("waiting_provider", "ready")
    assert state.can_transition("waiting_reconciliation", "authoring")
    assert not state.can_transition("waiting_provider", "gating"), "a parked call is not a passed one"


def test_a_parked_stage_round_trips_in_the_database(conn, stage) -> None:
    parked = state.transition(conn, stage, "waiting_provider", reason="provider returned 503")
    assert parked["state"] == "waiting_provider"
    resumed = state.transition(conn, parked, "authoring", reason="provider healthy again")
    assert resumed["state"] == "authoring"


def test_both_new_stage_states_exist_in_the_enum(conn) -> None:
    labels = {row["enumlabel"] for row in conn.execute(
        "SELECT e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
        "WHERE t.typname = 'stage_state'").fetchall()}
    assert {"waiting_provider", "waiting_reconciliation"} <= labels
    attempt_labels = {row["enumlabel"] for row in conn.execute(
        "SELECT e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
        "WHERE t.typname = 'attempt_status'").fetchall()}
    assert {"provider_unavailable", "ambiguous", "context_overflow"} <= attempt_labels


# --- the five failure answers -------------------------------------------------

def test_an_attempt_without_usage_cannot_carry_token_counts(conn, stage) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        _attempt(conn, stage, usage_available=False, tokens_in=812, tokens_out=40)
    kept = _attempt(conn, stage, usage_available=False)
    assert db.scalar(conn, "SELECT tokens_in FROM attempt WHERE id = %s", (kept,)) == 0


def test_a_context_overflow_is_recorded_with_the_pack_it_overflowed(conn, stage) -> None:
    attempt_id = _attempt(conn, stage, status="context_overflow", finished_at="now()",
                          context_pack_hash="a" * 64,
                          context_reduction='{"dropped": ["prior_review"], "kept": ["prd"]}')
    row = db.q1(conn, "SELECT context_pack_hash, context_reduction FROM attempt WHERE id = %s",
                (attempt_id,))
    assert row["context_pack_hash"] == "a" * 64
    assert row["context_reduction"]["dropped"] == ["prior_review"]


def test_an_ambiguous_attempt_must_be_closed(conn, stage) -> None:
    with pytest.raises(psycopg.errors.CheckViolation):
        _attempt(conn, stage, status="ambiguous")
    closed = _attempt(conn, stage, status="ambiguous", finished_at="now()")
    assert db.scalar(conn, "SELECT finished_at IS NOT NULL FROM attempt WHERE id = %s", (closed,))


def test_an_ambiguous_attempt_exists_before_anyone_resolves_it(conn, stage) -> None:
    """Unresolved is a state the row can hold: the decision is needed to retry, not to exist."""
    attempt_id = _attempt(conn, stage, status="ambiguous", finished_at="now()")
    row = db.q1(conn, "SELECT status, finished_at, resolution_decision, resolved_by, resolved_at "
                      "FROM attempt WHERE id = %s", (attempt_id,))
    assert row["status"] == "ambiguous"
    assert row["finished_at"] is not None
    assert row["resolution_decision"] is None
    assert row["resolved_by"] is None and row["resolved_at"] is None
    # and it stays that way: nothing in the schema resolves it on its own
    assert db.q(conn, "SELECT id FROM attempt WHERE status = 'ambiguous' "
                      "AND resolution_decision IS NULL") != []


def test_a_resolution_is_written_once_with_who_and_when(conn, stage) -> None:
    attempt_id = _attempt(conn, stage, status="ambiguous", finished_at="now()")
    with pytest.raises(psycopg.errors.RaiseException, match="needs who decided"):
        db.x(conn, "UPDATE attempt SET resolution_decision = 'counted_as_failed' WHERE id = %s",
             (attempt_id,))
    db.x(conn, "UPDATE attempt SET resolution_decision = 'counted_as_failed', "
               "resolved_by = 'owner', resolved_at = now() WHERE id = %s", (attempt_id,))
    with pytest.raises(psycopg.errors.RaiseException, match="cannot be rewritten"):
        db.x(conn, "UPDATE attempt SET resolution_decision = 'counted_as_ok' WHERE id = %s",
             (attempt_id,))
    assert db.scalar(conn, "SELECT resolution_decision FROM attempt WHERE id = %s",
                     (attempt_id,)) == "counted_as_failed"


# --- terms history ------------------------------------------------------------

def _terms(conn, *, provider_id="gemini", reviewed_on="2026-12-07", superseded_on=None) -> str:
    row_id = stable_id("terms", provider_id, reviewed_on, str(superseded_on))
    db.x(conn, """
        INSERT INTO provider_terms (id, provider_id, terms_url, reviewed_on, reviewed_by,
                                    allowed_data_classes, training_terms, retention_terms,
                                    quota_terms, record_path, record_commit, record_sha256,
                                    superseded_on)
        VALUES (%s, %s, 'https://example.invalid/terms', %s, 'build-side', '{synthetic}',
                'no training on submitted content', '30 days', 'free tier 250 requests/day',
                'docs/00-m0-decisions/10-provider-terms.md', %s, %s, %s)
        """, (row_id, provider_id, reviewed_on, "0" * 40, "f" * 64, superseded_on))
    return row_id


def test_only_one_current_terms_review_per_provider(conn, stage) -> None:
    first = _terms(conn)
    with pytest.raises(psycopg.errors.UniqueViolation):
        _terms(conn, reviewed_on="2026-12-08")
    db.x(conn, "UPDATE provider_terms SET superseded_on = '2026-12-08' WHERE id = %s", (first,))
    second = _terms(conn, reviewed_on="2026-12-08")
    current = db.q(conn, "SELECT id FROM provider_terms WHERE provider_id = 'gemini' "
                         "AND superseded_on IS NULL")
    assert [row["id"] for row in current] == [second]


def test_a_terms_review_cannot_be_edited_or_deleted(conn, stage) -> None:
    row_id = _terms(conn)
    with pytest.raises(psycopg.errors.RaiseException, match="only superseded_on may change"):
        db.x(conn, "UPDATE provider_terms SET training_terms = 'trains on everything' WHERE id = %s",
             (row_id,))
    with pytest.raises(psycopg.errors.RaiseException, match="cannot be deleted"):
        db.x(conn, "DELETE FROM provider_terms WHERE id = %s", (row_id,))
    db.x(conn, "UPDATE provider_terms SET superseded_on = '2027-01-01' WHERE id = %s", (row_id,))
    with pytest.raises(psycopg.errors.RaiseException, match="cannot be superseded again"):
        db.x(conn, "UPDATE provider_terms SET superseded_on = '2027-02-01' WHERE id = %s", (row_id,))
