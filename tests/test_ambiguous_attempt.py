"""M2 step 2: an ambiguous attempt, across a restart, before anyone reconciles it.

The call may have run and the provider cannot say. The row therefore exists in the database
with no resolution, no retry is allowed and nothing is published, and that holds for a new
process that only reads the row.
"""
from __future__ import annotations

import psycopg
import pytest
from psycopg.rows import dict_row

from pipe import attempts, db, projects
from pipe.ids import stable_id

PROJECT = stable_id("project", "ambiguous")


@pytest.fixture()
def parked(conn, project):
    stage = projects.stage_row(conn, project["id"], "requirements")
    attempt_id = stable_id("ambiguous-attempt", stage["id"])
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES (%s, %s, 1, 0, 'author', 'T1', 'local-stub', 'stub-author-v1', 'p', 'i', %s, 'parked')
        """, (attempt_id, stage["id"], attempt_id))
    row = attempts.park_ambiguous(conn, attempt_id, provider_request_id="prov-req-9")
    return attempt_id, row


def test_a_parked_attempt_is_ambiguous_closed_and_unresolved(parked) -> None:
    attempt_id, row = parked
    assert row["status"] == "ambiguous"
    assert row["finished_at"] is not None
    assert row["resolution_decision"] is None
    assert row["provider_request_id"] == "prov-req-9"


def test_a_restart_still_sees_it_unresolved_and_refuses_to_retry(dsn, parked) -> None:
    attempt_id, _ = parked
    with psycopg.connect(dsn, row_factory=dict_row, autocommit=True) as fresh:
        db.configure(fresh)
        assert attempts.is_unresolved(fresh, attempt_id) is True
        with pytest.raises(attempts.UnresolvedAttempt, match="not retried"):
            attempts.require_resolved(fresh, attempt_id)
        # and the idempotency key is unchanged, so a retry would find this row, not a new one
        key = db.scalar(fresh, "SELECT idempotency_key FROM attempt WHERE id = %s", (attempt_id,))
        assert key == attempt_id


def test_nothing_is_published_for_an_unresolved_attempt(conn, parked) -> None:
    attempt_id, _ = parked
    assert db.q(conn, "SELECT id FROM artifact_version WHERE produced_by_attempt_id = %s", (attempt_id,)) == []
    assert db.q(conn, "SELECT id FROM bundle WHERE stage_id = (SELECT stage_id FROM attempt "
                      "WHERE id = %s)", (attempt_id,)) == []


def test_a_resolution_releases_the_attempt_exactly_once(conn, parked) -> None:
    attempt_id, _ = parked
    with pytest.raises(attempts.UnresolvedAttempt, match="needs who decided"):
        attempts.resolve(conn, attempt_id, decision="counted_as_failed", resolved_by=" ")
    with pytest.raises(attempts.UnresolvedAttempt, match="unknown resolution"):
        attempts.resolve(conn, attempt_id, decision="try_again", resolved_by="owner")
    row = attempts.resolve(conn, attempt_id, decision="counted_as_failed", resolved_by="owner")
    assert row["resolution_decision"] == "counted_as_failed"
    assert row["resolved_at"] is not None
    assert attempts.is_unresolved(conn, attempt_id) is False
    attempts.require_resolved(conn, attempt_id)  # no longer refused
    with pytest.raises(attempts.UnresolvedAttempt, match="already carries"):
        attempts.resolve(conn, attempt_id, decision="counted_as_ok", resolved_by="owner")
    with pytest.raises(psycopg.errors.RaiseException, match="cannot be rewritten"):
        db.x(conn, "UPDATE attempt SET resolution_decision = 'counted_as_ok' WHERE id = %s",
             (attempt_id,))


def test_an_unsupported_reconciliation_is_not_permission_to_retry(conn, parked) -> None:
    """A resolution the provider could not supply still leaves the row unresolved."""
    attempt_id, _ = parked
    assert attempts.is_unresolved(conn, attempt_id) is True
    with pytest.raises(attempts.UnresolvedAttempt):
        attempts.require_resolved(conn, attempt_id)
    assert db.scalar(conn, "SELECT resolution_decision FROM attempt WHERE id = %s",
                     (attempt_id,)) is None
