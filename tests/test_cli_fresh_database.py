"""A fresh database must be buildable through the shipped CLI, not only through a script.

Migration 0007 adds enum values and 0008 uses them. PostgreSQL will not let a transaction use a
value added by a transaction that has not committed, so if the CLI runs the whole migration run
inside one outer transaction, every migration becomes a savepoint and 0008 fails on a fresh
database with "unsafe use of new value". The gate battery did not catch it because its roundtrip
script opens an autocommit connection; the command a person actually types did fail.
"""

from __future__ import annotations

import psycopg
from psycopg.rows import dict_row

from pipe import cli, migrate


def test_the_cli_builds_a_fresh_database(dsn: str) -> None:
    assert cli.main(["--dsn", dsn, "db", "up"]) == 0

    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        applied = migrate.applied(conn)
        tables = {row["table_name"] for row in conn.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")}

    assert {"0007", "0008"} <= set(applied), sorted(applied)
    assert "stage_def" in tables, sorted(tables)
