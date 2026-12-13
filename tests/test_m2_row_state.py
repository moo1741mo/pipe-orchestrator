"""The row state: a narrow dump, a manifest that names what it is, and a loader that refuses.

The refusal is the point. A state file that can be loaded against any tree is a state file that lets
a row quote a run it did not read, which is the defect this file exists to make impossible.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import m2_row_state  # noqa: E402 - the script under test, imported by path


def test_the_dump_names_its_run_its_commit_and_its_tree(conn, dsn, tmp_path) -> None:
    """A real dump of a real database: the manifest is what makes it citable."""
    from pipe import selfbundle

    manifest = m2_row_state.dump(dsn=dsn, out_dir=tmp_path, run_id="48962415105",
                                 commit="e08752bc686a3c20434e9010aed05e5ed8777976")
    assert manifest["tree_sha256"] == selfbundle.source_tree(ROOT)["tree_sha256"]
    assert manifest["run_id"] == "48962415105"
    assert manifest["commit"].startswith("e08752b")
    assert manifest["tables"] == list(m2_row_state.TABLES)
    on_disk = json.loads((tmp_path / m2_row_state.MANIFEST_FILE).read_text(encoding="utf-8"))
    assert on_disk == manifest
    state = (tmp_path / m2_row_state.STATE_FILE).read_text(encoding="utf-8")
    # The registry is seeded by the fixture, so a real dump of this database has rows in it and
    # the file names the tables the six builders read rather than a whole-database dump.
    assert manifest["rows"] > 0
    for table in ("provider", "stage_model_pin", "quota_tolerance"):
        assert f"INSERT INTO public.{table} " in state, table
    for absent in ("prompt_version", "review_round"):
        assert absent not in state, f"{absent} is not one of the tables a row reads"


def test_the_loader_refuses_a_state_from_another_tree(conn, dsn, tmp_path) -> None:
    m2_row_state.dump(dsn=dsn, out_dir=tmp_path, run_id="1", commit="a" * 40)
    with pytest.raises(m2_row_state.RowStateRefused, match="this bundle is tree"):
        m2_row_state.load(dsn=dsn, state_dir=tmp_path, expect_tree_hash="b" * 64)


def test_the_loader_refuses_a_manifest_that_names_no_run(dsn, tmp_path) -> None:
    (tmp_path / m2_row_state.STATE_FILE).write_text("", encoding="utf-8")
    (tmp_path / m2_row_state.MANIFEST_FILE).write_text(json.dumps({
        "schema_version": m2_row_state.SCHEMA_VERSION, "run_id": "", "commit": "c" * 40,
        "tree_sha256": "d" * 64, "tables": list(m2_row_state.TABLES),
        "file": m2_row_state.STATE_FILE, "rows": 0}), encoding="utf-8")
    with pytest.raises(m2_row_state.RowStateRefused, match="names no run"):
        m2_row_state.load(dsn=dsn, state_dir=tmp_path, expect_tree_hash="d" * 64)


def test_the_loader_refuses_a_missing_manifest(dsn, tmp_path) -> None:
    with pytest.raises(m2_row_state.RowStateRefused, match="no row state manifest"):
        m2_row_state.load(dsn=dsn, state_dir=tmp_path, expect_tree_hash="d" * 64)


def test_the_built_state_round_trips_and_the_six_database_rows_read_it(dsn, pg_uri, tmp_path) -> None:
    """The whole path: drive the flows, dump, load into another database, build the rows.

    The state is produced by the production code - runner.run_stage for the stages, the breaker's own
    record_transient_failure for the circuit, the transport for the refusal - so a row computed from
    it says something about the code rather than about this script.
    """
    import psycopg
    from psycopg.conninfo import make_conninfo
    from psycopg.rows import dict_row

    from pipe import db, m2rows, quota

    built = m2_row_state.build(dsn=dsn)
    assert built["circuit"] == "open", built
    assert built["attempts"] >= 2 and built["decisions"] >= 2, built
    assert built["egress_refused"].startswith("https://off-the-allowlist.example"), built

    manifest = m2_row_state.dump(dsn=dsn, out_dir=tmp_path, run_id="48962415105",
                                 commit="e08752bc686a3c20434e9010aed05e5ed8777976")
    assert manifest["rows"] > 0

    target = "pipe_t_" + "0123456789"
    with psycopg.connect(pg_uri, autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{target}" WITH (FORCE)')
        admin.execute(f'CREATE DATABASE "{target}"')
    try:
        target_dsn = make_conninfo(pg_uri, dbname=target)
        with psycopg.connect(target_dsn, row_factory=dict_row, autocommit=True) as fresh:
            db.configure(fresh)
            from pipe import migrate

            migrate.up(fresh)
            m2_row_state.load(dsn=target_dsn, state_dir=tmp_path,
                              expect_tree_hash=manifest["tree_sha256"])
            assert fresh.execute("SELECT primary_model_id FROM stage_model_pin "
                                 "WHERE stage_key='requirements' AND role='author'").fetchone() == {
                                     "primary_model_id": "stub-author-v1"}
            with pytest.raises(m2_row_state.RowStateRefused, match="unseeded target"):
                m2_row_state.load(dsn=target_dsn, state_dir=tmp_path,
                                  expect_tree_hash=manifest["tree_sha256"])
            rows = {
                "M2-ROUTER": m2rows.router_row(fresh),
                "M2-PINS": m2rows.pins_row(fresh),
                "M2-QUOTA": m2rows.quota_row(fresh, tolerance=quota.tolerance(fresh),
                                             project_id=fresh.execute("SELECT id FROM project WHERE name=%s",
                                                                      (built["project"],)).fetchone()["id"]),
                "M2-BREAKERS": m2rows.breakers_row(fresh),
                "M2-EGRESS": m2rows.egress_row(fresh),
            }
    finally:
        with psycopg.connect(pg_uri, autocommit=True) as admin:
            admin.execute(f'DROP DATABASE IF EXISTS "{target}" WITH (FORCE)')

    for gate, row in rows.items():
        assert row["gate"] == gate, (gate, row["gate"])
        assert row["status"] in ("pass", "fail"), row
        assert row["raw_output"], gate
    failing = {gate: row["findings"] for gate, row in rows.items() if row["status"] != "pass"}
    assert failing == {}, failing


def test_the_dump_refuses_a_database_that_does_not_answer(tmp_path) -> None:
    """A dump that starts its own cluster would write seven empty tables and call them evidence.

    The run for e07b3bf is the case: the cluster was gone by the dump and pg_dump failed with a
    CalledProcessError that says nothing about what to do. The refusal names the situation, and the
    state file is not created, so a later step cannot copy an empty file into the record.
    """
    gone = f"user=postgres dbname=pipe_gates host={tmp_path}/gone"
    with pytest.raises(m2_row_state.RowStateRefused, match="does not answer"):
        m2_row_state.dump(dsn=gone, out_dir=tmp_path, run_id="1", commit="0" * 40)
    assert not (tmp_path / m2_row_state.STATE_FILE).exists(), (
        "the dump wrote a state file for a database that does not answer")


def test_the_build_refuses_a_dsn_it_cannot_start_a_cluster_for() -> None:
    """The ensure starts a cluster at a socket directory. A TCP address is refused, not retried.

    Starting a cluster somewhere the DSN does not point would leave the build writing rows into a
    database nobody else reads, which is the same false evidence in a different direction.
    """
    tcp = "user=postgres dbname=pipe_gates host=127.0.0.1 port=1 connect_timeout=2"
    with pytest.raises(m2_row_state.RowStateRefused, match="not a socket directory"):
        m2_row_state.ensure_cluster(tcp)


def test_the_cluster_the_build_starts_outlives_the_build_process(tmp_path) -> None:
    """The dump reads the cluster from another process, so the server must not stop with the build.

    pgserver stops the server it started when the process that started it exits, which is why the
    dump on the run for dd1a46a refused a database the build had just written: the build started a
    cluster, the build process ended, the cluster went with it. Both halves are separate processes
    here, because a probe from inside this one runs before this process exits and passes whatever
    the cleanup mode is - the first version of this test did exactly that.
    """
    import os
    import subprocess

    directory = tmp_path / "cluster"
    dsn = f"user=postgres dbname=pipe_gates host={directory}"
    script = str(ROOT / "scripts" / "m2_row_state.py")
    environment = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    built = subprocess.run([sys.executable, script, "build", "--dsn", dsn], cwd=ROOT,
                           capture_output=True, text=True, timeout=300, env=environment)
    assert built.returncode == 0, f"the build failed: {built.stderr[-1500:]}"
    probe = ("import psycopg, sys; "
             "print(psycopg.connect(sys.argv[1]).execute('SELECT count(*) FROM attempt')"
             ".fetchone()[0])")
    answer = subprocess.run([sys.executable, "-c", probe, dsn], capture_output=True, text=True,
                            timeout=120, env=environment)
    assert answer.returncode == 0, (
        f"a second process could not reach the cluster the build started: {answer.stderr[-800:]}")
    assert int(answer.stdout.strip()) >= 1, (
        "the cluster answered but the build's rows are not in it, so the dump would read nothing")


def test_m2_assembler_exports_real_producer_output_from_a_disposable_restore(dsn, pg_uri, tmp_path):
    """Build/dump/restore locally. Only the CI summary and canary input are fixtures, not carrier proof."""
    import hashlib

    import psycopg
    from psycopg.conninfo import make_conninfo
    from test_m2_stage import _record, _write_canary_fixture

    from pipe import m2stage, selfbundle

    tree = selfbundle.source_tree(ROOT)
    record = _record(tmp_path, tree_hash=tree['tree_sha256'])
    m2_row_state.build(dsn=dsn)
    manifest = m2_row_state.dump(dsn=dsn, out_dir=record, run_id='48966614497', commit=tree['commit'])
    _write_canary_fixture(record, run_id=manifest['run_id'], commit=tree['commit'])
    with psycopg.connect(pg_uri, autocommit=True) as admin:
        admin.execute('CREATE DATABASE m2_renderer_integration')
    try:
        target = make_conninfo(pg_uri, dbname='m2_renderer_integration')
        result = m2_row_state.assemble(dsn=target, record=record, out=tmp_path / 'export')
        assert {row['gate'] for row in result['rows']} == {g['id'] for g in m2stage.gate_set()['gates']}
        assert all(row['status'] == 'pass' for row in result['rows']), result['rows']
        receipt = json.loads(Path(result['render_receipt']).read_bytes())
        files = {Path(name).name: Path(name).read_bytes() for name in result['evidence_paths']}
        assert {name: hashlib.sha256(body).hexdigest() for name, body in files.items()} == receipt[
            'evidence_files_sha256']
        capture = next(body for name, body in files.items() if name.endswith('.canary-capture.json'))
        assert capture == (record / 'capture.json').read_bytes()
        for scenario in json.loads(capture)['scenarios']:
            sid = scenario['id']
            payload = next(body for name, body in files.items() if name.endswith(f'.canary-{sid}.trace'))
            assert hashlib.sha256(payload).hexdigest() == scenario['trace_sha256']
        raw = json.loads(next(body for name, body in files.items() if name.endswith('.gate-outputs.json')))
        assert len(raw) == 9 and all(len(output.splitlines()) > 3 for output in raw.values())
        assert 'completed attempts without estimates' in raw['M2-QUOTA']
        rollback = json.loads(next(body for name, body in files.items() if name.endswith('.chaos-rollback.json')))
        assert rollback['before'] == rollback['after'] == manifest['table_fingerprints']
        assert {'project', 'attempt'}.issubset(rollback['changed_inside'])
    finally:
        with psycopg.connect(pg_uri, autocommit=True) as admin:
            admin.execute('DROP DATABASE m2_renderer_integration WITH (FORCE)')
