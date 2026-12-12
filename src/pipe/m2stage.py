"""The M2 gate stage: the machine's own stage for signing the router and the routed call.

It is created here rather than seeded from the catalog, for the same reason the M1 gate stage is:
it is the machine's own stage and not a client pipeline stage, so a client project must not grow a
row for it.

The gate set is a fixture rather than a list in code, so a bundle's table can be compared with a
file the caller cannot influence. The bake-off is deliberately not one of the eight gates: it is a
measurement of a model against a task set that is still under the recorded 20-task minimum, and a
row built on it would say "this model is good enough" while the sample says nothing of the kind.
"""
from __future__ import annotations

import json
from typing import Any

import psycopg

from . import db, paths

STAGE_KEY = "m2_gate"
PROJECT_NAME = "pipe-orchestrator-m2"
STAGE_TITLE = "M2 gate: the router and the routed call"
GATE_SET = "M2"


def gate_set() -> dict[str, Any]:
    """The gates this stage must run, read from the fixture rather than from the caller."""
    payload: dict[str, Any] = json.loads(
        (paths.fixtures_dir() / "m2_gate_set.json").read_text(encoding="utf-8"))
    return payload


def ensure_stage_def(conn: psycopg.Connection) -> None:
    """The M2 gate stage row. Idempotent: it inserts and never rewrites an existing row."""
    db.x(
        conn,
        """
        INSERT INTO stage_def (key, ord, tier, gate_set, needs_approval, approval_role,
                               max_inner_repairs, max_outer_rounds, title)
        VALUES (%s, 100, 'T1', %s, true, 'human_reviewer', 3, 3, %s)
        ON CONFLICT (key) DO NOTHING
        """,
        (STAGE_KEY, GATE_SET, STAGE_TITLE),
    )
