"""Plain SQL migrations, applied up and down.

Files: ``<version>_<name>.up.sql`` and ``<version>_<name>.down.sql``. Each applied
migration is recorded with the checksum of both of its files in ``schema_migrations``
so an edited migration is refused instead of silently skipped, in either direction
(M1 review D-24: tampering was only tested on the up file).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import psycopg

from . import db

DEFAULT_MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"


@dataclass(frozen=True)
class Migration:
    version: str
    name: str
    up_path: Path
    down_path: Path

    @property
    def up_sql(self) -> str:
        return self.up_path.read_text()

    @property
    def down_sql(self) -> str:
        return self.down_path.read_text()

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.up_sql.encode("utf-8")).hexdigest()

    @property
    def down_checksum(self) -> str:
        return hashlib.sha256(self.down_sql.encode("utf-8")).hexdigest()


def discover(migrations_dir: Path | None = None) -> list[Migration]:
    directory = migrations_dir or DEFAULT_MIGRATIONS_DIR
    ups: dict[str, tuple[str, Path]] = {}
    downs: dict[str, Path] = {}
    for path in sorted(directory.glob("*.sql")):
        stem = path.name[: -len(".sql")]
        if stem.endswith(".up"):
            version, name = stem[: -len(".up")].split("_", 1)
            ups[version] = (name, path)
        elif stem.endswith(".down"):
            version = stem[: -len(".down")].split("_", 1)[0]
            downs[version] = path
    migrations: list[Migration] = []
    for version in sorted(ups):
        name, up_path = ups[version]
        if version not in downs:
            raise RuntimeError(f"migration {version} is missing its down file")
        migrations.append(Migration(version=version, name=name, up_path=up_path, down_path=downs[version]))
    return migrations


def _ensure_table(conn: psycopg.Connection) -> None:
    db.x(
        conn,
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version text PRIMARY KEY,
            checksum text NOT NULL,
            applied_at timestamptz NOT NULL DEFAULT now()
        )
        """,
    )
    db.x(conn, "ALTER TABLE schema_migrations ADD COLUMN IF NOT EXISTS down_checksum text NOT NULL DEFAULT ''")


def applied(conn: psycopg.Connection) -> dict[str, dict[str, str]]:
    """version -> {"checksum": up-file hash, "down_checksum": down-file hash}."""
    _ensure_table(conn)
    rows = db.q(conn, "SELECT version, checksum, down_checksum FROM schema_migrations ORDER BY version")
    return {row["version"]: {"checksum": row["checksum"], "down_checksum": row["down_checksum"]}
            for row in rows}


def _check_unchanged(migration: Migration, recorded: dict[str, str]) -> None:
    if recorded["checksum"] != migration.checksum:
        raise RuntimeError(f"migration {migration.version} changed after it was applied")
    if recorded.get("down_checksum") and recorded["down_checksum"] != migration.down_checksum:
        raise RuntimeError(f"migration {migration.version} down file changed after it was applied")


def up(conn: psycopg.Connection, migrations_dir: Path | None = None, steps: int | None = None) -> list[str]:
    done = applied(conn)
    applied_now: list[str] = []
    for migration in discover(migrations_dir):
        if migration.version in done:
            _check_unchanged(migration, done[migration.version])
            continue
        if steps is not None and len(applied_now) >= steps:
            break
        with conn.transaction():
            conn.execute(migration.up_sql)
            db.x(
                conn,
                "INSERT INTO schema_migrations (version, checksum, down_checksum) VALUES (%s, %s, %s)",
                (migration.version, migration.checksum, migration.down_checksum),
            )
        applied_now.append(migration.version)
    return applied_now


def down(conn: psycopg.Connection, migrations_dir: Path | None = None, steps: int = 1) -> list[str]:
    done = applied(conn)
    reverted: list[str] = []
    for migration in reversed(discover(migrations_dir)):
        if migration.version not in done:
            continue
        if len(reverted) >= steps:
            break
        _check_unchanged(migration, done[migration.version])
        with conn.transaction():
            conn.execute(migration.down_sql)
            db.x(conn, "DELETE FROM schema_migrations WHERE version = %s", (migration.version,))
        reverted.append(migration.version)
    return reverted


def status(conn: psycopg.Connection, migrations_dir: Path | None = None) -> list[dict[str, str]]:
    done = applied(conn)
    return [
        {"version": m.version, "name": m.name, "state": "applied" if m.version in done else "pending"}
        for m in discover(migrations_dir)
    ]
