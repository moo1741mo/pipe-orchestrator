"""Change requests: recorded, with the impact they would have (plan section 2.6)."""
from __future__ import annotations

import json
from typing import Any

import psycopg

from . import db, events, invalidation, projects
from .ids import stable_id


class ChangeRequestError(RuntimeError):
    pass


def add(conn: psycopg.Connection, project_ref: str, *, origin_stage_key: str, description: str,
        actor: str = "operator") -> dict[str, Any]:
    project = projects.require_project(conn, project_ref)
    origin = projects.stage_row(conn, project["id"], origin_stage_key)
    produced = db.q(
        conn,
        """
        SELECT DISTINCT v.id, v.artifact_id
          FROM artifact_version v
          JOIN attempt a ON a.id = v.produced_by_attempt_id
         WHERE a.stage_id = %s
        """,
        (origin["id"],),
    )
    impacted: list[str] = []
    for row in produced:
        for version_id in invalidation.downstream_versions(conn, row["artifact_id"]):
            owner = db.q1(
                conn,
                "SELECT s.stage_key FROM artifact_version v "
                "JOIN attempt a ON a.id = v.produced_by_attempt_id "
                "JOIN stage s ON s.id = a.stage_id WHERE v.id = %s",
                (version_id,),
            )
            if owner and owner["stage_key"] not in impacted:
                impacted.append(owner["stage_key"])
    impact = {"stale_stages": sorted(impacted), "artifact_versions": len(produced)}
    cr_id = stable_id("change_request", project["id"], origin_stage_key, description)
    db.x(
        conn,
        """
        INSERT INTO change_request (id, project_id, origin_stage_key, description, impact_json)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (id) DO UPDATE SET description = EXCLUDED.description,
            impact_json = EXCLUDED.impact_json
        """,
        (cr_id, project["id"], origin_stage_key, description, json.dumps(impact, sort_keys=True)),
    )
    events.log_event(conn, actor, "change_request.added",
                     {"origin": origin_stage_key, "impact": impact},
                     project_id=project["id"], stage_id=origin["id"])
    saved = db.q1(conn, "SELECT * FROM change_request WHERE id = %s", (cr_id,))
    assert saved is not None
    return saved


def decide(conn: psycopg.Connection, cr_id: str, *, decision: str, decided_by: str,
           actor: str = "operator") -> dict[str, Any]:
    if decision not in ("loop_back", "new_project", "rejected"):
        raise ChangeRequestError(f"unknown decision {decision!r}")
    row = db.q1(conn, "SELECT * FROM change_request WHERE id::text = %s", (cr_id,))
    if row is None:
        raise ChangeRequestError(f"no change request {cr_id}")
    db.x(
        conn,
        "UPDATE change_request SET decision = %s, decided_by = %s, decided_at = now() WHERE id = %s",
        (decision, decided_by, row["id"]),
    )
    events.log_event(conn, actor, "change_request.decided",
                     {"change_request": cr_id, "decision": decision, "by": decided_by},
                     project_id=row["project_id"])
    updated = db.q1(conn, "SELECT * FROM change_request WHERE id = %s", (row["id"],))
    if updated is None:
        raise ChangeRequestError(f"change request {cr_id} disappeared")
    return updated


def list_for(conn: psycopg.Connection, project_id: str) -> list[dict[str, Any]]:
    return db.q(conn, "SELECT * FROM change_request WHERE project_id = %s ORDER BY created_at",
                (project_id,))
