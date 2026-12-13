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


# A STAND-IN THAT ASSERTS A REVIEW WHICH HAS NOT HAPPENED.
#
# The production seed writes one provider_terms row per provider as a draft, with no owner review,
# and the terms gate refuses a draft by design. That is the correct production state: the owner has
# not yet reviewed the training position, the retention position and the quota for groq or
# openrouter. Tests that exist to exercise the live call path cannot run against a refusal, so this
# fixture writes a reviewed row for them, and it is named and documented so nobody mistakes it for
# evidence that a review happened. It lives in tests/ and is reachable only from here; the
# production seed in src/pipe/registry.py is untouched by it.
#
# A test that is about the gate's refusal asks for the "no_stand_in_terms" marker and gets the
# production state instead.
STAND_IN_REVIEW_REF: str = "test stand-in: no owner review has happened for this provider"


@pytest.fixture(autouse=True)
def stand_in_terms_review_for_the_suite(request):
    """Seeds a reviewed terms row so the live-path tests can exercise the path, not the gate.

    The connection is resolved inside the body rather than declared, so a test marked
    no_stand_in_terms never builds the seeded fixture at all. Declaring it would create the seeded
    database before the marker was read, which is how the empty-registry test got a seeded one.
    """
    if "no_stand_in_terms" in request.keywords:
        return
    # Only a test that uses the seeded database gets the stand-in. Resolving "conn" for a test that
    # asked only for "dsn" would create and migrate a database that test is about to migrate itself,
    # which is how the populated-migration tests started seeing nothing to apply.
    if "conn" not in request.fixturenames:
        return
    conn = request.getfixturevalue("conn")
    from datetime import date

    from pipe import terms
    from pipe.ids import stable_id
    # Every provider this database has, not only the two the seed writes: a test that adds a
    # provider of its own gets the same stand-in, so the gate is exercised on the path rather than
    # refusing a provider the test invented.
    for provider_row in db.q(conn, "SELECT id FROM provider ORDER BY id"):
        provider_id = provider_row["id"]
        row = terms.current(conn, provider_id)
        if row is None:
            seed_stand_in_terms(conn, provider_id)
            continue
        if row["owner_review_ref"]:
            continue
        db.x(conn, "UPDATE provider_terms SET superseded_on = %s "
                   "WHERE provider_id = %s AND superseded_on IS NULL",
             (row["reviewed_on"], provider_id))
        db.x(conn, """
            INSERT INTO provider_terms (id, provider_id, terms_url, reviewed_on, reviewed_by,
                                        allowed_data_classes, training_terms, retention_terms,
                                        quota_terms, record_path, record_commit, record_sha256,
                                        owner_review_ref, owner_reviewed_on)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (stable_id("standin-terms", provider_id), provider_id, row["terms_url"], row["reviewed_on"],
             row["reviewed_by"], row["allowed_data_classes"], row["training_terms"],
             row["retention_terms"], row["quota_terms"], row["record_path"],
             row["record_commit"], row["record_sha256"], STAND_IN_REVIEW_REF, date.today()))


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "no_stand_in_terms: run against the production state, where every seeded terms row is a "
        "draft and the gate refuses it")

def seed_stand_in_terms(conn, provider_id: str, *, terms_url: str = "https://example.invalid/terms",
                        allowed_data_classes=("synthetic", "public")) -> None:
    """A reviewed terms row for a provider a test creates itself.

    Same stand-in as the autouse fixture above, for the tests that add a provider of their own: the
    review reference says in words that no owner review happened, and the row is bound to the
    committed provider-terms fixture so the drift check has something real to hash. Never reachable
    from the production seed.
    """
    from datetime import date

    from pipe import terms
    from pipe.ids import stable_id

    commit, sha = terms.binding("fixtures/provider_terms.json")
    db.x(conn, """
        INSERT INTO provider_terms (id, provider_id, terms_url, reviewed_on, reviewed_by,
                                    allowed_data_classes, training_terms, retention_terms,
                                    quota_terms, record_path, record_commit, record_sha256,
                                    owner_review_ref, owner_reviewed_on)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (provider_id) WHERE superseded_on IS NULL DO NOTHING
        """,
        (stable_id("standin-terms", provider_id), provider_id, terms_url, date(2026, 12, 11),
         "build-side", list(allowed_data_classes),
         "stand-in: this provider is created by a test and no terms were read for it",
         "stand-in: nothing was read, so nothing is claimed about retention",
         "stand-in: no quota was measured", "fixtures/provider_terms.json", commit, sha,
         STAND_IN_REVIEW_REF, date(2026, 12, 11)))


@pytest.fixture()
def m3_evidence(request):
    """Opt-in JSON sidecars from the actual evidence drives, never inputs to their assertions."""
    import hashlib
    import json

    def save(kind, payload):
        folder = os.environ.get('PIPE_M3_EVIDENCE')
        if folder:
            directory = Path(folder)
            directory.mkdir(parents=True, exist_ok=True)
            suffix = hashlib.sha256(request.node.nodeid.encode()).hexdigest()[:12]
            (directory / f'{kind}-{suffix}.json').write_text(json.dumps({
                'test': request.node.nodeid, 'kind': kind, 'observations': payload,
            }, sort_keys=True, indent=2, default=str) + '\n')

    return save
