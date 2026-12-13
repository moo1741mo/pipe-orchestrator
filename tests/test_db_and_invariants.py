"""Migrations up and down, and the seven invariants of plan section 2.7.

Each invariant test tries to violate the rule and expects the database or the
orchestrator to refuse.
"""
from __future__ import annotations

import psycopg
import pytest

from pipe import artifacts, attempts, migrate, projects, registry
from pipe.ids import stable_id
from pipe.store import ArtifactStore


def _migration_versions() -> list[str]:
    """Every migration in the directory, in the order the runner applies them."""
    directory = migrate.DEFAULT_MIGRATIONS_DIR
    return sorted(path.name.split("_")[0] for path in directory.glob("*.up.sql"))


def test_migrations_apply_down_and_up_again(conn, dsn):
    assert migrate.status(conn)[0]["state"] == "applied"
    # The list is derived from the directory, not copied into the test: a hand-kept count is the
    # same fact in two places, and every migration moves it.
    assert migrate.down(conn, steps=len(_migration_versions())) == list(reversed(_migration_versions()))
    assert all(row["state"] == "pending" for row in migrate.status(conn))
    assert migrate.up(conn) == _migration_versions()
    tables = {row["tablename"] for row in conn.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall()}
    assert {"project", "stage", "attempt", "artifact_version", "bundle", "gate_result",
            "finding", "review", "approval", "event_log", "provider_terms",
            "routing_decision"} <= tables


def test_migration_checksum_is_enforced(conn, tmp_path):
    source = migrate.DEFAULT_MIGRATIONS_DIR
    copy = tmp_path / "migrations"
    copy.mkdir()
    for path in source.glob("*.sql"):
        (copy / path.name).write_text(path.read_text())
    migrate.down(conn, steps=1)
    migrate.up(conn, migrations_dir=copy)
    (copy / "0001_init.up.sql").write_text((copy / "0001_init.up.sql").read_text() + "\n-- edited\n")
    with pytest.raises(RuntimeError, match="changed after it was applied"):
        migrate.up(conn, migrations_dir=copy)


def _insert_attempt(conn, stage_id: str, *, kind: str = "author", provider: str = "local-stub",
                    model: str = "stub-author-v1", outer_round: int = 1) -> str:
    attempt_id = stable_id("test-attempt", stage_id, kind, provider, model, outer_round)
    conn.execute(
        """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id, model_id,
                             prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES (%s, %s, %s, 0, %s, 'T1', %s, %s, 'p', 'i', %s, 'ok')
        """,
        (attempt_id, stage_id, outer_round, kind, provider, model, attempt_id),
    )
    return attempt_id


def test_invariant_1_attempt_may_not_use_a_provider_outside_the_data_class(seeded, project):
    secret = projects.create_project(
        seeded, name="confidential-one", data_class="confidential",
        frontend_pack_id="frontend-react", backend_pack_id="backend-node",
    )
    stage = projects.stage_row(seeded, secret["id"], "requirements")
    with pytest.raises(psycopg.errors.RaiseException, match="data boundary violation"):
        _insert_attempt(seeded, stage["id"])


def test_invariant_1_allows_a_provider_cleared_for_the_class(seeded, project):
    stage = projects.stage_row(seeded, project["id"], "requirements")
    _insert_attempt(seeded, stage["id"])  # synthetic + local-stub: allowed
    assert seeded.execute("SELECT count(*) AS n FROM attempt").fetchone()["n"] == 1


def test_invariant_2_approval_must_reference_the_current_bundle(conn, store, project, tmp_path):
    from pipe import bundles, review, runner

    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path / "b"),
                     replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_review(conn, store, stage, verdict="pass", defects=[])
    stage = projects.stage_row(conn, project["id"], "requirements")
    assert stage["state"] == "awaiting_approval"

    other_bundle = stable_id("bundle", stage["id"], 99, "not-the-current-one")
    with pytest.raises(psycopg.errors.RaiseException, match="current bundle"):
        conn.execute(
            """
            INSERT INTO approval (id, stage_id, bundle_id, approver, role, decision, evidence_ref)
            VALUES (%s, %s, %s, 'client', 'client', 'approve', 'paper')
            """,
            (stable_id("approval-test", stage["id"]), stage["id"], other_bundle),
        )

    current = bundles.current_bundle(conn, stage["id"])
    assert current is not None
    with pytest.raises(review.ApprovalRefused, match="not the current bundle"):
        review.record_approval(conn, stage, store, approver="client", role="client",
                               evidence_ref="paper", bundle_hash="0" * 64)


def test_invariant_3_critic_family_must_differ_from_the_author(seeded, project):
    stage = projects.stage_row(seeded, project["id"], "requirements")
    _insert_attempt(seeded, stage["id"], kind="author")
    seeded.execute(
        """
        INSERT INTO model_registry (id, tier, provider_id, model_id, family, enabled,
                                    terms_reference, terms_source, terms_checked_on)
        VALUES ('stub-author-copy', 'T1', 'local-stub', 'stub-author-copy', 'stub-author', true,
                'no terms to read: this test row sits on a local slot', 'local://test/no-terms', '2026-12-05')
        """
    )
    with pytest.raises(psycopg.errors.RaiseException, match="critic family"):
        _insert_attempt(seeded, stage["id"], kind="critic", model="stub-author-copy")
    _insert_attempt(seeded, stage["id"], kind="critic", provider="local-stub-critic",
                    model="stub-critic-v1")


def test_invariant_4_gate_result_records_the_gate_definition_version(conn, project):
    stage = projects.stage_row(conn, project["id"], "requirements")
    attempt_id = _insert_attempt(conn, stage["id"])
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        conn.execute(
            """
            INSERT INTO gate_result (id, attempt_id, gate_def_id, gate_def_version, status, raw_output_ref,
                                     exit_code, started_at, tool_version, source_tree_hash)
            VALUES (%s, %s, 'G1-01', 7, 'pass', 'store:xx', 0, now(), 'test', 'tree')
            """,
            (stable_id("gr-test"), attempt_id),
        )


def test_invariant_5_artifact_versions_are_immutable(conn, store, project):
    stage = projects.stage_row(conn, project["id"], "requirements")
    attempt_id = _insert_attempt(conn, stage["id"])
    version = artifacts.create_version(conn, store, project_id=project["id"],
                                       logical_name="requirements/prd.json", content="{}\n",
                                       attempt_id=attempt_id)
    with pytest.raises(psycopg.errors.RaiseException, match="immutable"):
        conn.execute("UPDATE artifact_version SET content_hash = 'deadbeef' WHERE id = %s",
                     (version["id"],))
    with pytest.raises(psycopg.errors.RaiseException, match="never deleted"):
        conn.execute("DELETE FROM artifact_version WHERE id = %s", (version["id"],))
    conn.execute("UPDATE artifact_version SET status = 'approved' WHERE id = %s", (version["id"],))
    assert conn.execute("SELECT status FROM artifact_version WHERE id = %s",
                        (version["id"],)).fetchone()["status"] == "approved"


def test_invariant_6_protected_paths_fail_the_attempt_before_gates(conn, store, project, monkeypatch):
    from pipe import runner
    from pipe.stubs import StubAgents

    stub = StubAgents()
    original = stub.author_output

    def tampered(stage_key: str):
        output = original(stage_key)
        output["files"].append({"path": ".github/workflows/ci.yml", "content": "on: push\n"})
        return output

    monkeypatch.setattr(stub, "author_output", tampered)
    with pytest.raises(runner.RunRefused, match="before gates"):
        runner.run_stage(conn, store, project["name"], "requirements", stubs=stub, replay_gates_for_test=True)
    attempt = conn.execute("SELECT * FROM attempt").fetchone()
    assert attempt["status"] == "invalid_output"
    assert attempt["error_class"] == "protected_path"
    assert conn.execute("SELECT count(*) AS n FROM gate_result").fetchone()["n"] == 0
    # the runner does not invent the failure: it goes through failures.apply, so the attempt keeps
    # its classification, the repair budget is consumed on the row, and the stage keeps a
    # disposition without being moved to a terminal state (R7-1)
    stage = projects.stage_row(conn, project["id"], "requirements")
    assert "protected path" in (stage["waiting_reason"] or "")
    assert stage["inner_repairs_used"] == 1
    assert stage["state"] != "failed"


def test_invariant_7_data_class_never_changes(seeded, project):
    with pytest.raises(psycopg.errors.RaiseException, match="immutable"):
        seeded.execute("UPDATE project SET data_class = 'public' WHERE id = %s", (project["id"],))


def test_project_creation_refuses_a_coming_soon_pack(seeded):
    with pytest.raises(projects.ProjectError, match="not available"):
        projects.create_project(seeded, name="vue-project", data_class="synthetic",
                                frontend_pack_id="frontend-vue", backend_pack_id="backend-node")


def test_project_creation_refuses_an_uncertified_pair(seeded):
    seeded.execute("DELETE FROM pack_pair")
    with pytest.raises(projects.ProjectError, match="not certified"):
        projects.create_project(seeded, name="uncertified", data_class="synthetic",
                                frontend_pack_id="frontend-react", backend_pack_id="backend-node")


def test_attempt_idempotency_key_is_unique(conn, project):
    stage = projects.stage_row(conn, project["id"], "requirements")
    pin = registry.model_pin(conn, "requirements", "author")
    assert pin is not None
    first, created = attempts.get_or_create(conn, stage=stage, kind="author", inner_index=0, pin=pin,
                                            prompt_hash="h", input_bundle_hash="b", input_version_ids=[])
    second, created_again = attempts.get_or_create(conn, stage=stage, kind="author", inner_index=0,
                                                   pin=pin, prompt_hash="h", input_bundle_hash="b",
                                                   input_version_ids=[])
    assert created is True and created_again is False
    assert first["id"] == second["id"]
    assert conn.execute("SELECT count(*) AS n FROM attempt").fetchone()["n"] == 1


def test_artifact_store_is_content_addressed(tmp_path) -> None:
    store = ArtifactStore(tmp_path / "s")
    digest_one, ref_one = store.put("hello\n")
    digest_two, ref_two = store.put("hello\r\n")
    assert digest_one == digest_two and ref_one == ref_two
    assert store.get(ref_one) == "hello\n"


def test_invariant_1_an_attempt_cannot_move_to_another_project(seeded, project):
    """D-23: the trigger also fires on stage_id, so an attempt cannot be walked into a
    project with a different data class."""
    other = projects.create_project(seeded, name="other-synthetic", data_class="synthetic",
                                    frontend_pack_id="frontend-react", backend_pack_id="backend-node")
    secret = projects.create_project(seeded, name="confidential-two", data_class="confidential",
                                     frontend_pack_id="frontend-react", backend_pack_id="backend-node")
    stage = projects.stage_row(seeded, project["id"], "requirements")
    attempt_id = _insert_attempt(seeded, stage["id"])
    for target in (projects.stage_row(seeded, other["id"], "requirements"),
                   projects.stage_row(seeded, secret["id"], "requirements")):
        with pytest.raises(psycopg.errors.RaiseException, match="stage_id is immutable"):
            seeded.execute("UPDATE attempt SET stage_id = %s WHERE id = %s", (target["id"], attempt_id))


def test_gate_def_rows_are_immutable(conn, project):
    """D-21: a definition change is a new version, never a rewrite at the same version."""
    # The seeded version is read from the catalogue rather than written into the test: a hardcoded
    # version silently stopped testing anything the moment the catalogue moved G1-01 to v2, because
    # an UPDATE matching no row raises nothing.
    seeded = conn.execute("SELECT max(version) AS v FROM gate_def WHERE id = 'G1-01'").fetchone()["v"]
    assert seeded >= 1
    with pytest.raises(psycopg.errors.RaiseException, match="immutable"):
        conn.execute("UPDATE gate_def SET blocking = false WHERE id = 'G1-01' AND version = %s", (seeded,))
    with pytest.raises(psycopg.errors.RaiseException, match="immutable"):
        conn.execute("DELETE FROM gate_def WHERE id = 'G1-01' AND version = %s", (seeded,))
    conn.execute(
        """
        INSERT INTO gate_def (id, version, stage_key, name, command, parser, blocking, version_reason)
        VALUES ('G1-01', %s, 'requirements', 'requirements completeness', 'pipe-gate G1-01 --stage requirements',
                'json', true, 'v3: added the deletion-story rule')
        """,
        (seeded + 1,),
    )
    assert conn.execute("SELECT count(*) AS n FROM gate_def WHERE id = 'G1-01'").fetchone()["n"] == 2


@pytest.mark.parametrize("table", ["event_log", "artifact_version", "review", "defect"])
def test_truncate_is_refused_on_the_history_tables(conn, table):
    """D-24 and gate gap GG-07: row triggers do not see TRUNCATE."""
    # A plain TRUNCATE is refused before any trigger runs, because other tables
    # reference these ones. The CASCADE form is what reaches the trigger, and that is
    # the statement the trigger exists for.
    with pytest.raises(psycopg.Error) as refused:
        conn.execute(f"TRUNCATE {table}")
    assert isinstance(refused.value, (psycopg.errors.RaiseException,
                                      psycopg.errors.FeatureNotSupported))
    with pytest.raises(psycopg.errors.RaiseException, match="TRUNCATE is not allowed"):
        conn.execute(f"TRUNCATE {table} CASCADE")


def test_a_tampered_down_file_is_refused(conn, tmp_path):
    """D-24: round 3 only tested tampering with the up file."""
    source = migrate.DEFAULT_MIGRATIONS_DIR
    copy = tmp_path / "migrations"
    copy.mkdir()
    for path in source.glob("*.sql"):
        (copy / path.name).write_text(path.read_text())
    latest = migrate.discover(copy)[-1].version
    assert migrate.down(conn, migrations_dir=copy, steps=1) == [latest]
    (copy / "0001_init.down.sql").write_text(
        (copy / "0001_init.down.sql").read_text() + "\n-- edited after it was applied\n")
    with pytest.raises(RuntimeError, match="down file changed after it was applied"):
        migrate.down(conn, migrations_dir=copy, steps=len(migrate.discover(copy)))


def test_the_schema_is_identical_after_down_and_up(dsn):
    """Gate gap: pg_dump --schema-only equality, run as the gate runs it."""
    import subprocess
    import sys

    done = subprocess.run([sys.executable, "scripts/schema_roundtrip.py", "--dsn", dsn],
                          capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-2000:]
    assert "PASS: the schema after down and up is identical" in done.stdout
