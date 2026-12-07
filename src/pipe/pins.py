"""Stage pins: which model a stage runs on, and whether it may run at all (M2 step 3).

A pin is a record, not a preference: it names a model, the tier, the date it was made and the
capabilities the stage needs. Nothing here searches, ranks or falls back. If the pinned model
cannot serve the stage, the stage does not run on something else; it refuses and says why.
"""
from __future__ import annotations

from typing import Any

import psycopg

from . import db


class PinRefused(RuntimeError):
    """The pinned model may not serve this stage, and the answer is not "use another one"."""


def pin(conn: psycopg.Connection, stage_key: str, role: str) -> dict[str, Any]:
    row = db.q1(
        conn,
        """
        SELECT p.stage_key, p.role, p.tier, p.primary_model_id, p.fallback_model_ids,
               p.pinned_on, p.pinned_by, p.capabilities,
               m.provider_id, m.model_id, m.family, m.enabled, m.capabilities AS model_capabilities
          FROM stage_model_pin p JOIN model_registry m ON m.id = p.primary_model_id
         WHERE p.stage_key = %s AND p.role = %s
        """,
        (stage_key, role),
    )
    if row is None:
        raise PinRefused(f"stage {stage_key!r} has no {role} pin")
    return row


def assert_runnable(conn: psycopg.Connection, *, stage_key: str, role: str,
                    activation: Any, project: dict[str, Any]) -> dict[str, Any]:
    """Every reason the pin cannot serve this stage, checked in order, or the pin itself."""
    row = pin(conn, stage_key, role)
    if row["pinned_on"] is None:
        raise PinRefused(
            f"the {role} pin for {stage_key!r} has no date; a pin without the date it was made "
            "is not a record of a decision")
    if not row["enabled"]:
        raise PinRefused(f"the model {row['primary_model_id']!r} pinned for {stage_key!r} is disabled")
    activated = getattr(activation, "provider", None)
    if activated is None:
        raise PinRefused(
            f"no provider is activated, so the {role} pin for {stage_key!r} cannot run")
    if row["provider_id"] != activated:
        raise PinRefused(
            f"the {role} pin for {stage_key!r} names {row['provider_id']!r}, and the activated "
            f"provider is {activated!r}; a stage does not move to another provider")
    provider = db.q1(conn, "SELECT allowed_data_classes, status FROM provider WHERE id = %s",
                     (row["provider_id"],))
    if provider is None:
        raise PinRefused(f"the pin names provider {row['provider_id']!r}, which has no registry row")
    if project["data_class"] not in provider["allowed_data_classes"]:
        raise PinRefused(
            f"provider {row['provider_id']!r} may not see {project['data_class']!r} data "
            f"(it is allowed {provider['allowed_data_classes']})")
    missing = sorted(set(row["capabilities"]) - set(row["model_capabilities"]))
    if missing:
        raise PinRefused(
            f"the model {row['primary_model_id']!r} cannot meet {stage_key!r}: it lacks "
            f"{', '.join(missing)}")
    return row
