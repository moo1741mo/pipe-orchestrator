"""Invalidation: an upstream change makes downstream work stale (plan section 2.6).

Artifacts record ``derived_from`` edges. When a new version of an upstream artifact
appears, every downstream version derived from an older version of it (transitively)
becomes ``stale``, and any stage that had already reached review or approval moves to
``invalidated``. Nothing downstream proceeds until it is re-run, or the owner records
that the change does not affect it.
"""
from __future__ import annotations

from typing import Any

import psycopg

from . import artifacts, db, events, state

# D-44d: a stage that is mid-run holds the same stale inputs as one already reviewed, so
# the cascade reaches it too. It used to stop at the review states, which left a running
# stage building on a version that had already been superseded.
AFFECTED_STATES = {
    "approved", "passed", "awaiting_approval", "in_review",
    "authoring", "gating", "repairing",
}


def downstream_versions(conn: psycopg.Connection, artifact_id: str,
                        new_version_id: str | None = None) -> list[str]:
    """Every version derived, directly or transitively, from this artifact.

    ``new_version_id`` is excluded when it is the version that just changed: the new
    version is the change, not something made stale by it.
    """
    rows = db.q(
        conn,
        """
        WITH RECURSIVE down(id) AS (
            SELECT e.to_version_id
              FROM artifact_edge e
             WHERE e.from_version_id IN (
                   SELECT id FROM artifact_version
                    WHERE artifact_id = %s AND (%s::uuid IS NULL OR id <> %s::uuid))
            UNION
            SELECT e.to_version_id
              FROM artifact_edge e JOIN down d ON e.from_version_id = d.id
        )
        SELECT DISTINCT id::text AS id FROM down
        """,
        (artifact_id, new_version_id, new_version_id),
    )
    return [row["id"] for row in rows]


def propagate(
    conn: psycopg.Connection,
    *,
    project_id: str,
    artifact_id: str,
    new_version_id: str,
    actor: str = "orchestrator",
) -> dict[str, Any]:
    stale_ids = downstream_versions(conn, artifact_id, new_version_id)
    marked: list[dict[str, Any]] = []
    for version_id in stale_ids:
        version = db.q1(conn, "SELECT * FROM artifact_version WHERE id = %s", (version_id,))
        if version is None or version["status"] == "stale":
            continue
        artifacts.set_status(conn, version_id, "stale")
        marked.append({"id": version_id, "version_no": version["version_no"]})

    owners = db.q(
        conn,
        """
        SELECT DISTINCT s.id, s.stage_key, s.state
          FROM artifact_version v
          JOIN attempt at ON at.id = v.produced_by_attempt_id
          JOIN stage s ON s.id = at.stage_id
         WHERE v.id = ANY(%s)
         ORDER BY s.stage_key
        """,
        (stale_ids,),
    ) if stale_ids else []

    # The stage that produced the older versions is affected too: its own artifact
    # changed under it, so its bundle and any approval no longer match.
    producer_stages = db.q(
        conn,
        """
        SELECT DISTINCT s.id, s.stage_key, s.state
          FROM artifact_version v
          JOIN attempt at ON at.id = v.produced_by_attempt_id
          JOIN stage s ON s.id = at.stage_id
         WHERE v.artifact_id = %s AND v.id <> %s
        """,
        (artifact_id, new_version_id),
    )
    owners = list(owners) + [row for row in producer_stages
                             if row["id"] not in {o["id"] for o in owners}]

    invalidated: list[str] = []
    for owner in owners:
        if owner["state"] not in AFFECTED_STATES:
            continue
        stage = db.q1(conn, "SELECT * FROM stage WHERE id = %s", (owner["id"],))
        assert stage is not None
        state.transition(
            conn,
            stage,
            "invalidated",
            actor=actor,
            reason=f"upstream artifact changed ({len(stale_ids)} downstream versions stale)",
            ctx={"stale_versions": stale_ids,
                 "upstream_change": {"artifact_id": artifact_id, "new_version_id": new_version_id},
                 "reason": "artifact changed under this stage"},
        )
        invalidated.append(owner["stage_key"])

    if marked or invalidated:
        events.log_event(
            conn,
            actor,
            "artifacts.invalidated",
            {"artifact_id": artifact_id, "new_version_id": new_version_id,
             "stale_versions": len(marked), "invalidated_stages": invalidated},
            project_id=project_id,
        )
    return {"stale_versions": [m["id"] for m in marked], "invalidated_stages": invalidated}


def acknowledge_change(conn: psycopg.Connection, stage: dict[str, Any], *, actor: str,
                       note: str) -> dict[str, Any]:
    """The owner records that an upstream change does not affect this stage, and it re-runs."""
    if stage["state"] != "invalidated":
        raise state.TransitionRefused(f"{stage['stage_key']} is {stage['state']}, not invalidated")
    events.log_event(
        conn,
        actor,
        "stage.change_acknowledged",
        {"stage": stage["stage_key"], "note": note},
        project_id=stage["project_id"],
        stage_id=stage["id"],
    )
    return state.transition(conn, stage, "ready", actor=actor, reason="change acknowledged by owner")
