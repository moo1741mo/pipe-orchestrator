"""Registry: packs, certified pairs, stage definitions, gate definitions, models.

Seeded from ``fixtures/catalog.json`` (extracted from the plan) and
``fixtures/registry.json`` (packs, providers, stub models, stage pins). The
orchestrator itself knows no ecosystem: it reads manifests.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import psycopg

from . import db, paths
from . import terms as terms_mod
from .hashing import canonical_hash
from .pgvalues import as_list


def _as_date(value: Any) -> Any:
    """A date fixture string as the date the database returns."""
    if value is None or not isinstance(value, str):
        return value
    from datetime import date

    return date.fromisoformat(value)


def _as_datetime(value: Any) -> Any:
    """A timestamptz fixture string as the datetime the database returns."""
    if value is None or not isinstance(value, str):
        return value
    from datetime import datetime

    return datetime.fromisoformat(value)


def _comparable(value: Any) -> Any:
    """A column value in the form the fixture writes it, for an equality check.

    Only an array is normalised, and only an array column is ever compared as a list: a scalar
    column keeps its own type. An array arrives as its text form ``{synthetic,public}`` while the
    fixture holds a list, so the two are made comparable. A timestamp arrives as a datetime and the
    fixture holds a date string, and those are compared as themselves; running every column through
    the array parser turned the datetime into a string in a different format and made a matching
    row look like a policy change.
    """
    if isinstance(value, (list, tuple, set)):
        return as_list(value)
    if isinstance(value, str) and value.startswith("{"):
        return as_list(value)
    return value


def _verify_policy(conn: psycopg.Connection, *, table: str, key: dict[str, Any],
                   expected: dict[str, Any], command: str) -> None:
    """Refuse a seed that would have to overwrite an owner-only column (D-29).

    The seed inserts these rows and then checks them. It never rewrites a boundary: a
    provider's allowed data classes and status, a pack's certification, a stage's
    approval rule and round limits are the owner's to set, by hand, through
    ``pipe policy``, which writes an audit event. A fixture that disagrees with the
    database is an error, not an update.
    """
    where = " AND ".join(f"{column} = %s" for column in key)
    row = db.q1(conn, f"SELECT * FROM {table} WHERE {where}", tuple(key.values()))
    assert row is not None
    differing = sorted(column for column, value in expected.items()
                       if _comparable(row[column]) != _comparable(value))
    if differing:
        raise RuntimeError(
            f"{table} {key} differs from the fixture in {differing}; these columns are owner-only. "
            f"Change them with `{command}` (which records an audit event and a reason), or correct "
            f"the fixture.")


def _has_column(conn: psycopg.Connection, table: str, column: str) -> bool:
    row = db.q1(
        conn,
        "SELECT 1 AS present FROM information_schema.columns "
        "WHERE table_name = %s AND column_name = %s",
        (table, column),
    )
    return row is not None


def load_json(path: str | Path) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(Path(path).read_text(encoding="utf-8")))


# The fixture a seed reads when the caller names none. A test suite points it at a copy
# whose stage pins are the local slots, because the shipped fixture pins every stage to
# the activated provider and a test database must never be able to build a live adapter.
DEFAULT_REGISTRY_PATH: Path | None = None


def _terms_row_id(row: dict[str, Any]) -> str:
    from .ids import stable_id
    return stable_id("terms", row["provider"], row["reviewed_on"])


def seed(conn: psycopg.Connection, catalog_path: str | Path | None = None,
         registry_path: str | Path | None = None) -> dict[str, int]:
    catalog = load_json(catalog_path or paths.fixtures_dir() / "catalog.json")
    registry = load_json(registry_path or DEFAULT_REGISTRY_PATH
                         or paths.fixtures_dir() / "registry.json")
    counts = {"stage_def": 0, "gate_def": 0, "pack": 0, "pack_pair": 0,
              "provider": 0, "model_registry": 0, "stage_model_pin": 0}

    for stage in catalog["stages"]:
        db.x(
            conn,
            """
            INSERT INTO stage_def (key, ord, tier, gate_set, needs_approval, approval_role,
                                   max_inner_repairs, max_outer_rounds, title, version)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 1)
            ON CONFLICT (key) DO NOTHING
            """,
            (stage["key"], stage["ord"], stage["tier"], stage["gate_set"], stage["needs_approval"],
             stage["approval_role"], stage["max_inner_repairs"], stage["max_outer_rounds"],
             stage["title"]),
        )
        # 0018 adds answer_tokens. A test that builds a database at an older migration level and
        # seeds it on purpose must not name a column that does not exist yet, so the declared value
        # is written only once the column is there.
        if _has_column(conn, "stage_def", "answer_tokens"):
            db.x(
                conn,
                "UPDATE stage_def SET answer_tokens = %s WHERE key = %s",
                (stage.get("answer_tokens"), stage["key"]),
            )
        if _has_column(conn, "stage_def", "reasoning_effort"):
            db.x(
                conn,
                "UPDATE stage_def SET reasoning_effort = %s WHERE key = %s",
                (stage.get("reasoning_effort"), stage["key"]),
            )
        # D-29 and D-40b: the seed inserts a stage once. Its approval rule and round
        # limits are the owner's; its order, tier and gate set are what the pipeline
        # version means, and a change to those is a new version, not a fixture rewrite.
        _verify_policy(
            conn, table="stage_def", key={"key": stage["key"]},
            expected={"needs_approval": stage["needs_approval"],
                      "approval_role": stage["approval_role"],
                      "max_inner_repairs": stage["max_inner_repairs"],
                      "max_outer_rounds": stage["max_outer_rounds"]},
            command=f"pipe policy set-stage-limits {stage['key']} ...")
        _verify_policy(
            conn, table="stage_def", key={"key": stage["key"]},
            expected={"ord": stage["ord"], "tier": stage["tier"],
                      "gate_set": stage["gate_set"], "title": stage["title"]},
            command="a new stage definition version (ord, tier, gate set and title are "
                    "part of what the pipeline version means)")
        counts["stage_def"] += 1

    thresholds = registry.get("gate_thresholds", {})
    for gate in catalog["gates"]:
        # gate_def (id, version) is immutable (M1 review D-21). Seeding inserts a
        # definition once and then checks it: a changed definition needs a new version
        # and a reason in the catalog, not a silent rewrite of an approved one.
        declared = gate.get("command")
        if declared:
            command = json.dumps(list(declared), separators=(",", ":"))
            parser = gate.get("parser", "json")
        else:
            command = f"pipe-gate {gate['id']} --stage {gate['stage_key']}"
            parser = "json"
        thresholds_json = json.dumps(thresholds.get(gate["id"], gate.get("thresholds", {})), sort_keys=True)
        db.x(
            conn,
            """
            INSERT INTO gate_def (id, version, stage_key, pack_id, name, command, parser, blocking, thresholds_json)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id, version) DO NOTHING
            """,
            (gate["id"], gate["version"], gate["stage_key"], None, gate["name"],
             command, parser, gate["blocking"], thresholds_json),
        )
        stored = db.q1(conn, "SELECT * FROM gate_def WHERE id = %s AND version = %s",
                       (gate["id"], gate["version"]))
        assert stored is not None
        expected = {"stage_key": gate["stage_key"], "name": gate["name"], "command": command,
                    "parser": parser, "blocking": gate["blocking"],
                    "thresholds_json": json.loads(thresholds_json)}
        actual = {"stage_key": stored["stage_key"], "name": stored["name"],
                  "command": stored["command"], "parser": stored["parser"],
                  "blocking": stored["blocking"], "thresholds_json": stored["thresholds_json"]}
        if actual != expected:
            differing = sorted(key for key in expected if expected[key] != actual[key])
            raise RuntimeError(
                f"gate_def {gate['id']} v{gate['version']} in the database differs from the catalog "
                f"in {differing}; definitions are immutable, so bump the version in "
                f"fixtures/catalog.json and record the reason")
        counts["gate_def"] += 1

    for pack in registry["packs"]:
        manifest = pack.get("manifest", {})
        db.x(
            conn,
            """
            INSERT INTO pack (id, kind, name, version, status, manifest_hash, certified_at, manifest_json)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                name = EXCLUDED.name, version = EXCLUDED.version,
                manifest_hash = EXCLUDED.manifest_hash, manifest_json = EXCLUDED.manifest_json
            """,
            (pack["id"], pack["kind"], pack["name"], pack["version"], pack["status"],
             canonical_hash(manifest), pack.get("certified_at"), json.dumps(manifest, sort_keys=True)),
        )
        # D-29: a pack's certification is a record of a run, not a fixture value to
        # rewrite on every seed.
        _verify_policy(
            conn, table="pack", key={"id": pack["id"]},
            expected={"kind": pack["kind"], "status": pack["status"],
                      "certified_at": _as_datetime(pack.get("certified_at"))},
            command=f"pipe policy set-pack-certification {pack['id']} ...")
        counts["pack"] += 1

    for pair in registry["pairs"]:
        db.x(
            conn,
            """
            INSERT INTO pack_pair (frontend_pack_id, backend_pack_id, certified_at, cert_run_id)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (frontend_pack_id, backend_pack_id) DO NOTHING
            """,
            (pair["frontend"], pair["backend"], pair["certified_at"], pair["cert_run_id"]),
        )
        # D-40b: a pair's certification is the record of a run. The seed inserts it once.
        _verify_policy(
            conn, table="pack_pair",
            key={"frontend_pack_id": pair["frontend"], "backend_pack_id": pair["backend"]},
            expected={"certified_at": _as_datetime(pair["certified_at"]),
                      "cert_run_id": pair["cert_run_id"]},
            command="a recorded pair-certification run (the fixture is the record; correct it "
                    "rather than letting a seed rewrite a certification)")
        counts["pack_pair"] += 1

    for provider in registry["providers"]:
        db.x(
            conn,
            """
            INSERT INTO provider (id, name, allowed_data_classes, terms_url, terms_checked_on, status)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                name = EXCLUDED.name, terms_url = EXCLUDED.terms_url,
                terms_checked_on = EXCLUDED.terms_checked_on
            """,
            (provider["id"], provider["name"], provider["allowed_data_classes"],
             provider["terms_url"], provider.get("terms_checked_on"), provider.get("status", "proposed")),
        )
        # D-29 and plan rule 9: which data a provider may see, and whether it is active,
        # are the owner's decisions, by hand, with an audit event.
        _verify_policy(
            conn, table="provider", key={"id": provider["id"]},
            expected={"allowed_data_classes": provider["allowed_data_classes"],
                      "status": provider.get("status", "proposed")},
            command=f"pipe policy set-provider-classes {provider['id']} ... / "
                    f"pipe policy set-provider-status {provider['id']} ...")
        counts["provider"] += 1

    # A model's own terms arrived with migration 0026, and a seed run against an older schema
    # cannot carry them: the columns are written when the schema has them and left out when it does
    # not, the same way stage_def's later columns are handled. The pin-time check in src/pipe/pins.py
    # is what refuses a model whose terms are missing, so an older schema fails there rather than
    # passing quietly.
    model_terms = _has_column(conn, "model_registry", "terms_reference")
    # The terms rows: one per provider, bound to the record it cites, inserted as drafts. The gate
    # refuses a draft, which is the point: a row exists so the questions are asked, and the owner's
    # review is what makes it usable. Nothing here invents a review.
    terms_fixture = paths.fixtures_dir() / "provider_terms.json"
    if terms_fixture.exists() and _has_column(conn, "provider_terms", "owner_review_ref"):
        for row in load_json(terms_fixture)["rows"]:
            commit, sha = terms_mod.binding(row["record_path"])
            # A row may carry a recorded review, and the seed writes it only when the fixture names
            # the record it came from. That is the difference between a seed applying a review
            # somebody gave and a seed inventing one: a reference to a document that is not in the
            # tree is refused here rather than written, and a row with no reference stays the draft
            # it is.
            review_ref = row.get("owner_review_ref")
            review_on = row.get("owner_reviewed_on")
            if review_ref and not (paths.ROOT / str(review_ref)).is_file():
                raise RuntimeError(
                    f"the terms row for {row['provider']!r} cites the review record {review_ref!r}, "
                    "which is not in this tree: a review nobody can read is not a review")
            if review_ref and not review_on:
                raise RuntimeError(
                    f"the terms row for {row['provider']!r} cites {review_ref!r} with no review "
                    "date, so nobody can tell when the review it names was made")
            db.x(
                conn,
                """
                INSERT INTO provider_terms (id, provider_id, terms_url, reviewed_on, reviewed_by,
                                            allowed_data_classes, training_terms, retention_terms,
                                            quota_terms, record_path, record_commit, record_sha256,
                                            owner_review_ref, owner_reviewed_on)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (provider_id) WHERE superseded_on IS NULL DO NOTHING
                """,
                (_terms_row_id(row), row["provider"],
                 row["terms_url"], row["reviewed_on"], row["reviewed_by"],
                 row["allowed_data_classes"], row["training_terms"], row["retention_terms"],
                 row["quota_terms"], row["record_path"], commit, sha,
                 review_ref, review_on),
            )

    for model in registry["models"]:
        columns = ["id", "tier", "provider_id", "model_id", "family", "context_tokens",
                   "supports_json_schema", "enabled", "checked_on", "capabilities"]
        values = [model["id"], model["tier"], model["provider_id"], model["model_id"],
                             model["family"], model.get("context_tokens"),
                             model.get("supports_json_schema", False), model.get("enabled", True),
                             model.get("checked_on"), model.get("capabilities", ["json_schema"])]
        if model_terms:
            columns += ["terms_reference", "terms_source", "terms_checked_on"]
            values += [model.get("terms_reference"), model.get("terms_source"),
                       model.get("terms_checked_on")]
        db.x(
            conn,
            f"""
            INSERT INTO model_registry ({", ".join(columns)})
            VALUES ({", ".join(["%s"] * len(values))})
            ON CONFLICT (id) DO NOTHING
            """,
            tuple(values),
        )
        # D-40b: which provider a model belongs to, its family and tier, and whether it is
        # enabled are registry facts. The seed inserts the row once and checks it: a
        # fixture that re-parents a model to another provider, or re-enables a disabled
        # one, is refused instead of quietly applied.
        _verify_policy(
            conn, table="model_registry", key={"id": model["id"]},
            expected={"tier": model["tier"], "provider_id": model["provider_id"],
                      "model_id": model["model_id"], "family": model["family"],
                      "context_tokens": model.get("context_tokens"),
                      "supports_json_schema": model.get("supports_json_schema", False),
                      "enabled": model.get("enabled", True)},
            command="a corrected fixtures/registry.json (a model's provider, family, tier and "
                    "enabled flag are inserted once, never re-written by a seed)")
        counts["model_registry"] += 1

    # a pin's provenance arrived with migration 0026, for the same reason as the model's terms
    pin_provenance = _has_column(conn, "stage_model_pin", "record_path")
    for stage_key, pins in registry["stage_pins"].items():
        for role in ("author", "critic"):
            if role not in pins:
                continue
            columns = ["stage_key", "role", "tier", "primary_model_id", "fallback_model_ids",
                       "pinned_on", "capabilities"]
            values = [stage_key, role, pins[role]["tier"], pins[role]["model_id"],
                                 pins[role].get("fallbacks", []), pins[role]["pinned_on"],
                                 pins[role].get("capabilities", ["json_schema"])]
            if pin_provenance:
                columns += ["record_path", "basis"]
                values += [pins[role]["record_path"], pins[role]["basis"]]
            db.x(
                conn,
                f"""
                INSERT INTO stage_model_pin ({", ".join(columns)})
                VALUES ({", ".join(["%s"] * len(values))})
                ON CONFLICT (stage_key, role) DO NOTHING
                """,
                tuple(values),
            )
            # D-40b: which model a stage's author runs on is a pin, not a fixture value to
            # be re-applied on every seed. The provenance is part of the pin for the same reason:
            # a seed that re-points a pin at another record would be making a decision.
            _verify_policy(
                conn, table="stage_model_pin", key={"stage_key": stage_key, "role": role},
                expected={"tier": pins[role]["tier"], "primary_model_id": pins[role]["model_id"],
                          "fallback_model_ids": pins[role].get("fallbacks", []),
                          "pinned_on": _as_date(pins[role]["pinned_on"]),
                          **({"record_path": pins[role]["record_path"],
                              "basis": pins[role]["basis"]} if pin_provenance else {})},
                command="a corrected fixtures/registry.json (a stage pin is inserted once)")
            counts["stage_model_pin"] += 1

    return counts


def stage_defs(conn: psycopg.Connection) -> list[dict[str, Any]]:
    return db.q(conn, "SELECT * FROM stage_def ORDER BY ord")


def stage_def(conn: psycopg.Connection, key: str) -> dict[str, Any]:
    row = db.q1(conn, "SELECT * FROM stage_def WHERE key = %s", (key,))
    if row is None:
        raise KeyError(f"unknown stage {key!r}")
    return row


def gate_defs_for_stage(conn: psycopg.Connection, stage_key: str) -> list[dict[str, Any]]:
    return db.q(conn, "SELECT * FROM gate_def WHERE stage_key = %s ORDER BY id", (stage_key,))


def pack(conn: psycopg.Connection, pack_id: str) -> dict[str, Any] | None:
    return db.q1(conn, "SELECT * FROM pack WHERE id = %s", (pack_id,))


def pair_certified(conn: psycopg.Connection, frontend: str, backend: str) -> bool:
    row = db.q1(
        conn,
        "SELECT 1 FROM pack_pair WHERE frontend_pack_id = %s AND backend_pack_id = %s",
        (frontend, backend),
    )
    return row is not None


def model_pin(conn: psycopg.Connection, stage_key: str, role: str) -> dict[str, Any] | None:
    return db.q1(
        conn,
        """
        SELECT p.*, m.provider_id, m.model_id, m.family, m.context_tokens, m.tier AS model_tier
          FROM stage_model_pin p JOIN model_registry m ON m.id = p.primary_model_id
         WHERE p.stage_key = %s AND p.role = %s
        """,
        (stage_key, role),
    )
