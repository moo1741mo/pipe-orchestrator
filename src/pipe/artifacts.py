"""Artifacts: immutable, content-addressed versions with derived_from edges.

An artifact is a logical name inside a project (``prd.json``, ``openapi.yaml``,
``src/orders/orders.service.ts``). Each change creates a new numbered version whose
parent is the version it replaces. Content never changes: the database refuses it
(see the trigger in the migration).
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import psycopg

from . import db
from .ids import stable_id
from .store import ArtifactStore

CODE_SUFFIXES = {".py", ".ts", ".tsx", ".js", ".jsx", ".sql", ".css", ".html", ".sh"}


def classify_kind(logical_name: str) -> str:
    suffix = "." + logical_name.rsplit(".", 1)[-1].lower() if "." in logical_name else ""
    return "code" if suffix in CODE_SUFFIXES else "doc"


def get_artifact(conn: psycopg.Connection, project_id: str, logical_name: str) -> dict[str, Any] | None:
    return db.q1(
        conn, "SELECT * FROM artifact WHERE project_id = %s AND logical_name = %s", (project_id, logical_name)
    )


def ensure_artifact(conn: psycopg.Connection, project_id: str, logical_name: str, kind: str) -> dict[str, Any]:
    existing = get_artifact(conn, project_id, logical_name)
    if existing:
        return existing
    artifact_id = stable_id("artifact", project_id, logical_name)
    db.x(
        conn,
        "INSERT INTO artifact (id, project_id, logical_name, kind) VALUES (%s, %s, %s, %s)",
        (artifact_id, project_id, logical_name, kind),
    )
    row = get_artifact(conn, project_id, logical_name)
    assert row is not None
    return row


def latest_version(conn: psycopg.Connection, artifact_id: str) -> dict[str, Any] | None:
    return db.q1(
        conn, "SELECT * FROM artifact_version WHERE artifact_id = %s ORDER BY version_no DESC LIMIT 1", (artifact_id,)
    )


def create_version(
    conn: psycopg.Connection,
    store: ArtifactStore,
    *,
    project_id: str,
    logical_name: str,
    content: str,
    attempt_id: str,
    status: str = "submitted",
    kind: str | None = None,
) -> dict[str, Any]:
    artifact = ensure_artifact(conn, project_id, logical_name, kind or classify_kind(logical_name))
    parent = latest_version(conn, artifact["id"])
    version_no = (parent["version_no"] + 1) if parent else 1
    digest, ref = store.put(content)
    version_id = stable_id("artifact_version", artifact["id"], version_no)
    db.x(
        conn,
        """
        INSERT INTO artifact_version (id, artifact_id, version_no, content_hash, storage_ref,
                                      parent_version_id, produced_by_attempt_id, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (version_id, artifact["id"], version_no, digest, ref,
         parent["id"] if parent else None, attempt_id, status),
    )
    if parent and parent["status"] in ("draft", "submitted", "approved"):
        set_status(conn, parent["id"], "superseded")
    row = db.q1(conn, "SELECT * FROM artifact_version WHERE id = %s", (version_id,))
    assert row is not None
    return row


def set_status(conn: psycopg.Connection, version_id: str, status: str) -> None:
    db.x(conn, "UPDATE artifact_version SET status = %s WHERE id = %s", (status, version_id))


def add_edge(conn: psycopg.Connection, upstream_version_id: str, downstream_version_id: str) -> None:
    if upstream_version_id == downstream_version_id:
        return
    db.x(
        conn,
        "INSERT INTO artifact_edge (from_version_id, to_version_id) VALUES (%s, %s) "
        "ON CONFLICT DO NOTHING",
        (upstream_version_id, downstream_version_id),
    )


def edges_from(conn: psycopg.Connection, version_ids: Iterable[str]) -> list[dict[str, Any]]:
    return db.q(
        conn,
        "SELECT from_version_id, to_version_id FROM artifact_edge WHERE from_version_id = ANY(%s)",
        (list(version_ids),),
    )


def describe(conn: psycopg.Connection, version_ids: Iterable[str]) -> list[dict[str, Any]]:
    """Version rows with the logical name, kind, project and the owning stage order."""
    ids = list(version_ids)
    if not ids:
        return []
    return db.q(
        conn,
        """
        SELECT v.id, v.artifact_id, v.version_no, v.content_hash, v.storage_ref, v.status,
               v.parent_version_id, v.produced_by_attempt_id,
               a.logical_name, a.kind, a.project_id,
               COALESCE(sd.ord, 0) AS stage_ord,
               COALESCE(sd.key, 'unknown') AS stage_key,
               s.outer_round, s.stage_key AS attempt_stage_key
          FROM artifact_version v
          JOIN artifact a ON a.id = v.artifact_id
          LEFT JOIN attempt at ON at.id = v.produced_by_attempt_id
          LEFT JOIN stage s ON s.id = at.stage_id
          LEFT JOIN stage_def sd ON sd.key = s.stage_key
         WHERE v.id = ANY(%s)
        """,
        (ids,),
    )


def versions_by_attempt(conn: psycopg.Connection, attempt_id: str) -> list[dict[str, Any]]:
    return db.q(
        conn,
        "SELECT v.* FROM artifact_version v JOIN artifact a ON a.id = v.artifact_id "
        "WHERE v.produced_by_attempt_id = %s ORDER BY a.logical_name",
        (attempt_id,),
    )


def version_for_attempt(conn: psycopg.Connection, attempt_id: str,
                        logical_name: str) -> dict[str, Any] | None:
    """The version this attempt already produced for ``logical_name``, if any (D-31)."""
    return db.q1(
        conn,
        """
        SELECT v.* FROM artifact_version v JOIN artifact a ON a.id = v.artifact_id
         WHERE v.produced_by_attempt_id = %s AND a.logical_name = %s
         ORDER BY v.version_no DESC LIMIT 1
        """,
        (attempt_id, logical_name),
    )


def versions_of_stage_round(conn: psycopg.Connection, stage_id: str, outer_round: int) -> list[dict[str, Any]]:
    return db.q(
        conn,
        """
        SELECT v.id
          FROM artifact_version v
          JOIN attempt at ON at.id = v.produced_by_attempt_id
         WHERE at.stage_id = %s AND at.outer_round = %s
         ORDER BY v.created_at, v.version_no
        """,
        (stage_id, outer_round),
    )


def latest_project_versions(conn: psycopg.Connection, project_id: str,
                            stage_ord_max: int | None = None) -> list[dict[str, Any]]:
    """Latest eligible version of every artifact in the project, optionally only upstream stages.

    Only a version written by a successful attempt is eligible. An attempt that is still parked,
    or that ended failed, ambiguous or interrupted, has not produced accepted work, so its version
    is not served as the artifact's latest output even when it is the newest row.
    """
    sql = """
        SELECT DISTINCT ON (a.id) v.*, a.logical_name, a.kind, a.project_id,
               COALESCE(sd.ord, 0) AS stage_ord
          FROM artifact a
          JOIN artifact_version v ON v.artifact_id = a.id
          JOIN attempt at ON at.id = v.produced_by_attempt_id
          LEFT JOIN stage s ON s.id = at.stage_id
          LEFT JOIN stage_def sd ON sd.key = s.stage_key
         WHERE a.project_id = %s AND at.status = 'ok'
         ORDER BY a.id, v.version_no DESC
    """
    rows = db.q(conn, sql, (project_id,))
    if stage_ord_max is not None:
        rows = [r for r in rows if r["stage_ord"] < stage_ord_max]
    return sorted(rows, key=lambda r: (r["stage_ord"], r["logical_name"]))
