"""Projects, their stage rows and the run preconditions.

Release 1 is operator-driven: a person creates a project, runs each stage, records
the review and records the approval (plan section 2.5).
"""
from __future__ import annotations

from typing import Any

import psycopg

from . import PIPELINE_VERSION, db, events, registry
from .ids import stable_id


class ProjectError(RuntimeError):
    pass


def create_project(
    conn: psycopg.Connection,
    *,
    name: str,
    data_class: str,
    frontend_pack_id: str,
    backend_pack_id: str,
    pipeline_version: str = PIPELINE_VERSION,
    actor: str = "operator",
    stages: list[str] | None = None,
) -> dict[str, Any]:
    """Create a project and its stage rows.

    ``stages`` limits the rows to the named stage keys, in pipeline order. The M1 gate
    project uses it to hold only its own stage: a gate stage has no client pipeline
    around it, so it must not inherit one.
    """
    for pack_id, expected_kind in ((frontend_pack_id, "frontend"), (backend_pack_id, "backend")):
        pack = registry.pack(conn, pack_id)
        if pack is None:
            raise ProjectError(f"unknown pack {pack_id!r}")
        if pack["kind"] != expected_kind:
            raise ProjectError(f"pack {pack_id!r} is a {pack['kind']} pack, expected {expected_kind}")
        if pack["status"] != "available":
            raise ProjectError(f"pack {pack_id!r} is {pack['status']}, not available")
    if not registry.pair_certified(conn, frontend_pack_id, backend_pack_id):
        raise ProjectError(f"pair {frontend_pack_id} + {backend_pack_id} is not certified")

    project_id = stable_id("project", name)
    db.x(
        conn,
        """
        INSERT INTO project (id, name, data_class, frontend_pack_id, backend_pack_id,
                             mobile_pack_id, pipeline_version)
        VALUES (%s, %s, %s, %s, %s, NULL, %s)
        """,
        (project_id, name, data_class, frontend_pack_id, backend_pack_id, pipeline_version),
    )
    stage_rows = registry.stage_defs(conn)
    if stages is not None:
        wanted = list(stages)
        stage_rows = [stage for stage in stage_rows if stage["key"] in wanted]
        stage_rows.sort(key=lambda stage: wanted.index(stage["key"]))
    for index, stage in enumerate(stage_rows):
        db.x(
            conn,
            """
            INSERT INTO stage (id, project_id, stage_key, state, outer_round, inner_repairs_used, escalation_level)
            VALUES (%s, %s, %s, %s, 1, 0, 0)
            """,
            (stable_id("stage", project_id, stage["key"]), project_id, stage["key"],
             "ready" if index == 0 else "pending"),
        )
    events.log_event(conn, actor, "project.created",
                     {"name": name, "data_class": data_class,
                      "frontend_pack_id": frontend_pack_id, "backend_pack_id": backend_pack_id},
                     project_id=project_id)
    project = get_project(conn, name)
    assert project is not None
    return project


def get_project(conn: psycopg.Connection, ref: str) -> dict[str, Any] | None:
    return db.q1(conn, "SELECT * FROM project WHERE name = %s OR id::text = %s", (ref, ref))


def require_project(conn: psycopg.Connection, ref: str) -> dict[str, Any]:
    project = get_project(conn, ref)
    if project is None:
        raise ProjectError(f"no project {ref!r}")
    return project


def stages(conn: psycopg.Connection, project_id: str) -> list[dict[str, Any]]:
    return db.q(
        conn,
        """
        SELECT s.*, d.ord, d.tier, d.gate_set, d.needs_approval, d.approval_role,
               d.max_inner_repairs, d.max_outer_rounds, d.title
          FROM stage s JOIN stage_def d ON d.key = s.stage_key
         WHERE s.project_id = %s ORDER BY d.ord
        """,
        (project_id,),
    )


def stage_row(conn: psycopg.Connection, project_id: str, stage_key: str) -> dict[str, Any]:
    row = db.q1(
        conn,
        """
        SELECT s.*, d.ord, d.tier, d.gate_set, d.needs_approval, d.approval_role,
               d.max_inner_repairs, d.max_outer_rounds, d.title
          FROM stage s JOIN stage_def d ON d.key = s.stage_key
         WHERE s.project_id = %s AND s.stage_key = %s
        """,
        (project_id, stage_key),
    )
    if row is None:
        raise ProjectError(f"project {project_id} has no stage {stage_key!r}")
    return row


def preconditions(conn: psycopg.Connection, project: dict[str, Any], stage_key: str) -> list[str]:
    """Everything plan section 2.5 requires before a stage may start.

    Predecessor stages approved, no stale input artifacts, the chosen pair is still
    certified, and the router has at least one provider allowed for this data class.
    """
    problems: list[str] = []
    current = stage_row(conn, project["id"], stage_key)
    for stage in stages(conn, project["id"]):
        if stage["ord"] < current["ord"] and stage["state"] != "approved":
            problems.append(f"predecessor {stage['stage_key']} is {stage['state']}, not approved")

    stale = db.q(
        conn,
        """
        SELECT a.logical_name, v.version_no
          FROM artifact_version v
          JOIN artifact a ON a.id = v.artifact_id
          JOIN attempt at ON at.id = v.produced_by_attempt_id
          JOIN stage s ON s.id = at.stage_id
          JOIN stage_def d ON d.key = s.stage_key
         WHERE a.project_id = %s AND v.status = 'stale' AND d.ord < %s
         ORDER BY a.logical_name
        """,
        (project["id"], current["ord"]),
    )
    for row in stale:
        problems.append(f"input artifact {row['logical_name']} v{row['version_no']} is stale")

    if not registry.pair_certified(conn, project["frontend_pack_id"], project["backend_pack_id"]):
        problems.append("the chosen pack pair is no longer certified")
    for pack_id in (project["frontend_pack_id"], project["backend_pack_id"]):
        pack = registry.pack(conn, pack_id)
        if pack is None or pack["status"] != "available":
            problems.append(f"pack {pack_id} is not available")

    allowed = db.q1(
        conn,
        """
        SELECT p.id, p.name
          FROM provider p JOIN model_registry m ON m.provider_id = p.id AND m.enabled
         WHERE %s = ANY (p.allowed_data_classes) AND p.status = 'active'
         ORDER BY p.id LIMIT 1
        """,
        (project["data_class"],),
    )
    if allowed is None:
        # D-29: a provider that is not active is not an allowed provider.
        problems.append(
            f"no active enabled provider is allowed for data class {project['data_class']}")
    return problems


def status(conn: psycopg.Connection, project: dict[str, Any]) -> dict[str, Any]:
    stage_rows = stages(conn, project["id"])
    bundles = db.q(
        conn,
        "SELECT stage_id, count(*) AS n FROM bundle GROUP BY stage_id",
    )
    bundle_counts = {row["stage_id"]: row["n"] for row in bundles}
    return {
        "project": {
            "id": project["id"],
            "name": project["name"],
            "data_class": project["data_class"],
            "frontend_pack_id": project["frontend_pack_id"],
            "backend_pack_id": project["backend_pack_id"],
            "pipeline_version": project["pipeline_version"],
        },
        "stages": [
            {
                "key": s["stage_key"],
                "ord": s["ord"],
                "state": s["state"],
                "outer_round": s["outer_round"],
                "inner_repairs_used": s["inner_repairs_used"],
                "bundles": bundle_counts.get(s["id"], 0),
            }
            for s in stage_rows
        ],
    }
