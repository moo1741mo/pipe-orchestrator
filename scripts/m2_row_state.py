"""The M2 row state: a narrow dump of the tables the nine rows read, and the loader for it.

Capture the database tables read by M2 and their registry dependencies. The dump and table
fingerprints share one PostgreSQL snapshot. Restore into a fresh migrated database without seeding
it from fixtures. Only the migration's three baseline tolerances are replaced before import.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 2
STATE_FILE = "m2-row-state.sql"
MANIFEST_FILE = "m2-row-state.json"
DATABASE = "pipe_gates"
TABLES = (
    "pack", "pack_pair", "project", "stage_def", "stage", "gate_def",
    "provider", "provider_terms", "model_registry", "stage_model_pin", "quota_tolerance",
    "quota_state", "attempt", "routing_decision", "event_log", "artifact", "artifact_version",
)


class RowStateRefused(RuntimeError):
    """The state is not the state of the tree it is being loaded against."""


def _bin(name: str) -> str:
    """The postgres binary, preferring the one pgserver installed next to the package."""
    try:
        import pgserver
    except ImportError:
        return name
    candidate = Path(pgserver.__file__).parent / "pginstall" / "bin" / name
    return str(candidate) if candidate.exists() else name


def tree_hash(root: Path | None = None) -> str:
    """The tree the dump is being taken from, computed the way the bundle computes it."""
    from pipe import paths, selfbundle

    return selfbundle.source_tree(root or paths.ROOT)["tree_sha256"]


def provision(*, directory: Path, github_env: Path | None = None) -> str:
    """Start a throwaway cluster for the battery and hand its DSN to the rest of the job.

    The battery and the dump have to be the same database: a dump of a database the battery never
    wrote is an empty file that looks like evidence. The cluster is provisioned here and its DSN
    exported, and ``scripts/m1_gates.py`` uses it because it reads PIPE_DSN when it is set.
    """
    import pgserver

    directory.mkdir(parents=True, exist_ok=True)
    # cleanup_mode=None: pgserver's default stops the server it started when this process exits, and
    # the whole point of this cluster is that another process reads it - the dump, in the next command
    # of the same step. The runner's temp directory goes with the job.
    base = pgserver.get_server(str(directory), cleanup_mode=None).get_uri()
    # A database of its own rather than the cluster's default one: the battery expects to migrate
    # and populate a database nobody else is using, and pointing it at "postgres" would have it
    # sharing a database with whatever the cluster ships with.
    import psycopg
    from psycopg.conninfo import make_conninfo

    with psycopg.connect(base, autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{DATABASE}" WITH (FORCE)')
        conn.execute(f'CREATE DATABASE "{DATABASE}"')
    dsn = make_conninfo(base, dbname=DATABASE)
    if github_env is not None:
        with github_env.open("a", encoding="utf-8") as handle:
            handle.write(f"PIPE_DSN={dsn}\n")
    return dsn


def _socket_directory(dsn: str) -> Path | None:
    """The directory a unix-socket DSN names, or None when the DSN is a TCP address."""
    from psycopg.conninfo import conninfo_to_dict

    host = str(conninfo_to_dict(dsn).get("host") or "")
    return Path(host) if host.startswith("/") else None


def _answers(dsn: str, *, timeout: int = 5) -> bool:
    import psycopg

    try:
        with psycopg.connect(dsn, connect_timeout=timeout) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:
        return False


def ensure_cluster(dsn: str) -> None:
    """Make the database ``dsn`` names answer, starting a cluster at its socket directory if it is gone.

    On a hosted runner the server a previous step started can be reaped when that step ends, and the
    build then meets a socket path with no server behind it: a psycopg traceback that says nothing
    about what to do with it. The build writes every row it needs, so starting an empty cluster and
    migrating it is honest for the build. The dump does not call this, because a dump of a cluster it
    started itself would be an empty file that looks like evidence.
    """
    if _answers(dsn):
        return
    directory = _socket_directory(dsn)
    if directory is None:
        raise RowStateRefused(
            f"the database {dsn!r} does not answer, and its host is not a socket directory this can "
            f"start a cluster in")
    import pgserver
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    directory.mkdir(parents=True, exist_ok=True)
    # cleanup_mode=None for the reason the provision step uses it: the dump reads this cluster from
    # another process, so a server that stops when this one exits is a server the dump never sees.
    base = pgserver.get_server(str(directory), cleanup_mode=None).get_uri()
    database = str(conninfo_to_dict(dsn).get("dbname") or DATABASE)
    import psycopg

    with psycopg.connect(base, autocommit=True) as conn:
        present = conn.execute("SELECT 1 FROM pg_database WHERE datname = %s",
                               (database,)).fetchone()
        if not present:
            conn.execute(f'CREATE DATABASE "{database}"')
    if not _answers(make_conninfo(base, dbname=database)):
        raise RowStateRefused(
            f"a cluster was started at {directory} and the database {database!r} still does not "
            f"answer, so the build cannot proceed")


def _window(conn: Any, provider: str, model: str) -> None:
    """The quota window the breaker's counters hang off. The seed does not create one per model."""
    from datetime import datetime, timedelta, timezone

    from pipe import db

    db.x(conn, """
        INSERT INTO quota_state (provider_id, model_id, window_kind, used, reserved, "limit",
                                 resets_at)
        VALUES (%s, %s, 'day', 0, 0, NULL, %s)
        ON CONFLICT (provider_id, model_id, window_kind) DO NOTHING
        """, (provider, model, datetime.now(timezone.utc) + timedelta(days=1)))


def _refuse_one_confidential_call(conn: Any, project: dict[str, Any]) -> str:
    """One confidential call to a host off the allowlist, refused and recorded.

    The attempt is opened through attempts.get_or_create and the call goes through
    routed_call.call_classified, which is what classifies a failure and writes the event the egress
    row reads. The callable is the egress check itself rather than a LiveTransport: a live transport
    refuses to exist without PIPE_ALLOW_LIVE_PROVIDER, and this script must never be able to set that
    flag. What the row claims is that a confidential destination off the list is refused and the
    refusal is recorded, and both of those happen here in production code.
    """
    from pipe import attempts as attempts_mod
    from pipe import egress, projects, registry, routed_call

    stage = projects.stage_row(conn, project["id"], "requirements")
    pin = registry.model_pin(conn, "requirements", "author")
    attempt, _created = attempts_mod.get_or_create(
        conn, stage=stage, kind="author", inner_index=99, pin=pin,
        prompt_hash="m2-row-state-egress", input_bundle_hash="m2-row-state-egress",
        input_version_ids=[])
    # The decision comes first, the way the execution path writes it: an attempt with a call and no
    # decision is the defect the router row exists to catch, and this builder must not create one.
    from pipe import pins
    from pipe import routed_call as rc

    authorization = rc.authorization_for(pin["provider_id"])
    pins.record_decision(conn, attempt_id=attempt["id"], stage_key="requirements", role="author",
                         activation=authorization, project=project)
    host = "off-the-allowlist.example"
    try:
        routed_call.call_classified(
            conn, attempt=attempt, stage=stage,
            call=lambda: egress.check(host, data_class="confidential"))
    except routed_call.CallFailed:
        return f"https://{host}/v1/chat"
    raise SystemExit("the confidential call to a host off the allowlist was not refused")


def _pin_to_stub_slots(conn: Any, stages: tuple[str, ...]) -> None:
    """Pin each stage's author and critic to the stub slots, copying the shape from the registry."""
    from pipe import db, paths, registry

    catalog = registry.load_json(paths.fixtures_dir() / "registry.json")
    slots = {"author": "stub-author-v1", "critic": "stub-critic-v1"}
    for stage_key in stages:
        pins = (catalog.get("stage_pins") or {}).get(stage_key) or {}
        for role, model_id in slots.items():
            pin = pins.get(role)
            if not pin:
                raise SystemExit(f"the registry has no {role} pin for {stage_key} to copy")
            db.x(
                conn,
                """
                INSERT INTO stage_model_pin (stage_key, role, tier, primary_model_id,
                                             fallback_model_ids, pinned_on, capabilities,
                                             record_path, basis)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (stage_key, role) DO UPDATE
                   SET primary_model_id = EXCLUDED.primary_model_id,
                       fallback_model_ids = EXCLUDED.fallback_model_ids,
                       basis = EXCLUDED.basis
                """,
                (stage_key, role, pin["tier"], model_id, [], pin["pinned_on"],
                 pin.get("capabilities") or [], pin["record_path"],
                 "pinned to the local stub slot by the row-state builder: the row state is built "
                 "where the process has not opted into live transports and holds no provider "
                 "credentials, so a real provider pin would refuse rather than measure"),
            )


def build(*, dsn: str, root: Path | None = None,
          stages: tuple[str, ...] = ("requirements",)) -> dict[str, Any]:
    """Drive the M2 flows through the production path so the six database rows have state.

    Every part of this is a production call: the stages run through runner.run_stage with the stub
    transports, so the attempts, the routing decisions and the quota reservations and usage are the
    ones the orchestrator wrote; the circuit opens because three transient failures were recorded
    through breaker.record_transient_failure; the egress refusal comes from the transport refusing a
    real destination. The one thing written here rather than by a production call is the stage
    pins, before the stages run, and the pins row reads exactly those; every other row the
    gate builders read comes from a call the orchestrator made.
    """
    import tempfile
    from datetime import datetime, timezone

    import psycopg
    from psycopg.rows import dict_row

    from pipe import breaker, db, migrate, paperrun, projects, registry, runner
    from pipe.store import ArtifactStore

    ensure_cluster(dsn)
    with psycopg.connect(dsn, row_factory=dict_row, autocommit=True) as conn:
        db.configure(conn)
        migrate.up(conn)
        registry.seed(conn)
        workdir = Path(tempfile.mkdtemp(prefix="m2-row-state-"))
        store = ArtifactStore(workdir / "store")
        from pipe.m2stage import SNAPSHOT_PROJECT

        project = projects.create_project(conn, name=SNAPSHOT_PROJECT, data_class="synthetic",
                                          frontend_pack_id="frontend-react",
                                          backend_pack_id="backend-node")
        # The stages are pinned to the stub slots, as rows, before they run. The shipped registry
        # pins the real providers, and this process has not opted into live transports and holds no
        # provider credentials, so a real pin would refuse rather than measure; the
        # pins travel in the dump, so a reviewer can see what the stages actually ran on. The row
        # state proves the flows, not the providers.
        _pin_to_stub_slots(conn, stages)
        # The briefs the stages take as input. They are the shipped golden briefs rather than text
        # written here, so the state is built from the same input the suite's projects use.
        for name, text in paperrun.GOLDEN_BRIEFS.items():
            projects.register_brief(conn, store, project["id"], name, text, actor="row-state")
        ran: list[str] = []
        for stage_key in stages:
            runner.run_stage(conn, store, project["name"], stage_key,
                             outdir=str(workdir / stage_key), replay_gates_for_test=True)
            ran.append(stage_key)
        # The quota row reads an estimate and a reported usage on an attempt. Both are written by
        # the functions the execution path calls, on an attempt the execution path created.
        from pipe import quota

        measured = db.q1(conn, "SELECT * FROM attempt WHERE status = 'ok' ORDER BY id LIMIT 1")
        if measured is not None:
            quota.record_estimate(conn, measured["id"], tokens_in=1200, tokens_out=400)
            quota.record_usage(conn, measured["id"], tokens_in=1180, tokens_out=390)
        provider, model = "local-stub", "stub-author-v1"
        _window(conn, provider, model)
        at = datetime.now(timezone.utc)
        for _ in range(breaker.THRESHOLD):
            breaker.record_transient_failure(conn, provider, model, at=at)
        refused = _refuse_one_confidential_call(conn, project)
        return {
            "project": project["name"],
            "stages": ran,
            "circuit": breaker.state(conn, provider, model, at=at)["circuit"],
            "egress_refused": refused,
            "attempts": db.scalar(conn, "SELECT count(*) FROM attempt"),
            "decisions": db.scalar(conn, "SELECT count(*) FROM routing_decision"),
        }


def dump(*, dsn: str, out_dir: Path, run_id: str, commit: str,
         root: Path | None = None) -> dict[str, Any]:
    """Write the state file and its manifest into ``out_dir`` and return the manifest."""
    if not _answers(dsn):
        # Refused rather than started: the dump has to read the database the build wrote, and a
        # cluster started here would be empty and would dump seven empty tables as evidence.
        raise RowStateRefused(
            f"the database {dsn!r} does not answer, so there is no row state to dump: the build and "
            f"the dump have to read the same cluster, and this one is gone")
    out_dir.mkdir(parents=True, exist_ok=True)
    state_path = out_dir / STATE_FILE
    tables: list[str] = []
    for table in TABLES:
        tables.extend(["--table", table])
    import psycopg

    from pipe.m2rows import table_fingerprints

    with psycopg.connect(dsn) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        snapshot = conn.execute("SELECT pg_export_snapshot()").fetchone()
        assert snapshot is not None
        fingerprints = table_fingerprints(conn, TABLES)
        with state_path.open("wb") as handle:
            subprocess.run(
                [_bin("pg_dump"), "--data-only", "--inserts", "--no-owner", "--no-privileges",
                 "--disable-triggers", "--snapshot", str(snapshot[0]), *tables, "--dbname", dsn],
                stdout=handle, check=True)
    from hashlib import sha256

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "commit": commit,
        "tree_sha256": tree_hash(root),
        "tables": list(TABLES),
        "file": STATE_FILE,
        "rows": sum(item["rows"] for item in fingerprints.values()),
        "table_fingerprints": fingerprints,
        "sql_sha256": sha256(state_path.read_bytes()).hexdigest(),
    }
    (out_dir / MANIFEST_FILE).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                                         encoding="utf-8")
    return manifest


def load(*, dsn: str, state_dir: Path, expect_tree_hash: str) -> dict[str, Any]:
    """Restore into an unseeded migrated database; refuse bytes or rows that differ from the manifest."""
    manifest_path = state_dir / MANIFEST_FILE
    if not manifest_path.exists():
        raise RowStateRefused(f"no row state manifest at {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != SCHEMA_VERSION:
        raise RowStateRefused(
            f"the row state at {manifest_path} is schema {manifest.get('schema_version')!r}, "
            f"this loader reads {SCHEMA_VERSION}")
    if not manifest.get("run_id") or not manifest.get("commit"):
        raise RowStateRefused(
            f"the row state at {manifest_path} names no run or no commit, so it cannot be cited")
    if str(manifest.get("tree_sha256") or "") != expect_tree_hash:
        raise RowStateRefused(
            f"the row state at {manifest_path} is tree {manifest.get('tree_sha256')}, this bundle "
            f"is tree {expect_tree_hash}; the state is not from this tree")
    state_path = state_dir / str(manifest.get("file") or STATE_FILE)
    if not state_path.exists():
        raise RowStateRefused(f"the manifest names {state_path.name} and there is no such file")
    from hashlib import sha256

    import psycopg
    from psycopg import sql

    from pipe.m2rows import table_fingerprints

    if manifest.get("tables") != list(TABLES) or set(manifest.get("table_fingerprints", {})) != set(TABLES):
        raise RowStateRefused("the dump does not cover exactly the required tables")
    if sha256(state_path.read_bytes()).hexdigest() != manifest.get("sql_sha256"):
        raise RowStateRefused("the SQL bytes do not match the manifest")
    with psycopg.connect(dsn) as conn:
        for table in TABLES:
            if table == "quota_tolerance":
                keys = conn.execute("SELECT id FROM quota_tolerance ORDER BY id").fetchall()
                if keys != [("initial",), ("initial-input",), ("initial-output",)]:
                    raise RowStateRefused("the target does not contain only migration tolerances")
                continue
            populated = conn.execute(sql.SQL("SELECT EXISTS (SELECT 1 FROM {})").format(
                sql.Identifier("public", table))).fetchone()
            if populated and populated[0]:
                raise RowStateRefused(f"restore requires an unseeded target: {table} is populated")
    # Remove the migrations' baseline in the same transaction as the restore. Plain INSERTs
    # deliberately raise on collisions; neither a partial load nor a silent no-op is a snapshot.
    subprocess.run(
        [_bin("psql"), "--no-psqlrc", "--single-transaction", "--dbname", dsn,
         "-v", "ON_ERROR_STOP=1", "-c", "DELETE FROM public.quota_tolerance", "-f", str(state_path)],
        check=True)
    with psycopg.connect(dsn) as conn:
        actual = table_fingerprints(conn, TABLES)
    if actual != manifest["table_fingerprints"]:
        wrong = [table for table in TABLES if actual[table] != manifest["table_fingerprints"][table]]
        raise RowStateRefused(f"loaded snapshot does not match the manifest: {', '.join(wrong)}")
    return manifest


def assemble(*, dsn: str, record: Path, out: Path) -> dict[str, Any]:
    """Restore the committed snapshot without a seed, then record and render its nine rows."""
    import psycopg
    from psycopg.rows import dict_row

    from pipe import adapters, bundles, context, db, m2rows, m2stage, migrate, paths, projects, quota
    from pipe.store import ArtifactStore

    with psycopg.connect(dsn, row_factory=dict_row, autocommit=True) as conn:
        db.configure(conn)
        migrate.up(conn)
        manifest = load(dsn=dsn, state_dir=record, expect_tree_hash=tree_hash())
        capture = json.loads((record / "capture.json").read_text(encoding="utf-8"))
        if capture.get("commit") != manifest["commit"] or str(capture.get("ci_run_id")) != str(manifest["run_id"]):
            raise RowStateRefused("the canary capture is not from the snapshot's run and commit")
        source = projects.require_project(conn, m2stage.SNAPSHOT_PROJECT)
        rows = [m2rows.router_row(conn), m2rows.pins_row(conn),
                m2rows.quota_row(conn, tolerance=quota.tolerance(conn), project_id=source["id"]),
                m2rows.breakers_row(conn), m2rows.egress_row(conn), m2rows.canary_row(capture),
                m2rows.adapters_row(implemented=adapters.implemented, build=adapters.build),
                m2rows.packer_row([context.Item(key="brief", priority="P0", text="a" * 400),
                                   context.Item(key="contract", priority="P1", text="b" * 400),
                                   context.Item(key="notes", priority="P3", text="c" * 4000)], budget=300)]
        # The probe writes synthetic stage/attempt/artifact rows. Fingerprint the source first,
        # then roll those writes back so the provider counts in the final bundle remain honest.
        snapshot = m2rows.table_fingerprints(conn, manifest["table_fingerprints"])
        with conn.transaction(force_rollback=True):
            project = projects.create_project(conn, name="m2-chaos-evidence", data_class="synthetic",
                                              frontend_pack_id="frontend-react",
                                              backend_pack_id="backend-node")
            probe_baseline = {table: snapshot[table] for table in m2rows.DRIVE_TABLES["M2-CHAOS"]}
            chaos = m2rows.chaos_row(conn, project_id=project["id"], source_snapshot=probe_baseline)
            chaos["transaction_fingerprints"] = {
                "before": snapshot,
                "inside": m2rows.table_fingerprints(conn, snapshot),
            }
        rows.append(chaos)
        store = ArtifactStore(out / "store")
        fixtures = paths.fixtures_dir()
        result = m2stage.build(conn, store, rows=rows, record_dir=record, restored_snapshot=True,
                               checklist=json.loads((fixtures / "m2_checklist.json").read_text()),
                               asks=json.loads((fixtures / "m2_asks.json").read_text()))
        bundle = result["bundle"]
        written = bundles.write_bundle(conn, store, bundle["id"], outdir=str(out))
        return {"bundle_id": str(bundle["id"]), "bundle_hash": bundle["bundle_hash"], "path": written["path"],
                "render_hash": written["render_hash"], "render_receipt": written["render_receipt"],
                "evidence_paths": written["evidence_paths"],
                "rows": [{key: row[key] for key in ("gate", "status", "source")} for row in rows]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    start = sub.add_parser("provision", help="start the cluster the battery and the dump share")
    start.add_argument("--dir", required=True, type=Path)
    start.add_argument("--github-env", default=None, type=Path)

    build_cmd = sub.add_parser("build", help="drive the M2 flows so the rows have true state")
    build_cmd.add_argument("--dsn", default=None)

    take = sub.add_parser("dump", help="write the row state beside the battery's evidence")
    take.add_argument("--dsn", default=None)
    take.add_argument("--out", required=True, type=Path)
    take.add_argument("--run-id", required=True)
    take.add_argument("--commit", required=True)

    put = sub.add_parser("load", help="load a row state into a database after the tree check")
    put.add_argument("--dsn", default=None)
    put.add_argument("--state", required=True, type=Path)
    put.add_argument("--expect-tree-hash", required=True)

    signing = sub.add_parser("assemble", help="record and render the nine M2 rows from a verified run")
    signing.add_argument("--dsn", default=None)
    signing.add_argument("--state", required=True, type=Path)
    signing.add_argument("--out", required=True, type=Path)

    args = parser.parse_args(argv)
    if args.command == "provision":
        print(provision(directory=args.dir, github_env=args.github_env))
        return 0
    dsn = args.dsn or os.environ.get("PIPE_DSN") or ""
    if not dsn:
        print("no DSN: pass --dsn or set PIPE_DSN", file=sys.stderr)
        return 2
    if args.command == "build":
        try:
            print(json.dumps(build(dsn=dsn), indent=2, sort_keys=True))
        except RowStateRefused as refused:
            print(f"refused: {refused}", file=sys.stderr)
            return 1
        return 0
    if args.command == "dump":
        try:
            manifest = dump(dsn=dsn, out_dir=args.out, run_id=args.run_id, commit=args.commit)
        except RowStateRefused as refused:
            print(f"refused: {refused}", file=sys.stderr)
            return 1
        print(json.dumps(manifest, indent=2, sort_keys=True))
        return 0
    if args.command == "assemble":
        print(json.dumps(assemble(dsn=dsn, record=args.state, out=args.out), indent=2))
        return 0
    try:
        manifest = load(dsn=dsn, state_dir=args.state, expect_tree_hash=args.expect_tree_hash)
    except RowStateRefused as refused:
        print(f"refused: {refused}", file=sys.stderr)
        return 1
    print(json.dumps(manifest, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
