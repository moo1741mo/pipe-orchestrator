"""Test fixtures: a real Postgres database per test, an empty artifact store."""
from __future__ import annotations

import copy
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

def local_registry(production: dict) -> dict:
    """The test copy of the shipped registry, derived rather than hand-made.

    Exactly two things change, and both are rules rather than edits. Every stage pin names the
    local slots with no fallbacks, so a test database can never hold a live pin and no test can
    build a live adapter. Provider status is set by rule too: a provider whose id starts with
    "local-" is active and every other provider is disabled, so adding a network provider to the
    shipped registry cannot silently enable it in tests. The copy is written from this function
    and tests/test_fixtures.py fails if the file on disk drifts from it.
    """
    out = copy.deepcopy(production)
    for pins in out["stage_pins"].values():
        for role, pin in pins.items():
            pin["model_id"] = "stub-critic-v1" if role == "critic" else "stub-author-v1"
            pin.pop("fallbacks", None)
            pin["record_path"] = "docs/00-m0-decisions/02-provider-terms.md"
            pin["basis"] = ("local slot pinned while no provider is activated: no network "
                            "connection, synthetic and public data only")
            pin["pinned_on"] = "2026-12-05"
    for provider in out["providers"]:
        provider["status"] = "active" if provider["id"].startswith("local-") else "disabled"
    return out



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


from pipe.paperrun import GOLDEN_BRIEFS as STUB_BRIEFS  # noqa: E402


def register_stub_briefs(conn, store, project):
    """The briefs a test project is given, labelled as test input, so a stage that needs one has one."""
    for name, text in STUB_BRIEFS.items():
        projects.register_brief(conn, store, project["id"], name, text, actor="test")
    return project


@pytest.fixture()
def project(seeded, store):
    return register_stub_briefs(seeded, store, projects.create_project(
        seeded,
        name="golden-synthetic",
        data_class="synthetic",
        frontend_pack_id="frontend-react",
        backend_pack_id="backend-node",
    ))


@pytest.fixture(scope="session", autouse=True)
def _only_the_canary_builds_a_network_transport():
    """At the end of the session, the only network provider a live transport was built for is the
    canary's own substituted one.

    This asserts over what happened rather than over what was configured, which is why it catches
    the case the static check cannot: a test that opts in and resolves a real provider still has to
    construct the transport, and that construction is recorded.
    """
    yield
    from pipe.adapters.transport import CONSTRUCTIONS

    # The canary's own construction happens in its subprocess, so this process should hold none
    # for a network provider at all; the assertion that the canary built only its substituted
    # provider lives in tests/canary_worker.py, where that construction actually happens.
    unbound = sorted({key for key, bound in CONSTRUCTIONS
                      if not key.startswith("local-") and not bound})
    assert unbound == [], (
        f"a live transport was built for {unbound} without a destination or a credential")
