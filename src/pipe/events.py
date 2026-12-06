"""Append-only event log (plan section 2.1, last bullet).

Every decision the orchestrator makes writes a row here, so any state can be
reconstructed later. The database refuses UPDATE and DELETE on this table.
"""
from __future__ import annotations

import json
from typing import Any

import psycopg

from . import db


def log_event(
    conn: psycopg.Connection,
    actor: str,
    type_: str,
    payload: dict[str, Any] | None = None,
    project_id: str | None = None,
    stage_id: str | None = None,
) -> None:
    db.x(
        conn,
        "INSERT INTO event_log (project_id, stage_id, actor, type, payload_json) VALUES (%s, %s, %s, %s, %s)",
        (project_id, stage_id, actor, type_, json.dumps(payload or {}, sort_keys=True)),
    )


def events_for(conn: psycopg.Connection, project_id: str, limit: int = 50) -> list[dict[str, Any]]:
    return db.q(
        conn,
        "SELECT id, ts, stage_id, actor, type, payload_json FROM event_log "
        "WHERE project_id = %s ORDER BY id DESC LIMIT %s",
        (project_id, limit),
    )
