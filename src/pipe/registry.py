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
from .hashing import canonical_hash


def load_json(path: str | Path) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(Path(path).read_text(encoding="utf-8")))


def seed(conn: psycopg.Connection, catalog_path: str | Path | None = None,
         registry_path: str | Path | None = None) -> dict[str, int]:
    catalog = load_json(catalog_path or paths.fixtures_dir() / "catalog.json")
    registry = load_json(registry_path or paths.fixtures_dir() / "registry.json")
    counts = {"stage_def": 0, "gate_def": 0, "pack": 0, "pack_pair": 0,
              "provider": 0, "model_registry": 0, "stage_model_pin": 0}

    for stage in catalog["stages"]:
        db.x(
            conn,
            """
            INSERT INTO stage_def (key, ord, tier, gate_set, needs_approval, approval_role,
                                   max_inner_repairs, max_outer_rounds, title, version)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 1)
            ON CONFLICT (key) DO UPDATE SET
                ord = EXCLUDED.ord, tier = EXCLUDED.tier, gate_set = EXCLUDED.gate_set,
                needs_approval = EXCLUDED.needs_approval, approval_role = EXCLUDED.approval_role,
                max_inner_repairs = EXCLUDED.max_inner_repairs,
                max_outer_rounds = EXCLUDED.max_outer_rounds, title = EXCLUDED.title
            """,
            (stage["key"], stage["ord"], stage["tier"], stage["gate_set"], stage["needs_approval"],
             stage["approval_role"], stage["max_inner_repairs"], stage["max_outer_rounds"], stage["title"]),
        )
        counts["stage_def"] += 1

    thresholds = registry.get("gate_thresholds", {})
    for gate in catalog["gates"]:
        # gate_def (id, version) is immutable (M1 review D-21). Seeding inserts a
        # definition once and then checks it: a changed definition needs a new version
        # and a reason in the catalog, not a silent rewrite of an approved one.
        command = f"pipe-gate {gate['id']} --stage {gate['stage_key']}"
        thresholds_json = json.dumps(thresholds.get(gate["id"], gate.get("thresholds", {})), sort_keys=True)
        db.x(
            conn,
            """
            INSERT INTO gate_def (id, version, stage_key, pack_id, name, command, parser, blocking, thresholds_json)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id, version) DO NOTHING
            """,
            (gate["id"], gate["version"], gate["stage_key"], None, gate["name"],
             command, "json", gate["blocking"], thresholds_json),
        )
        stored = db.q1(conn, "SELECT * FROM gate_def WHERE id = %s AND version = %s",
                       (gate["id"], gate["version"]))
        assert stored is not None
        expected = {"stage_key": gate["stage_key"], "name": gate["name"], "command": command,
                    "parser": "json", "blocking": gate["blocking"],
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
                kind = EXCLUDED.kind, name = EXCLUDED.name, version = EXCLUDED.version,
                status = EXCLUDED.status, manifest_hash = EXCLUDED.manifest_hash,
                certified_at = EXCLUDED.certified_at, manifest_json = EXCLUDED.manifest_json
            """,
            (pack["id"], pack["kind"], pack["name"], pack["version"], pack["status"],
             canonical_hash(manifest), pack.get("certified_at"), json.dumps(manifest, sort_keys=True)),
        )
        counts["pack"] += 1

    for pair in registry["pairs"]:
        db.x(
            conn,
            """
            INSERT INTO pack_pair (frontend_pack_id, backend_pack_id, certified_at, cert_run_id)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (frontend_pack_id, backend_pack_id) DO UPDATE SET
                certified_at = EXCLUDED.certified_at, cert_run_id = EXCLUDED.cert_run_id
            """,
            (pair["frontend"], pair["backend"], pair["certified_at"], pair["cert_run_id"]),
        )
        counts["pack_pair"] += 1

    for provider in registry["providers"]:
        db.x(
            conn,
            """
            INSERT INTO provider (id, name, allowed_data_classes, terms_url, terms_checked_on, status)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                name = EXCLUDED.name, allowed_data_classes = EXCLUDED.allowed_data_classes,
                terms_url = EXCLUDED.terms_url, terms_checked_on = EXCLUDED.terms_checked_on,
                status = EXCLUDED.status
            """,
            (provider["id"], provider["name"], provider["allowed_data_classes"],
             provider["terms_url"], provider.get("terms_checked_on"), provider.get("status", "proposed")),
        )
        counts["provider"] += 1

    for model in registry["models"]:
        db.x(
            conn,
            """
            INSERT INTO model_registry (id, tier, provider_id, model_id, family, context_tokens,
                                        supports_json_schema, enabled, checked_on)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                tier = EXCLUDED.tier, provider_id = EXCLUDED.provider_id, model_id = EXCLUDED.model_id,
                family = EXCLUDED.family, context_tokens = EXCLUDED.context_tokens,
                supports_json_schema = EXCLUDED.supports_json_schema, enabled = EXCLUDED.enabled,
                checked_on = EXCLUDED.checked_on
            """,
            (model["id"], model["tier"], model["provider_id"], model["model_id"], model["family"],
             model.get("context_tokens"), model.get("supports_json_schema", False),
             model.get("enabled", True), model.get("checked_on")),
        )
        counts["model_registry"] += 1

    for stage_key, pins in registry["stage_pins"].items():
        for role in ("author", "critic"):
            if role not in pins:
                continue
            db.x(
                conn,
                """
                INSERT INTO stage_model_pin (stage_key, role, tier, primary_model_id, fallback_model_ids)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (stage_key, role) DO UPDATE SET
                    tier = EXCLUDED.tier, primary_model_id = EXCLUDED.primary_model_id,
                    fallback_model_ids = EXCLUDED.fallback_model_ids
                """,
                (stage_key, role, pins[role]["tier"], pins[role]["model_id"], pins[role].get("fallbacks", [])),
            )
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
        SELECT p.*, m.provider_id, m.model_id, m.family, m.tier AS model_tier
          FROM stage_model_pin p JOIN model_registry m ON m.id = p.primary_model_id
         WHERE p.stage_key = %s AND p.role = %s
        """,
        (stage_key, role),
    )
