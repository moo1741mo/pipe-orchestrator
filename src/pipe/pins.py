"""Stage pins: which model a stage runs on, and whether it may run at all (M2 step 3).

A pin is a record, not a preference: it names a model, the tier, the date it was made, the
capabilities the stage needs, the decision record that made it and the basis in words. Nothing here
searches, ranks or falls back. If the pinned model cannot serve the stage, the stage does not run on
something else; it refuses, and the refusal says what would make it serve again.

Two things on the pin are read rather than only stored, because a column nothing reads is a record
and not a control. The provenance says whether a model change happened under the provider decision
or as a provider change in disguise, and the fallback says what the pin would move to, on the same
provider, when the primary cannot serve. The model row's own terms are read for the same reason: a
provider's services agreement is not the model's terms, and a terms reading older than the bound the
minute window uses is unverified rather than current.
"""
from __future__ import annotations

from datetime import date
from typing import Any, cast

import psycopg

from . import db
from .failures import WINDOW_MEASURED_MAX_AGE_DAYS
from .ids import stable_id


class PinRefused(RuntimeError):
    """The pinned model may not serve this stage, and the answer is not "use another one"."""


#: Every refusal that names a terms problem ends with the same sentence, because the next reader
#: should not have to guess which command records a fresh reading.
TERMS_REMEDY = (
    "re-read the model's terms on the provider console and record the clause, the page it was read "
    "from and the date it was read with `pipe policy set-model-terms`")

_MODEL_COLUMNS = """
        SELECT m.id, m.model_id, m.provider_id, m.family, m.enabled, m.capabilities,
               m.terms_reference, m.terms_source, m.terms_checked_on,
               pv.terms_url AS provider_terms_url
          FROM model_registry m LEFT JOIN provider pv ON pv.id = m.provider_id
         WHERE m.id = %s
"""


def pin(conn: psycopg.Connection, stage_key: str, role: str) -> dict[str, Any]:
    """The pin row for a stage and role. A pin that is not there is a refusal, not an empty answer."""
    row = db.q1(
        conn,
        """
        SELECT p.stage_key, p.role, p.tier, p.primary_model_id, p.fallback_model_ids,
               p.pinned_on, p.pinned_by, p.capabilities, p.record_path, p.basis,
               m.provider_id, m.model_id, m.family, m.enabled,
               m.capabilities AS model_capabilities, m.terms_reference, m.terms_source,
               m.terms_checked_on, pv.terms_url AS provider_terms_url
          FROM stage_model_pin p
          JOIN model_registry m ON m.id = p.primary_model_id
          LEFT JOIN provider pv ON pv.id = m.provider_id
         WHERE p.stage_key = %s AND p.role = %s
        """,
        (stage_key, role),
    )
    if row is None:
        raise PinRefused(f"stage {stage_key!r} has no {role} pin")
    return row


def _model_row(conn: psycopg.Connection, model_row_id: str) -> dict[str, Any] | None:
    return db.q1(conn, _MODEL_COLUMNS, (model_row_id,))


def terms_refusal(model: dict[str, Any], today: date) -> str | None:
    """Why this model row's own terms cannot be treated as current, or None when they can.

    A local slot has no page to read and says so with a ``local://`` source on its provider; it opens
    no network connection and handles synthetic and public data only. Every other model must name the
    page its clause was read from, and the reading must be younger than the same bound the minute
    window uses, because a terms page read two months ago describes a policy that may have changed.
    The exemption follows the provider row rather than the model row, so a model cannot escape the
    age bound by writing a ``local://`` source of its own.
    """
    model_id = model["model_id"]
    if not model["terms_reference"] or not model["terms_source"]:
        return f"the model {model_id!r} records no terms of its own; {TERMS_REMEDY}"
    source = str(model["terms_source"])
    provider_source = str(model["provider_terms_url"])
    if provider_source.startswith("local://"):
        return None
    if not source.startswith(("http://", "https://")):
        return (f"the terms of {model_id!r} cite {source!r}, which is not a page that can be re-read, "
                f"on a provider whose own terms are {provider_source!r}; {TERMS_REMEDY}")
    checked = model["terms_checked_on"]
    if checked is None:
        return (f"the model {model_id!r} does not record the date its terms were read; {TERMS_REMEDY}")
    age = (today - checked).days
    if age > WINDOW_MEASURED_MAX_AGE_DAYS:
        return (f"the terms of {model_id!r} were read on {checked.isoformat()}, {age} days ago, past "
                f"the {WINDOW_MEASURED_MAX_AGE_DAYS}-day bound, so they are unverified rather than "
                f"current; {TERMS_REMEDY}")
    return None


def _fallback_refusals(conn: psycopg.Connection, row: dict[str, Any], today: date) -> list[str]:
    """Every reason the pin's named fallback cannot be the thing it claims to be."""
    reasons: list[str] = []
    for fallback_id in list(row["fallback_model_ids"] or []):
        where = (f"the {row['role']} pin for {row['stage_key']!r} names fallback "
                 f"{fallback_id!r}")
        fallback = _model_row(conn, fallback_id)
        if fallback is None:
            reasons.append(f"{where}, which has no registry row; a fallback must name a model row")
            continue
        if fallback["provider_id"] != row["provider_id"]:
            reasons.append(
                f"{where} on provider {fallback['provider_id']!r} and the pin is on "
                f"{row['provider_id']!r}; a fallback on another provider is a provider change, so "
                f"the fallback must name a model on {row['provider_id']!r} or the pin must drop it")
            continue
        if not fallback["enabled"]:
            reasons.append(
                f"{where}, which is disabled; a fallback must name an enabled model on "
                f"{row['provider_id']!r}, or the pin must drop it")
            continue
        terms = terms_refusal(fallback, today)
        if terms is not None:
            reasons.append(f"{where}: {terms}")
    return reasons


def data_classes(value: Any) -> list[str]:
    """A provider's allowed data classes as a list, however the driver hands them over.

    The enum array arrives from the driver as its text form, ``{synthetic,public}``, and testing
    ``project["data_class"] in that_string`` is a substring test rather than a membership test: a
    class whose name is a prefix or substring of an allowed one would pass. The registry happens to
    use names where that does not bite today, which is exactly why it would not have been noticed.
    Parsing the list makes the check membership.
    """
    if value is None:
        return []
    if isinstance(value, str):
        return [part for part in value.strip("{}").split(",") if part]
    return [str(part) for part in value]


def reasons(conn: psycopg.Connection, row: dict[str, Any], *, activation: Any,
            project: dict[str, Any], today: date | None = None) -> list[str]:
    """Every reason this pin cannot serve this project, in one list, for both callers.

    ``assert_runnable`` raises these and ``record_decision`` writes them down, so a reason added here
    is a reason both paths know. Two separate lists would drift, and the drift would be invisible
    exactly where it matters: in the row that says a stage was refused.
    """
    today = today or date.today()
    stage_key, role = row["stage_key"], row["role"]
    out: list[str] = []
    if row["pinned_on"] is None:
        out.append(f"the {role} pin for {stage_key!r} has no date")
    if not row["record_path"] or not row["basis"]:
        out.append(
            f"the {role} pin for {stage_key!r} names no decision record, so it is not a record of a "
            f"decision; set record_path and basis to the record that made the choice")
    if not row["enabled"]:
        if row["fallback_model_ids"]:
            out.append(
                f"the model {row['primary_model_id']!r} pinned for {stage_key!r} is disabled; the pin "
                f"names {', '.join(row['fallback_model_ids'])} as fallback, and a fallback is a "
                f"recorded choice, so this stage does not switch to it on its own: enable the "
                f"primary, or move the pin to the fallback under its own record and basis")
        else:
            out.append(
                f"the model {row['primary_model_id']!r} pinned for {stage_key!r} is disabled and the "
                f"pin names no fallback; enable it, or name a fallback on {row['provider_id']!r} in "
                f"the pin's record and move to it as a model change")
    activated = getattr(activation, "provider", None)
    if activated is None:
        out.append("no provider is activated")
    elif row["provider_id"] != activated:
        out.append(
            f"the {role} pin for {stage_key!r} names {row['provider_id']!r}, and the activated "
            f"provider is {activated!r}; a stage does not move to another provider")
    provider = db.q1(conn, "SELECT allowed_data_classes FROM provider WHERE id = %s",
                     (row["provider_id"],))
    if provider is None:
        out.append(f"the pin names provider {row['provider_id']!r}, which has no registry row")
    else:
        allowed = data_classes(provider["allowed_data_classes"])
        if project["data_class"] not in allowed:
            out.append(
                f"provider {row['provider_id']!r} may not see {project['data_class']!r} data "
                f"(it is allowed {allowed})")
    missing = sorted(set(row["capabilities"]) - set(row["model_capabilities"]))
    if missing:
        out.append(
            f"the model {row['primary_model_id']!r} cannot meet {stage_key!r}: it lacks "
            f"{', '.join(missing)}")
    if provider is None:
        # the terms and fallback checks read the provider row, and a pin whose provider has no row is
        # already refused above: naming a terms problem there would send the reader to the wrong place
        return out
    terms = terms_refusal(
        {"model_id": row["model_id"], "terms_reference": row["terms_reference"],
         "terms_source": row["terms_source"], "terms_checked_on": row["terms_checked_on"],
         "provider_terms_url": row["provider_terms_url"]}, today)
    if terms is not None:
        out.append(terms)
    out.extend(_fallback_refusals(conn, row, today))
    return out


def assert_runnable(conn: psycopg.Connection, *, stage_key: str, role: str,
                    activation: Any, project: dict[str, Any]) -> dict[str, Any]:
    """The pin, or every reason it cannot serve this stage at once."""
    row = pin(conn, stage_key, role)
    refused = reasons(conn, row, activation=activation, project=project)
    if refused:
        raise PinRefused("; ".join(refused))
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
    allowed = data_classes(provider["allowed_data_classes"]) if provider else []
    required = list(row["capabilities"])
    declared = list(row["model_capabilities"])
    capability_ok = set(required) <= set(declared)
    data_class_ok = provider is not None and project["data_class"] in allowed
    refused = reasons(conn, row, activation=activation, project=project)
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
        "activated_provider": getattr(activation, "provider", None),
        "decision": "refused" if refused else "allowed",
        "reason": "; ".join(refused) if refused else "the pin serves this stage",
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
