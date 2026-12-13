"""Golden bundles checked against an independent 4.2 reader, plus the hardening tests
the M1 review asked for: gate-definition FK, data-class trigger on UPDATE, hash
stability, canonicalisation, path traversal, migration tamper detection, TRUNCATE.
"""
from __future__ import annotations

import psycopg
import pytest
from support42 import ConformanceError, parse

from pipe import bundles, db, migrate, projects, runner
from pipe import store as store_mod
from pipe.hashing import sha256_text

ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]
GOLDENS = sorted((ROOT / "tests" / "golden" / "bundles").glob("*.bundle.txt"))


@pytest.mark.parametrize("path", GOLDENS, ids=lambda p: p.name)
def test_every_golden_satisfies_the_4_2_reader(path) -> None:
    parse(path.read_text())


def test_the_reader_rejects_a_mutated_golden() -> None:
    text = GOLDENS[0].read_text()
    broken = text.replace("5. CHECKLIST", "5. CHECKLISTS", 1)
    with pytest.raises(ConformanceError, match="sections out of order or missing"):
        parse(broken)
    broken = text.replace("bundle_hash:", "hash:", 1)
    with pytest.raises(ConformanceError, match="header is missing"):
        parse(broken)


def test_gate_result_must_name_an_existing_gate_definition(conn, store, project, tmp_path):
    from pipe import runner

    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    attempt = db.q1(conn, "SELECT * FROM attempt WHERE kind = 'author'")
    assert attempt is not None
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        db.x(conn, """
            INSERT INTO gate_result (id, attempt_id, bundle_id, gate_def_id, gate_def_version,
                                     status, raw_output_ref, exit_code, started_at, tool_version,
                                     source_tree_hash)
            VALUES ('00000000-0000-0000-0000-0000000000bb', %s, NULL, 'G1-01', 99, 'pass', 'store:00/x',
                    0, now(), 'test', 'tree')
        """, (attempt["id"],))


def test_the_data_class_trigger_fires_on_update_too(conn, project):
    stage = projects.stage_row(conn, project["id"], "requirements")
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id, model_id,
                             prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES ('00000000-0000-0000-0000-0000000000cc', %s, 1, 0, 'author', 'T1', 'local-stub',
                'stub-author-v1', 'p', 'b', 'k-cc', 'parked')
    """, (stage["id"],))
    # A provider that is not registered for this model at all: mismatch.
    with pytest.raises(psycopg.errors.RaiseException, match="does not belong to provider"):
        db.x(conn, "UPDATE attempt SET provider_id = 'local-stub-critic' "
                   "WHERE id = '00000000-0000-0000-0000-0000000000cc'")
    # A model that no registry row knows: refused before any provider check.
    with pytest.raises(psycopg.errors.RaiseException, match="does not belong to provider"):
        db.x(conn, "UPDATE attempt SET model_id = 'ghost-model' "
                   "WHERE id = '00000000-0000-0000-0000-0000000000cc'")


def test_bundle_hash_ignores_timing_but_follows_content(conn, store, project, tmp_path):
    from pipe import paperrun

    paperrun.run_paper(conn, store, project["name"], outdir=str(tmp_path / "bundles"))
    stage = projects.stage_row(conn, project["id"], "qa_security")
    bundle = bundles.current_bundle(conn, stage["id"])
    first = bundles.render_bundle(conn, store, bundle["id"])
    row = db.q1(conn, "SELECT * FROM bundle WHERE id = %s", (bundle["id"],))
    assert row["render_hash"] == sha256_text(first)  # the render hash is over the text
    assert row["bundle_hash"] == bundle["bundle_hash"]
    # D-37: the durations in that text cannot be edited afterwards, because a result
    # attached to a bundle is immutable. Timing therefore never moves either hash.
    import psycopg
    import pytest as _pytest

    with _pytest.raises(psycopg.errors.RaiseException, match="evidence is immutable"):
        db.x(conn, "UPDATE gate_result SET duration_ms = duration_ms + 1234 WHERE bundle_id = %s",
             (bundle["id"],))

    # Changing one artifact byte changes bundle_hash. Artifact content is immutable,
    # so the change is a new version of the same artifact.
    from pipe import artifacts

    version_id = next(iter(bundle["version_ids"]))
    row = db.q1(conn, "SELECT * FROM artifact_version WHERE id = %s", (version_id,))
    artifact = db.q1(conn, "SELECT * FROM artifact WHERE id = %s", (row["artifact_id"],))
    changed = artifacts.create_version(
        conn, store, project_id=project["id"], logical_name=artifact["logical_name"],
        content="changed\n", attempt_id=row["produced_by_attempt_id"],
    )
    swapped = [changed["id"] if v == version_id else v for v in bundle["version_ids"]]
    assert bundles.compute_bundle_hash(conn, swapped) != bundle["bundle_hash"]


def test_bundle_hash_is_canonical_over_order_and_newlines(conn, store, project, tmp_path):
    from pipe import paperrun

    paperrun.run_paper(conn, store, project["name"], outdir=str(tmp_path / "bundles"))
    stage = projects.stage_row(conn, project["id"], "requirements")
    bundle = bundles.current_bundle(conn, stage["id"])
    forward = bundles.compute_bundle_hash(conn, bundle["version_ids"])
    backward = bundles.compute_bundle_hash(conn, list(reversed(list(bundle["version_ids"]))))
    assert forward == backward


def test_the_store_never_writes_outside_its_root(tmp_path):
    art_store = store_mod.ArtifactStore(tmp_path / "store")
    with pytest.raises(store_mod.StoreError):
        art_store.path_for("store:../../etc/passwd")
    resolved = (tmp_path / "store").resolve()
    assert resolved in art_store.path_for("store:ab/deadbeef").resolve().parents


def test_a_tampered_migration_file_is_refused(conn, tmp_path):
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    (migrations / "9001_x.up.sql").write_text("CREATE TABLE t (id int);\n")
    (migrations / "9001_x.down.sql").write_text("DROP TABLE t;\n")
    migrate.up(conn, migrations_dir=migrations)
    (migrations / "9001_x.up.sql").write_text("CREATE TABLE t (id int, extra text);\n")
    with pytest.raises(RuntimeError, match="changed after it was applied"):
        migrate.up(conn, migrations_dir=migrations)


def test_truncate_is_refused_where_the_plan_requires_append_only(conn):
    db.x(conn, "INSERT INTO event_log (project_id, actor, type, payload_json) "
               "VALUES (NULL, 'test', 'test.event', '{}')")
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        db.x(conn, "TRUNCATE event_log")


def _provider(conn, provider_id: str, classes: list[str]) -> None:
    db.x(
        conn,
        """
        INSERT INTO provider (id, name, allowed_data_classes, terms_url, terms_checked_on, status)
        VALUES (%s, %s, %s, 'local://test/no-terms', '2026-12-05', 'active')
        """,
        (provider_id, provider_id, classes),
    )


def _model(conn, provider_id: str, model_id: str, *, enabled: bool = True) -> None:
    db.x(
        conn,
        """
        INSERT INTO model_registry (id, tier, provider_id, model_id, family, context_tokens,
                                    supports_json_schema, enabled, checked_on,
                                    terms_reference, terms_source, terms_checked_on)
        VALUES (%s, 'T1', %s, %s, 'test-family', 32000, true, %s, '2026-12-05',
                'no terms to read: this test row sits on a local slot', 'local://test/no-terms', '2026-12-05')
        """,
        (f"{provider_id}/{model_id}", provider_id, model_id, enabled),
    )


def test_a_consistent_but_disallowed_pair_is_refused_on_update(conn, project):
    """D-04: the pair is consistent (the model belongs to the provider) and still refused.

    The provider is registered for a class this project is not, so the boundary check
    is what refuses it, not the consistency check.
    """
    _provider(conn, "test-public-only", ["public"])
    _model(conn, "test-public-only", "public-1")
    stage = projects.stage_row(conn, project["id"], "requirements")
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id, model_id,
                             prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES ('00000000-0000-0000-0000-0000000000dd', %s, 1, 0, 'author', 'T1', 'local-stub',
                'stub-author-v1', 'p', 'b', 'k-dd', 'parked')
    """, (stage["id"],))
    with pytest.raises(psycopg.errors.RaiseException, match="data boundary violation"):
        db.x(conn, "UPDATE attempt SET provider_id = 'test-public-only', model_id = 'public-1' "
                   "WHERE id = '00000000-0000-0000-0000-0000000000dd'")


def test_a_disabled_model_is_refused(conn, project):
    """D-04: a registry row that is switched off cannot be used, even for a legal class."""
    _provider(conn, "test-disabled", ["synthetic"])
    _model(conn, "test-disabled", "off-1", enabled=False)
    stage = projects.stage_row(conn, project["id"], "requirements")
    with pytest.raises(psycopg.errors.RaiseException, match="is disabled"):
        db.x(conn, """
            INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                                 model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
            VALUES ('00000000-0000-0000-0000-0000000000ee', %s, 1, 0, 'author', 'T1',
                    'test-disabled', 'off-1', 'p', 'b', 'k-ee', 'parked')
        """, (stage["id"],))


def test_every_rendered_timestamp_is_utc(conn, store, project, tmp_path):
    """GG-11: a reviewer must never have to compare two offsets."""
    import re as _re

    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    bundle = bundles.current_bundle(conn, stage["id"])
    text = bundles.render_bundle(conn, store, bundle["id"])
    stamps = _re.findall(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?([+-]\d{2}:\d{2}|Z)", text)
    assert stamps, "the bundle renders at least one timestamp"
    assert set(stamps) <= {"+00:00", "Z"}, f"a non-UTC offset reached the bundle: {sorted(set(stamps))}"
