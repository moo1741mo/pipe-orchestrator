"""Stage pins: which model a stage runs on, and whether it may run at all (M2 step 3).

A pin is a record, not a preference: it names a model, the tier, the date it was made and the
capabilities the stage needs. Nothing here searches, ranks or falls back. If the pinned model
cannot serve the stage, the stage does not run on something else; it refuses and says why.
"""
from __future__ import annotations

from typing import Any, cast

import psycopg

from . import db
from .ids import stable_id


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
    provider = db.q1(conn, "SELECT allowed_data_classes FROM provider WHERE id = %s",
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


def record_decision(conn: psycopg.Connection, *, attempt_id: str | None, stage_key: str, role: str,
                    activation: Any, project: dict[str, Any]) -> dict[str, Any]:
    """Resolve the pin and write down what was decided, allowed or refused, and why.

    The row is written whether the call may proceed or not, so a refusal is evidence too. It
    names the pin, the model, the provider, what the stage required, what the model declared,
    the project's data class and what the provider may see. The database refuses a second
    decision for the same attempt and refuses to edit or delete one.
    """
    row = pin(conn, stage_key, role)
    provider = db.q1(conn, "SELECT allowed_data_classes FROM provider WHERE id = %s",
                     (row["provider_id"],))
    allowed = provider["allowed_data_classes"] if provider else []
    required = list(row["capabilities"])
    declared = list(row["model_capabilities"])
    capability_ok = set(required) <= set(declared)
    data_class_ok = provider is not None and project["data_class"] in allowed
    activated = getattr(activation, "provider", None)
    reasons = []
    if row["pinned_on"] is None:
        reasons.append("the pin has no date")
    if not row["enabled"]:
        reasons.append(f"the model {row['primary_model_id']!r} is disabled")
    if activated is None:
        reasons.append("no provider is activated")
    elif row["provider_id"] != activated:
        reasons.append(f"the pin names {row['provider_id']!r} and the activated provider is {activated!r}")
    if provider is None:
        reasons.append(f"provider {row['provider_id']!r} has no registry row")
    if not capability_ok:
        missing = sorted(set(required) - set(declared))
        reasons.append(f"the model lacks {', '.join(missing)}")
    if not data_class_ok:
        reasons.append(f"provider {row['provider_id']!r} may not see {project['data_class']!r} data")
    decision = "refused" if reasons else "allowed"
    record = {
        "id": stable_id("routing-decision", attempt_id or "", stage_key, role,
                        row["primary_model_id"]),
        "attempt_id": attempt_id,
        "stage_key": stage_key,
        "role": role,
        "pin_model_id": row["primary_model_id"],
        "provider_id": row["provider_id"],
        "model_id": row["model_id"],
        "pinned_on": row["pinned_on"],
        "capabilities_required": required,
        "capabilities_model": declared,
        "capability_ok": capability_ok,
        "data_class": project["data_class"],
        "allowed_data_classes": allowed,
        "data_class_ok": data_class_ok,
        "activated_provider": activated,
        "decision": decision,
        "reason": "; ".join(reasons) if reasons else "the pin serves this stage",
    }
    db.x(
        conn,
        """
        INSERT INTO routing_decision (id, attempt_id, stage_key, role, pin_model_id, provider_id,
                                      model_id, pinned_on, capabilities_required, capabilities_model,
                                      capability_ok, data_class, allowed_data_classes, data_class_ok,
                                      activated_provider, decision, reason)
        VALUES (%(id)s, %(attempt_id)s, %(stage_key)s, %(role)s, %(pin_model_id)s, %(provider_id)s,
                %(model_id)s, %(pinned_on)s, %(capabilities_required)s, %(capabilities_model)s,
                %(capability_ok)s, %(data_class)s, %(allowed_data_classes)s, %(data_class_ok)s,
                %(activated_provider)s, %(decision)s, %(reason)s)
        """,
        record,
    )
    # the row was inserted two statements ago and its id is the one inserted here, so the
    # read-back is a row; the cast says that without pretending a missing row is impossible
    return cast(dict[str, Any],
                db.q1(conn, "SELECT * FROM routing_decision WHERE id = %s", (record["id"],)))
