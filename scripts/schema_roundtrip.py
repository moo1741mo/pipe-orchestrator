#!/usr/bin/env python3
"""Schema equality after down and up: pg_dump --schema-only, twice, compared.

Gate gap from the round-3 verdict ("schema equality (pg_dump --schema-only) after down
and up"). A migration pair can round-trip its bookkeeping and still leave the schema
different; this gate compares the catalog itself.

    python3 scripts/schema_roundtrip.py [--dsn DSN]
"""
from __future__ import annotations

import argparse
import difflib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pipe import db, migrate  # noqa: E402


def pg_dump_binary() -> str:
    """The pg_dump that matches the server: pgserver ships its own, PATH is the fallback."""
    try:
        import pgserver

        candidate = Path(pgserver.__file__).parent / "pginstall" / "bin" / "pg_dump"
        if candidate.exists():
            return str(candidate)
    except Exception:
        pass
    return shutil.which("pg_dump") or "pg_dump"


def dump(dsn: str) -> str:
    proc = subprocess.run([pg_dump_binary(), "--schema-only", "--no-owner", "--no-privileges", dsn],
                          capture_output=True, text=True, timeout=300)
    if proc.returncode != 0:
        raise RuntimeError(f"pg_dump failed: {proc.stderr}")
    lines = [line for line in proc.stdout.splitlines()
             if not line.startswith("--") and not line.startswith("SET ")]
    return "\n".join(lines).strip() + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dsn", default=None)
    options = parser.parse_args()
    dsn = options.dsn or os.environ.get("PIPE_DSN")
    if not dsn:
        import pgserver

        dsn = pgserver.get_server("/tmp/pipe-schema-pg").get_uri()

    with db.Database(dsn).autocommit() as conn:
        migrate.up(conn)
        before = dump(dsn)
        print(f"schema before: {len(before.splitlines())} lines, {before.count('CREATE TABLE')} tables, "
              f"{before.count('CREATE TRIGGER')} triggers, {before.count('CREATE FUNCTION')} functions")
        steps = len([row for row in migrate.status(conn) if row["state"] == "applied"])
        down = migrate.down(conn, steps=steps)
        print(f"down: {down}")
        up = migrate.up(conn)
        print(f"up: {up}")
        after = dump(dsn)

    if before == after:
        print("PASS: the schema after down and up is identical to the schema before")
        return 0
    print("FAIL: the schema differs after down and up")
    for line in difflib.unified_diff(before.splitlines(), after.splitlines(),
                                     fromfile="schema before", tofile="schema after", lineterm=""):
        print(line)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
