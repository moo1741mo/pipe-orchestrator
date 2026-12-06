#!/usr/bin/env python3
"""Down, status, up, status: the migration gate as a real command.

    python3 scripts/migrations_roundtrip.py [--dsn DSN]
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pipe import db, migrate  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dsn", default=None)
    options = parser.parse_args()
    dsn = options.dsn or os.environ.get("PIPE_DSN")
    if not dsn:
        import pgserver

        dsn = pgserver.get_server("/tmp/pipe-migrations-pg").get_uri()

    with db.Database(dsn).autocommit() as conn:
        # a fresh database: apply everything first, so the gate proves the round trip
        # rather than the emptiness of the schema
        first = migrate.up(conn)
        print(f"applied: {first}")
        applied = [row for row in migrate.status(conn) if row["state"] == "applied"]
        print(f"applied before: {[row['version'] for row in applied]}")
        down = migrate.down(conn, steps=len(applied))
        print(f"down: {down}")
        after_down = migrate.status(conn)
        print("status after down: " + ", ".join(f"{row['version']}={row['state']}" for row in after_down))
        up = migrate.up(conn)
        print(f"up: {up}")
        after_up = migrate.status(conn)
        print("status after up: " + ", ".join(f"{row['version']}={row['state']}" for row in after_up))
        expected = [row["version"] for row in applied]
        ok = (down == sorted(expected, reverse=True)
              and all(row["state"] == "pending" for row in after_down)
              and sorted(up) == sorted(expected)
              and all(row["state"] == "applied" for row in after_up))
        print("PASS: every migration applied down and up again" if ok else "FAIL: round trip is not symmetric")
        return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
