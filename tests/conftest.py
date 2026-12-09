"""Test fixtures: a real Postgres database per test, an empty artifact store."""
from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row

from pipe import db, migrate, projects, registry
from pipe.store import ArtifactStore

# Tests seed the local copy of the registry, whose stage pins are the local slots. The shipped
# fixture pins every stage to the activated provider, and a test database must never be able to
# build a live adapter; a test that is about a pin moves it on top of this baseline.
registry.DEFAULT_REGISTRY_PATH = Path(__file__).parent / "fixtures" / "registry_local.json"


@pytest.fixture(scope="session")
def pg_uri() -> str:
    """A Postgres server for the session.

    Set PIPE_TEST_DSN to reuse a server (the mutation runner does this); otherwise a
    throwaway cluster is started from the bundled postgres binaries.
    """
    existing = os.environ.get("PIPE_TEST_DSN")
    if existing:
        yield existing
        return
    import pgserver

    directory = tempfile.mkdtemp(prefix="pipe-pg-")
    server = pgserver.get_server(directory)
    try:
        yield server.get_uri()
    finally:
        server.cleanup()


@pytest.fixture()
def dsn(pg_uri: str) -> str:
    name = "pipe_t_" + uuid.uuid4().hex[:10]
    with psycopg.connect(pg_uri, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{name}"')
    try:
        yield make_conninfo(pg_uri, dbname=name)
    finally:
        with psycopg.connect(pg_uri, autocommit=True) as conn:
            conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture()
def conn(dsn: str):
    with psycopg.connect(dsn, row_factory=dict_row, autocommit=True) as connection:
        db.configure(connection)
        migrate.up(connection)
        # a migrated database in this pipeline always has its registry; tests that
        # want the empty state build their own connection from ``dsn``
        registry.seed(connection)
        yield connection


@pytest.fixture()
def store(tmp_path: Path) -> ArtifactStore:
    return ArtifactStore(tmp_path / "store")


@pytest.fixture()
def seeded(conn):
    return conn


@pytest.fixture()
def project(seeded):
    return projects.create_project(
        seeded,
        name="golden-synthetic",
        data_class="synthetic",
        frontend_pack_id="frontend-react",
        backend_pack_id="backend-node",
    )
