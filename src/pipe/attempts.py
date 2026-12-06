"""Attempt rows and their idempotency keys (plan section 2.5).

Each attempt carries a key over (project, stage, round, inner index, kind, input
bundle hash). A retry after a crash finds the existing row instead of creating a
duplicate, and resuming continues from the first incomplete step.

An attempt is inserted with status ``parked`` and moves to ``ok`` (or
``invalid_output`` / ``provider_error``) when the stub agent returns. ``parked``
therefore means "created, not finished" -- the same state the router uses when it
is waiting for capacity.
"""
from __future__ import annotations

import hashlib
from typing import Any

import psycopg

from . import db
from .ids import stable_id


def idempotency_key(project_id: str, stage_key: str, outer_round: int, inner_index: int,
                    kind: str, input_bundle_hash: str) -> str:
    raw = "|".join([project_id, stage_key, str(outer_round), str(inner_index), kind, input_bundle_hash])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def get_or_create(
    conn: psycopg.Connection,
    *,
    stage: dict[str, Any],
    kind: str,
    inner_index: int,
    pin: dict[str, Any],
    prompt_hash: str,
    input_bundle_hash: str,
    input_version_ids: list[str],
) -> tuple[dict[str, Any], bool]:
    key = idempotency_key(stage["project_id"], stage["stage_key"], stage["outer_round"], inner_index,
                          kind, input_bundle_hash)
    existing = db.q1(conn, "SELECT * FROM attempt WHERE idempotency_key = %s", (key,))
    if existing is not None:
        return existing, False
    attempt_id = stable_id("attempt", key)
    db.x(
        conn,
        """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id, model_id,
                             prompt_hash, input_bundle_hash, input_version_ids, idempotency_key, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'parked')
        """,
        (attempt_id, stage["id"], stage["outer_round"], inner_index, kind, pin["tier"],
         pin["provider_id"], pin["model_id"], prompt_hash, input_bundle_hash, input_version_ids, key),
    )
    row = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))
    assert row is not None
    return row, True


def finish(
    conn: psycopg.Connection,
    attempt_id: str,
    *,
    status: str,
    output_version_ids: list[str] | None = None,
    error_class: str | None = None,
    tokens_in: int = 0,
    tokens_out: int = 0,
    deviation: bool = False,
) -> dict[str, Any]:
    db.x(
        conn,
        """
        UPDATE attempt
           SET status = %s, output_version_ids = COALESCE(%s, output_version_ids),
               error_class = %s, tokens_in = %s, tokens_out = %s, deviation = %s, finished_at = now()
         WHERE id = %s
        """,
        (status, output_version_ids, error_class, tokens_in, tokens_out, deviation, attempt_id),
    )
    row = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))
    assert row is not None
    return row


def attempts_for_round(conn: psycopg.Connection, stage_id: str, outer_round: int) -> list[dict[str, Any]]:
    return db.q(
        conn,
        "SELECT * FROM attempt WHERE stage_id = %s AND outer_round = %s ORDER BY inner_index, kind",
        (stage_id, outer_round),
    )
