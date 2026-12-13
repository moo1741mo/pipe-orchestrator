"""An automated reviewer approves only against a stored verdict for this bundle.

The role exists so an automated check is not recorded under a human role, which is how a general
instruction once became a client approval on record. The rule: an approval in this role cites the
sha256 of a verdict artifact that is on record for the same bundle, from the same reviewer, and
that says pass. A matching hash alone is not provenance; the row is what says who recorded it and
what it said.
"""
from __future__ import annotations

from pathlib import Path

import psycopg
import pytest

from pipe import db, policy, projects, review, runner


def _awaiting_automated(conn, store, project, tmp_path: Path):
    policy.set_stage_limits(conn, "requirements", needs_approval=True,
                            approval_role=review.AUTOMATED_REVIEWER, max_inner_repairs=3,
                            max_outer_rounds=3, owner="owner-for-test",
                            reason="the automated reviewer covers this stage in this test")
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_review(conn, store, stage, verdict="pass", defects=[])
    stage = projects.stage_row(conn, project["id"], "requirements")
    assert stage["state"] == "awaiting_approval"
    assert stage["approval_role"] == review.AUTOMATED_REVIEWER
    return stage


def test_an_automated_approval_without_a_verdict_artifact_is_refused(
        conn: psycopg.Connection, store, project, tmp_path: Path) -> None:
    stage = _awaiting_automated(conn, store, project, tmp_path)
    with pytest.raises(review.ApprovalRefused) as refused:
        review.record_approval(conn, stage, store, approver="critic", role=review.AUTOMATED_REVIEWER,
                               evidence_ref="looks fine to me")
    assert "sha256 of its verdict artifact" in str(refused.value)


def test_an_automated_approval_cites_a_stored_passing_verdict(
        conn: psycopg.Connection, store, project, tmp_path: Path) -> None:
    stage = _awaiting_automated(conn, store, project, tmp_path)
    verdict = review.record_verdict(conn, store, stage, reviewer="critic", verdict="pass",
                                    content="VERDICT pass: the prd answers every checklist item.\n")
    outcome = review.record_approval(conn, stage, store, approver="critic",
                                     role=review.AUTOMATED_REVIEWER,
                                     evidence_ref=verdict["artifact_hash"])
    assert outcome["state"] == "approved"


def test_a_failing_verdict_cannot_be_turned_into_an_approval(
        conn: psycopg.Connection, store, project, tmp_path: Path) -> None:
    stage = _awaiting_automated(conn, store, project, tmp_path)
    verdict = review.record_verdict(conn, store, stage, reviewer="critic", verdict="fail",
                                    content="VERDICT fail: the matrix is missing a role.\n")
    with pytest.raises(review.ApprovalRefused) as refused:
        review.record_approval(conn, stage, store, approver="critic",
                               role=review.AUTOMATED_REVIEWER,
                               evidence_ref=verdict["artifact_hash"])
    assert "is fail, not pass" in str(refused.value)


def test_a_verdict_for_another_reviewer_or_another_bundle_does_not_carry(
        conn: psycopg.Connection, store, project, tmp_path: Path) -> None:
    stage = _awaiting_automated(conn, store, project, tmp_path)
    verdict = review.record_verdict(conn, store, stage, reviewer="critic", verdict="pass",
                                    content="VERDICT pass\n")
    with pytest.raises(review.ApprovalRefused):
        review.record_approval(conn, stage, store, approver="someone-else",
                               role=review.AUTOMATED_REVIEWER,
                               evidence_ref=verdict["artifact_hash"])
    with pytest.raises(review.ApprovalRefused):
        review.record_approval(conn, stage, store, approver="critic",
                               role=review.AUTOMATED_REVIEWER,
                               evidence_ref="0" * 64)


def test_a_recorded_verdict_cannot_be_edited_or_deleted(
        conn: psycopg.Connection, store, project, tmp_path: Path) -> None:
    """The table is append-only by trigger, not by the down file's refusal.

    A down migration that refuses to run says nothing about an UPDATE or a DELETE against the table
    itself, so this checks the table: a verdict an approval cited must not change under it.
    """
    stage = _awaiting_automated(conn, store, project, tmp_path)
    verdict = review.record_verdict(conn, store, stage, reviewer="critic", verdict="fail",
                                    content="VERDICT fail\n")
    with pytest.raises(psycopg.errors.RaiseException):
        db.x(conn, "UPDATE reviewer_verdict SET verdict = 'pass' WHERE id = %s", (verdict["verdict_id"],))
    with pytest.raises(psycopg.errors.RaiseException):
        db.x(conn, "DELETE FROM reviewer_verdict WHERE id = %s", (verdict["verdict_id"],))
    row = db.q1(conn, "SELECT verdict FROM reviewer_verdict WHERE id = %s", (verdict["verdict_id"],))
    assert row["verdict"] == "fail"
