"""Owner-only policy changes (plan rule 9; M1 review D-29).

The registry seed inserts these rows once and then checks them. Nothing in the
orchestrator rewrites a boundary: which data classes a provider may see, whether a
provider is active, whether a pack is certified, and a stage's approval rule and round
limits are the owner's decisions, made by hand.

Every command here takes the owner and a written reason, writes the change, and leaves
an audit event in the append-only event log. A change with no owner or no reason is
refused.
"""
from __future__ import annotations

from typing import Any

import psycopg

from . import db, events

PROVIDER_STATUSES = ("active", "disabled", "proposed")
# The values the pack_status enum actually holds (migrations/0001_init.up.sql). The old
# list said "retired", which the enum does not have, and could not set "certified",
# "draft" or "deprecated" at all (M1 delta review D-40d).
PACK_STATUSES = ("coming_soon", "draft", "certified", "available", "deprecated")


class PolicyError(RuntimeError):
    pass


def _require(owner: str, reason: str, what: str) -> None:
    if not owner.strip():
        raise PolicyError(f"{what} needs the owner who made it; an unattributed policy change is not a decision")
    if not reason.strip():
        raise PolicyError(f"{what} needs a written reason")


def class_allowed(allowed: Any, data_class: str) -> bool:
    """Whether a provider's allow-list admits one data class, as membership and not as text.

    The enum array arrives from the driver as its text form, ``{synthetic,public}``, and
    ``data_class in that_string`` is a substring test: a class whose name is part of an allowed one
    would be judged allowed. The closed enum means no such pair exists today, so this answered
    correctly by accident; the check is membership so that adding a class later cannot widen the
    boundary without anyone noticing.
    """
    from .pins import data_classes

    return data_class in data_classes(allowed)


def provider_availability(conn: psycopg.Connection, data_class: str) -> dict[str, list[str]]:
    """Which providers could serve this data class, and which of those may not.

    Reading a provider's status to decide a route is a policy decision, so the query lives here
    and orchestration asks for the classification instead of reading the column itself (the rule
    test_no_routing_module_decides_on_provider_status enforces). ``active`` are the providers with
    an enabled model; ``eligible`` are the ones among them allowed to receive this data class.
    """
    rows = db.q(
        conn,
        """
        SELECT p.id, p.allowed_data_classes, p.status
          FROM provider p JOIN model_registry m ON m.provider_id = p.id AND m.enabled
         GROUP BY p.id, p.allowed_data_classes, p.status
         ORDER BY p.id
        """,
    )
    active = [row for row in rows if row["status"] == "active"]
    # The enum array arrives from the driver as its text form, "{synthetic,public}", and
    # `data_class in that_string` is a substring test: a class whose name is part of an allowed one
    # would be judged allowed. This answered correctly only because the registry's names happen not
    # to bite, which is a property of the fixture rather than of the check.
    return {
        "active": [row["id"] for row in active],
        "eligible": [row["id"] for row in active
                     if class_allowed(row["allowed_data_classes"], data_class)],
    }


def set_provider_classes(conn: psycopg.Connection, provider_id: str, classes: list[str], *,
                         owner: str, reason: str) -> dict[str, Any]:
    """Widen or narrow which data classes a provider is allowed to see."""
    _require(owner, reason, "a provider allow-list change")
    row = db.q1(conn, "SELECT * FROM provider WHERE id = %s", (provider_id,))
    if row is None:
        raise PolicyError(f"no provider {provider_id!r}")
    before = sorted(row["allowed_data_classes"])
    after = sorted(set(classes))
    if before == after:
        return {"provider": provider_id, "changed": False, "allowed_data_classes": after}
    db.x(conn, "UPDATE provider SET allowed_data_classes = %s WHERE id = %s", (after, provider_id))
    events.log_event(conn, owner, "provider.classes_changed",
                     {"provider": provider_id, "before": before, "after": after, "reason": reason})
    return {"provider": provider_id, "changed": True, "before": before, "after": after}


def set_provider_status(conn: psycopg.Connection, provider_id: str, status: str, *,
                        owner: str, reason: str) -> dict[str, Any]:
    """Enable or disable a provider.

    A provider that is not ``active`` cannot take an attempt: the data-class trigger
    refuses it and the run preconditions do not count it (D-29). This is the command the
    breach runbook's first step runs.
    """
    _require(owner, reason, "a provider status change")
    if status not in PROVIDER_STATUSES:
        raise PolicyError(f"unknown provider status {status!r}; choose from {', '.join(PROVIDER_STATUSES)}")
    row = db.q1(conn, "SELECT * FROM provider WHERE id = %s", (provider_id,))
    if row is None:
        raise PolicyError(f"no provider {provider_id!r}")
    before = row["status"]
    if before == status:
        return {"provider": provider_id, "changed": False, "status": status}
    db.x(conn, "UPDATE provider SET status = %s WHERE id = %s", (status, provider_id))
    events.log_event(conn, owner, "provider.status_changed",
                     {"provider": provider_id, "before": before, "after": status, "reason": reason})
    return {"provider": provider_id, "changed": True, "before": before, "after": status}


def set_model_terms(conn: psycopg.Connection, model_row_id: str, *, reference: str, source: str,
                    checked_on: str, owner: str, reason: str) -> dict[str, Any]:
    """Record a fresh reading of a model's own terms.

    A provider's services agreement is not the model's terms: an open-weight model can carry its own
    licence, and the console lists terms per model id. A pin refuses a model whose terms are missing,
    unreadable or older than the staleness bound in ``src/pipe/failures.py``, so this is the command
    that makes a pin runnable again after a re-read. The clause is stored as it was read, with the
    page and the date, so a later reader checks the sentence rather than a claim about it.
    """
    _require(owner, reason, "a model terms change")
    if not reference.strip() or not source.strip():
        raise PolicyError("a terms reading needs the clause and the page it was read from")
    if not checked_on.strip():
        raise PolicyError("a terms reading needs the date it was read")
    row = db.q1(conn, "SELECT * FROM model_registry WHERE id = %s", (model_row_id,))
    if row is None:
        raise PolicyError(f"no model row {model_row_id!r}")
    before = {"reference": row["terms_reference"], "source": row["terms_source"],
              "checked_on": str(row["terms_checked_on"]) if row["terms_checked_on"] else None}
    after = {"reference": reference, "source": source, "checked_on": checked_on}
    db.x(conn, "UPDATE model_registry SET terms_reference = %s, terms_source = %s, "
               "terms_checked_on = %s WHERE id = %s",
         (reference, source, checked_on, model_row_id))
    events.log_event(conn, owner, "model.terms_recorded",
                     {"model": model_row_id, "before": before, "after": after, "reason": reason})
    return {"model": model_row_id, "before": before, "after": after}


def set_pack_certification(conn: psycopg.Connection, pack_id: str, status: str, *,
                           certified_at: str | None = None, owner: str, reason: str) -> dict[str, Any]:
    """Record a pack's certification, or retire it."""
    _require(owner, reason, "a pack certification change")
    if status not in PACK_STATUSES:
        raise PolicyError(f"unknown pack status {status!r}; choose from {', '.join(PACK_STATUSES)}")
    row = db.q1(conn, "SELECT * FROM pack WHERE id = %s", (pack_id,))
    if row is None:
        raise PolicyError(f"no pack {pack_id!r}")
    db.x(conn, "UPDATE pack SET status = %s, certified_at = %s WHERE id = %s",
         (status, certified_at, pack_id))
    events.log_event(conn, owner, "pack.certification_changed",
                     {"pack": pack_id, "status": status, "certified_at": certified_at, "reason": reason})
    return {"pack": pack_id, "status": status, "certified_at": certified_at}


def set_stage_limits(conn: psycopg.Connection, stage_key: str, *, needs_approval: bool,
                     approval_role: str | None, max_inner_repairs: int, max_outer_rounds: int,
                     owner: str, reason: str) -> dict[str, Any]:
    """Change a stage's approval rule or its loop budgets."""
    _require(owner, reason, "a stage limit change")
    if max_inner_repairs < 0 or max_outer_rounds < 1:
        raise PolicyError("a stage needs at least one outer round and a non-negative inner budget")
    if needs_approval and not approval_role:
        raise PolicyError("a stage that needs approval needs the role that gives it")
    row = db.q1(conn, "SELECT * FROM stage_def WHERE key = %s", (stage_key,))
    if row is None:
        raise PolicyError(f"no stage {stage_key!r}")
    db.x(
        conn,
        "UPDATE stage_def SET needs_approval = %s, approval_role = %s, max_inner_repairs = %s, "
        "max_outer_rounds = %s WHERE key = %s",
        (needs_approval, approval_role, max_inner_repairs, max_outer_rounds, stage_key),
    )
    events.log_event(conn, owner, "stage_def.limits_changed",
                     {"stage": stage_key, "needs_approval": needs_approval,
                      "approval_role": approval_role, "max_inner_repairs": max_inner_repairs,
                      "max_outer_rounds": max_outer_rounds, "reason": reason})
    return {"stage": stage_key, "needs_approval": needs_approval, "approval_role": approval_role,
            "max_inner_repairs": max_inner_repairs, "max_outer_rounds": max_outer_rounds}
