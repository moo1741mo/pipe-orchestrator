"""D-28: 0004 must apply to a database that already has rows, and revert from one.

Round 4's 0004 set NOT NULL on columns it had just added, so it could only run on an
empty gate_result table, and its down file set review.bundle_id NOT NULL, which fails on
this project's own reviews (they carry no bundle). Both are tested here on a database
populated at 0003, which is the state a real deployment would be in.
"""
from __future__ import annotations

import psycopg
import pytest
from psycopg.rows import dict_row

from pipe import db, migrate
from pipe.ids import stable_id

PROJECT = stable_id("project", "populated")


def _populate_at_0003(conn) -> None:
    """A project, an attempt and a gate result, exactly as 0003 would hold them."""
    db.x(conn, "INSERT INTO stage_def (key, ord, tier, gate_set, needs_approval, max_inner_repairs, "
               "max_outer_rounds, approval_role, title) "
               "VALUES ('requirements', 1, 'T1', 'G1', true, 3, 3, 'client', 'Requirements')")
    db.x(conn, "INSERT INTO project (id, name, data_class, pipeline_version) "
               "VALUES (%s, 'populated', 'synthetic', 'm1')", (PROJECT,))
    stage_id = stable_id("stage", PROJECT, "requirements")
    db.x(conn, "INSERT INTO stage (id, project_id, stage_key, state) VALUES (%s, %s, 'requirements', 'gating')",
         (stage_id, PROJECT))
    db.x(conn, "INSERT INTO provider (id, name, allowed_data_classes, terms_url, status) "
               "VALUES ('local-stub', 'Local stub', '{synthetic}', 'https://example.invalid', 'active')")
    db.x(conn, "INSERT INTO model_registry (id, tier, provider_id, model_id, family, enabled) "
               "VALUES ('local-stub', 'T1', 'local-stub', 'local-stub', 'local', true)")
    db.x(conn, "INSERT INTO gate_def (id, version, stage_key, name, command, parser, blocking) "
               "VALUES ('G1-01', 1, 'requirements', 'PRD schema', 'true', 'json', true)")
    attempt_id = stable_id("attempt", PROJECT, "1")
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id, model_id,
                             prompt_hash, input_bundle_hash, status, idempotency_key)
        VALUES (%s, %s, 1, 0, 'author', 'T1', 'local-stub', 'local-stub', 'p', 'b', 'ok', 'k1')
        """, (attempt_id, stage_id))
    db.x(conn, """
        INSERT INTO gate_result (id, attempt_id, gate_def_id, gate_def_version, status, raw_output_ref)
        VALUES (%s, %s, 'G1-01', 1, 'pass', 'store:aa/bb')
        """, (stable_id("gate_result", attempt_id, "G1-01", 1), attempt_id))
    bundle_id = stable_id("bundle", stage_id, 1, "hash")
    db.x(conn, "INSERT INTO bundle (id, stage_id, version_ids, bundle_hash) VALUES (%s, %s, '{}', 'hash')",
         (bundle_id, stage_id))
    review_id = stable_id("review", stage_id, 1)
    db.x(conn, "INSERT INTO review (id, stage_id, outer_round, reviewer, bundle_id, verdict) "
               "VALUES (%s, %s, 1, 'claude', %s, 'fail')", (review_id, stage_id, bundle_id))
    db.x(conn, "INSERT INTO defect (id, review_id, local_id, severity, location, description, required_fix) "
               "VALUES (%s, %s, 'D-01', 'major', 'x', 'a defect', 'fix it')",
         (stable_id("defect", review_id, "D-01"), review_id))


def test_0004_applies_to_a_populated_database_and_reverts(dsn):
    with psycopg.connect(dsn, row_factory=dict_row, autocommit=True) as conn:
        db.configure(conn)
        assert migrate.up(conn, steps=3) == ["0001", "0002", "0003"]
        _populate_at_0003(conn)

        assert migrate.up(conn) == [
            "0004", "0005", "0006", "0007", "0008", "0009",
            "0010", "0011", "0012", "0013", "0014", "0015", "0016", "0017", "0018", "0019",
            "0020", "0021", "0022", "0023", "0024", "0025"]
        row = db.q1(conn, "SELECT * FROM gate_result")
        assert row["exit_code"] == 0, "the existing pass row is backfilled from its status"
        assert row["started_at"] == row["run_at"]
        assert row["tool_version"].startswith("backfilled-by-0004")
        assert row["source_tree_hash"].startswith("backfilled-by-0004")
        review = db.q1(conn, "SELECT * FROM review")
        assert review["evidence_ref"] == f"bundle:{review['bundle_id']}"

        attempt = db.q1(conn, "SELECT id FROM attempt")
        with pytest.raises(psycopg.errors.NotNullViolation):
            db.x(conn, "INSERT INTO gate_result (id, attempt_id, gate_def_id, gate_def_version, status, "
                       "raw_output_ref) VALUES (gen_random_uuid(), %s, 'G1-01', 1, 'pass', 'store:cc/dd')",
                 (attempt["id"],))

        assert migrate.down(conn, steps=22) == [
            "0025", "0024", "0023", "0022", "0021", "0020", "0019", "0018", "0017", "0016", "0015", "0014", "0013",
            "0012", "0011", "0010", "0009", "0008", "0007", "0006", "0005", "0004"]
        columns = {r["column_name"] for r in conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'gate_result'").fetchall()}
        assert "exit_code" not in columns and "source_tree_hash" not in columns

        assert migrate.up(conn) == [
            "0004", "0005", "0006", "0007", "0008", "0009",
            "0010", "0011", "0012", "0013", "0014", "0015", "0016", "0017", "0018", "0019",
            "0020", "0021", "0022", "0023", "0024", "0025"]
        assert db.scalar(conn, "SELECT exit_code FROM gate_result") == 0
        assert db.scalar(conn, "SELECT count(*) FROM review") == 1


def test_the_down_file_refuses_instead_of_failing_on_a_bundleless_review(dsn):
    with psycopg.connect(dsn, row_factory=dict_row, autocommit=True) as conn:
        db.configure(conn)
        migrate.up(conn, steps=3)
        _populate_at_0003(conn)
        migrate.up(conn)
        stage_id = stable_id("stage", PROJECT, "requirements")
        db.x(conn, "INSERT INTO review (id, stage_id, outer_round, reviewer, bundle_id, verdict, evidence_ref) "
                   "VALUES (%s, %s, 2, 'claude', NULL, 'escalate', 'docs/reference/verdict.txt')",
             (stable_id("review", stage_id, 2), stage_id))
        # 0006 and 0005 revert first; 0004 is the file that must refuse.
        assert migrate.down(conn, steps=21) == [
            "0025", "0024", "0023", "0022", "0021", "0020", "0019", "0018", "0017", "0016", "0015", "0014", "0013",
            "0012", "0011", "0010", "0009", "0008", "0007", "0006", "0005"]
        with pytest.raises(psycopg.errors.RaiseException, match="down refused"):
            migrate.down(conn, steps=1)
