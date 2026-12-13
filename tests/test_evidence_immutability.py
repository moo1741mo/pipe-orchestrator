"""Evidence cannot be detached, deleted or grown after a reviewer has read it (D-41).

0005 compared columns with ``<>``, which is NULL rather than true when either side is
NULL, so detaching a result passed. The bundle's foreign key then set the column to NULL
on a delete, and a finding could be inserted into an attached result. Each bypass is a
test here, and each one fails on the 0005 rules.
"""
from __future__ import annotations

import psycopg
import pytest

from pipe import bundles, db, projects, review, runner
from pipe.ids import stable_id


@pytest.fixture()
def attached(conn, store, project, tmp_path):
    """One real run, so the evidence is attached the way the orchestrator attaches it."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    bundle = bundles.current_bundle(conn, stage["id"])
    result = db.q1(conn, "SELECT * FROM gate_result WHERE bundle_id = %s ORDER BY gate_def_id LIMIT 1",
                   (bundle["id"],))
    assert result is not None
    return {"stage": stage, "bundle": bundle, "result": result}


def test_detaching_a_result_from_its_bundle_is_refused(conn, attached):
    """D-41: NEW.bundle_id <> OLD.bundle_id is NULL when the new value is NULL."""
    with pytest.raises(psycopg.errors.RaiseException, match="evidence is immutable"):
        db.x(conn, "UPDATE gate_result SET bundle_id = NULL WHERE id = %s",
             (attached["result"]["id"],))
    assert db.scalar(conn, "SELECT bundle_id FROM gate_result WHERE id = %s",
                     (attached["result"]["id"],)) == attached["bundle"]["id"]


def test_deleting_the_bundle_is_refused_and_the_key_restricts(conn, attached):
    """D-41: ON DELETE SET NULL turned a bundle delete into a silent detach."""
    with pytest.raises(psycopg.errors.RaiseException, match="cannot be deleted"):
        db.x(conn, "DELETE FROM bundle WHERE id = %s", (attached["bundle"]["id"],))
    # the trigger is the first line; the key underneath it is RESTRICT, not SET NULL
    confdeltype = db.scalar(
        conn,
        """
        SELECT c.confdeltype FROM pg_constraint c
          JOIN pg_class t ON t.oid = c.conrelid
          JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = c.conkey[1]
         WHERE t.relname = 'gate_result' AND a.attname = 'bundle_id'
           AND c.contype = 'f'
        """,
    )
    assert confdeltype == "r", confdeltype


def test_inserting_a_finding_into_an_attached_result_is_refused(conn, attached):
    """D-41: evidence must not grow after the reviewer read it."""
    finding_id = stable_id("finding", attached["result"]["id"], "late")
    with pytest.raises(psycopg.errors.RaiseException, match="cannot be added"):
        db.x(
            conn,
            """
            INSERT INTO finding (id, gate_result_id, severity, rule_id, location, message, fingerprint)
            VALUES (%s, %s, 'blocker', 'LATE-1', 'prd.json:9', 'added after the bundle', 'fp-late')
            """,
            (finding_id, attached["result"]["id"]),
        )
    assert db.scalar(conn, "SELECT count(*) FROM finding WHERE id = %s", (finding_id,)) == 0


def test_an_attached_bundles_hash_and_versions_cannot_change(conn, attached):
    with pytest.raises(psycopg.errors.RaiseException, match="cannot change"):
        db.x(conn, "UPDATE bundle SET bundle_hash = 'edited' WHERE id = %s", (attached["bundle"]["id"],))


def test_a_defect_location_is_immutable(conn, store, attached):
    review.record_review(conn, store, attached["stage"], verdict="fail",
                         defects=[{"id": "D1", "severity": "major", "location": "prd.json:3",
                                   "description": "missing role", "required_fix": "add the support role"}])
    with pytest.raises(psycopg.errors.RaiseException, match="finding of record"):
        db.x(conn, "UPDATE defect SET location = 'prd.json:99' WHERE local_id = 'D1'")
    # the columns a repair round writes still move
    db.x(conn, "UPDATE defect SET state = 'claimed_fixed' WHERE local_id = 'D1'")
    assert db.scalar(conn, "SELECT state FROM defect WHERE local_id = 'D1'") == "claimed_fixed"


def test_the_0004_check_constraints_refuse_an_empty_version_and_tree(conn, attached):
    """D-45: the CHECK constraints 0004 added had no test.

    The row is unattached on purpose: on an attached result the immutability trigger fires
    first, so the constraint is only reachable before a bundle takes the row.
    """
    result_id = stable_id("gate_result", attached["result"]["attempt_id"], "unattached")
    db.x(
        conn,
        """
        INSERT INTO gate_result (id, attempt_id, gate_def_id, gate_def_version, status,
                                 raw_output_ref, exit_code, started_at, tool_version,
                                 source_tree_hash)
        VALUES (%s, %s, %s, %s, 'pass', 'store:aa/bb', 0, now(), 'tool/1', 'tree-1')
        """,
        (result_id, attached["result"]["attempt_id"], attached["result"]["gate_def_id"],
         attached["result"]["gate_def_version"]),
    )
    for column in ("tool_version", "source_tree_hash"):
        with pytest.raises(psycopg.errors.CheckViolation):
            db.x(conn, f"UPDATE gate_result SET {column} = '' WHERE id = %s", (result_id,))
