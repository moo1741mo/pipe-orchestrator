"""The M2 row state: a narrow dump of the tables the eight rows read, and the loader for it.

Six of the eight M2 row builders read a database rather than a file: the router and pin rows read
attempts and decisions, the quota row reads tolerances and reported usage, the breakers row reads
the circuit counters, the egress row reads the refusals. The battery runs against one temporary
database on the runner and that database is gone when the job ends, so a bundle built afterwards
would either have no state to read or would read a state from somewhere else and cite a run it did
not read. This is the narrow answer: dump exactly those tables beside the battery's evidence, with
a manifest naming the run, the commit and the tree, and refuse the file at load time if its tree is
not the tree the bundle is being written against.

The table list is by name and nothing else is dumped. A whole-database dump would carry every other
table the suite ever wrote, and a row that reads it could quote state no builder ever asked for.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
STATE_FILE = "m2-row-state.sql"
MANIFEST_FILE = "m2-row-state.json"
TABLES = (
    "provider",
    "stage_model_pin",
    "quota_tolerance",
    "quota_state",
    "attempt",
    "routing_decision",
    "event_log",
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
    dsn = pgserver.get_server(str(directory)).get_uri()
    if github_env is not None:
        with github_env.open("a", encoding="utf-8") as handle:
            handle.write(f"PIPE_DSN={dsn}\n")
    return dsn


def dump(*, dsn: str, out_dir: Path, run_id: str, commit: str,
         root: Path | None = None) -> dict[str, Any]:
    """Write the state file and its manifest into ``out_dir`` and return the manifest."""
    out_dir.mkdir(parents=True, exist_ok=True)
    state_path = out_dir / STATE_FILE
    tables: list[str] = []
    for table in TABLES:
        tables.extend(["--table", table])
    with state_path.open("wb") as handle:
        subprocess.run(
            [_bin("pg_dump"), "--data-only", "--inserts", "--no-owner", "--no-privileges",
             *tables, "--dbname", dsn],
            stdout=handle, check=True)
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "commit": commit,
        "tree_sha256": tree_hash(root),
        "tables": list(TABLES),
        "file": STATE_FILE,
        "rows": state_path.read_text(encoding="utf-8").count("\nINSERT INTO "),
    }
    (out_dir / MANIFEST_FILE).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                                         encoding="utf-8")
    return manifest


def load(*, dsn: str, state_dir: Path, expect_tree_hash: str) -> dict[str, Any]:
    """Load the state into ``dsn`` after proving it belongs to the tree being written."""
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
    subprocess.run(
        [_bin("psql"), "--dbname", dsn, "-v", "ON_ERROR_STOP=1", "-f", str(state_path)],
        check=True)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    start = sub.add_parser("provision", help="start the cluster the battery and the dump share")
    start.add_argument("--dir", required=True, type=Path)
    start.add_argument("--github-env", default=None, type=Path)

    take = sub.add_parser("dump", help="write the row state beside the battery's evidence")
    take.add_argument("--dsn", default=None)
    take.add_argument("--out", required=True, type=Path)
    take.add_argument("--run-id", required=True)
    take.add_argument("--commit", required=True)

    put = sub.add_parser("load", help="load a row state into a database after the tree check")
    put.add_argument("--dsn", default=None)
    put.add_argument("--state", required=True, type=Path)
    put.add_argument("--expect-tree-hash", required=True)

    args = parser.parse_args(argv)
    if args.command == "provision":
        print(provision(directory=args.dir, github_env=args.github_env))
        return 0
    dsn = args.dsn or os.environ.get("PIPE_DSN") or ""
    if not dsn:
        print("no DSN: pass --dsn or set PIPE_DSN", file=sys.stderr)
        return 2
    if args.command == "dump":
        manifest = dump(dsn=dsn, out_dir=args.out, run_id=args.run_id, commit=args.commit)
        print(json.dumps(manifest, indent=2, sort_keys=True))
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
