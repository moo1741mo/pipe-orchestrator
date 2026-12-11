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
import json
from typing import Any, cast

import psycopg

from . import db, eligibility
from .ids import stable_id

# What a browser-served attempt names as what served it. It is not a provider row: there is no
# allowlist entry, no activation and no reservation for it, which is the whole point of recording it
# under its own transport value rather than borrowing 'live' or 'stub'.
BROWSER_PROVIDER = "browser-chat"


class AttemptInvalid(RuntimeError):
    """The attempt's provenance would be wrong, so the row is not written."""


def idempotency_key(project_id: str, stage_key: str, outer_round: int, inner_index: int,
                    kind: str, input_bundle_hash: str, retry_of: str | None = None,
                    retry_index: int | None = None) -> str:
    raw = "|".join([project_id, stage_key, str(outer_round), str(inner_index), kind, input_bundle_hash])
    if retry_of:
        # A retry answers a specific attempt, so it is its own row: the key carries which attempt it
        # answers, and a crash that re-runs the retry finds that row instead of making another.
        raw = f"{raw}|retry:{retry_of}#{int(retry_index or 1)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def pin_revision(pin: dict[str, Any]) -> str:
    """A hash over the pin facts that governed this attempt.

    A pin can change; an attempt cannot. Storing the revision at construction means a later pin
    edit produces a different revision for later attempts and leaves this one exactly as it was,
    and a reader can tell which pin an attempt was made under without trusting the current one.
    """
    facts = {
        "stage_key": pin.get("stage_key"),
        "role": pin.get("role"),
        "pinned_model_id": pin.get("primary_model_id") or pin.get("model_id"),
        "pinned_provider_id": pin.get("provider_id"),
        "pinned_on": str(pin.get("pinned_on") or ""),
        "pinned_by": pin.get("pinned_by") or "",
        "capabilities": sorted(pin.get("capabilities") or []),
    }
    return hashlib.sha256(json.dumps(facts, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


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
    retry_of: str | None = None,
    retry_index: int | None = None,
) -> tuple[dict[str, Any], bool]:
    key = idempotency_key(stage["project_id"], stage["stage_key"], stage["outer_round"], inner_index,
                          kind, input_bundle_hash, retry_of, retry_index)
    existing = db.q1(conn, "SELECT * FROM attempt WHERE idempotency_key = %s", (key,))
    if existing is not None:
        return existing, False
    attempt_id = stable_id("attempt", key)
    db.x(
        conn,
        """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id, model_id,
                             pinned_model_id, pinned_provider_id, pin_revision,
                             prompt_hash, input_bundle_hash, input_version_ids, idempotency_key,
                             retry_of, retry_index, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'parked')
        """,
        (attempt_id, stage["id"], stage["outer_round"], inner_index, kind, pin["tier"],
         pin["provider_id"], pin["model_id"], pin["model_id"], pin["provider_id"],
         pin_revision(pin), prompt_hash, input_bundle_hash, input_version_ids, key, retry_of,
         retry_index),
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
    serving_model_id: str | None = None,
    serving_provider_id: str | None = None,
    serving_transport: str | None = None,
    deviation_reason: str | None = None,
    is_deviation: bool | None = None,
    resolver: Any = None,
) -> dict[str, Any]:
    """Close an attempt, recording what served it and whether that was a deviation.

    The flag is derived from the ids, never taken on trust: a caller that asserts the opposite of
    what the ids say is refused, and the database refuses a row where they disagree at all. A
    completed attempt must name what served it, and a live call must name a provider that is
    eligible right now, so a router bug or a second caller cannot record a valid attempt that says
    a dormant provider served it. A stub is recorded as a stub: it is not a provider.
    """
    row = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))
    if row is None:
        raise AttemptInvalid(f"there is no attempt {attempt_id} to finish")
    if serving_transport == "stub" and serving_model_id is None and serving_provider_id is None:
        serving_model_id = row["pinned_model_id"]
        serving_provider_id = row["pinned_provider_id"]
    if serving_model_id is None or serving_provider_id is None:
        if is_deviation:
            raise AttemptInvalid(
                "an attempt that served nothing cannot be a deviation: there is no serving model")
        if status == "ok":
            raise AttemptInvalid(
                "a completed attempt must name the model and provider that served it")
        derived = False
        serving_transport = None
    else:
        if serving_transport not in ("live", "stub", "browser"):
            raise AttemptInvalid(
                "a served attempt must say which transport served it: 'live', 'stub' or "
                "'browser'")
        if serving_transport == "browser" and serving_provider_id != BROWSER_PROVIDER:
            raise AttemptInvalid(
                f"a browser-served attempt must name {BROWSER_PROVIDER!r} as what served it, and "
                f"this one names {serving_provider_id!r}")
        derived = serving_model_id != row["pinned_model_id"]
        if is_deviation is not None and bool(is_deviation) != derived:
            raise AttemptInvalid(
                f"is_deviation={bool(is_deviation)} disagrees with the ids: pinned "
                f"{row['pinned_model_id']!r}, serving {serving_model_id!r}")
        if derived and not str(deviation_reason or "").strip():
            raise AttemptInvalid(
                f"attempt {attempt_id} deviated from {row['pinned_model_id']!r} to "
                f"{serving_model_id!r} and must say why")
        if serving_transport == "live":
            # a browser-served attempt is not eligible or ineligible: there is no provider to be
            # eligible, and checking one would demand an allowlist entry for a page, not an API
            eligibility.require_eligible(conn, serving_provider_id, resolver=resolver)
    db.x(
        conn,
        """
        UPDATE attempt
           SET status = %s, output_version_ids = COALESCE(%s, output_version_ids),
               error_class = %s, tokens_in = %s, tokens_out = %s, finished_at = now(),
               serving_model_id = COALESCE(serving_model_id, %s),
               serving_provider_id = COALESCE(serving_provider_id, %s),
               serving_transport = COALESCE(serving_transport, %s),
               deviation_reason = COALESCE(deviation_reason, %s),
               is_deviation = %s,
               -- a call that succeeded after waiting out a window is what the wait bought, so the
               -- outcome is written where the wait was recorded rather than left pending forever
               wait_outcome = CASE WHEN %s = 'ok' AND waited_seconds IS NOT NULL
                                   THEN 'accepted' ELSE wait_outcome END
         WHERE id = %s
        """,
        (status, output_version_ids, error_class, tokens_in, tokens_out, serving_model_id,
         serving_provider_id, serving_transport, deviation_reason, derived, status, attempt_id),
    )
    if status == "ok":
        _supersede_window(conn, finished_row=db.q1(conn, "SELECT * FROM attempt WHERE id = %s",
                                                   (attempt_id,)))
    finished = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))
    assert finished is not None
    return finished


def _supersede_window(conn: psycopg.Connection, *, finished_row: dict[str, Any] | None) -> None:
    """A call that was accepted above the stored window budget proves the budget is at least that big.

    The signal costs nothing: no probe and no extra call, because the provider accepting a request of
    N tokens against a stored limit of M < N is a lower bound on the limit. Without this the row a
    refusal wrote would stay newest for ever and the pipeline would wait for a window that is no
    longer the constraint.
    """
    row = finished_row
    if row is None or row.get("provider_id") is None or row.get("model_id") is None:
        return
    spent = int(row.get("tokens_in") or 0) + int(row.get("tokens_out") or 0)
    if spent <= 0:
        return
    db.x(conn, """
        UPDATE provider_window
           SET limit_units = %s, basis = 'accepted_call', measured_at = now()
         WHERE provider_id = %s AND model_id = %s AND window_kind = 'tokens_per_minute'
           AND limit_units < %s
           AND (%s::text IS NULL OR service_tier = %s)
        """, (spent, row["provider_id"], row["model_id"], spent,
              row.get("provider_service_tier"), row.get("provider_service_tier")))


def attempts_for_round(conn: psycopg.Connection, stage_id: str, outer_round: int) -> list[dict[str, Any]]:
    return db.q(
        conn,
        "SELECT * FROM attempt WHERE stage_id = %s AND outer_round = %s ORDER BY inner_index, kind",
        (stage_id, outer_round),
    )


class UnresolvedAttempt(RuntimeError):
    """An ambiguous attempt may not be retried or published before someone reconciles it."""


RESOLUTIONS = {
    "counted_as_failed": "the call is treated as a failure and the stage repairs",
    "counted_as_ok": "the provider's answer is accepted as the attempt's result",
    "abandoned": "the attempt is dropped and the work is re-issued under a new attempt",
}


def park_ambiguous(conn: psycopg.Connection, attempt_id: str, *,
                   provider_request_id: str | None = None,
                   error_class: str = "ambiguous_timeout") -> dict[str, Any]:
    """Close an attempt whose outcome nobody can know. No resolution is written here.

    The row keeps its idempotency key, so a retry finds this same attempt rather than
    starting a fresh one beside it. Nothing is published and nothing is retried until a
    person or a recorded reconciliation writes a resolution.
    """
    row = db.q1(conn, "SELECT id FROM attempt WHERE id = %s", (attempt_id,))
    if row is None:
        raise UnresolvedAttempt(f"no attempt {attempt_id} to park")
    db.x(
        conn,
        """
        UPDATE attempt
           SET status = 'ambiguous',
               finished_at = COALESCE(finished_at, now()),
               provider_request_id = COALESCE(%s, provider_request_id),
               error_class = COALESCE(error_class, %s)
         WHERE id = %s
        """,
        (provider_request_id, error_class, attempt_id),
    )
    # the attempt was found and updated above, so this read-back is a row
    return cast(dict[str, Any],
                db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,)))


def is_unresolved(conn: psycopg.Connection, attempt_id: str) -> bool:
    row = db.q1(conn, "SELECT status, resolution_decision FROM attempt WHERE id = %s",
                (attempt_id,))
    if row is None:
        return False
    return row["status"] == "ambiguous" and row["resolution_decision"] is None


def require_resolved(conn: psycopg.Connection, attempt_id: str) -> dict[str, Any]:
    """The gate every retry and every publication passes through."""
    row = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))
    if row is None:
        raise UnresolvedAttempt(f"no attempt {attempt_id}")
    if row["status"] == "ambiguous" and row["resolution_decision"] is None:
        raise UnresolvedAttempt(
            f"attempt {attempt_id} is ambiguous and unresolved: the call may have run, so it is "
            "not retried and its output is not published until a resolution is recorded")
    return row


def resolve(conn: psycopg.Connection, attempt_id: str, *, decision: str,
            resolved_by: str) -> dict[str, Any]:
    """Record the decision once. The database refuses a second, different one."""
    if decision not in RESOLUTIONS:
        raise UnresolvedAttempt(f"unknown resolution {decision!r}; choose from {sorted(RESOLUTIONS)}")
    if not resolved_by.strip():
        raise UnresolvedAttempt("a resolution needs who decided")
    row = db.q1(conn, "SELECT status, resolution_decision FROM attempt WHERE id = %s",
                (attempt_id,))
    if row is None:
        raise UnresolvedAttempt(f"no attempt {attempt_id}")
    if row["resolution_decision"] is not None:
        raise UnresolvedAttempt(
            f"attempt {attempt_id} already carries the resolution {row['resolution_decision']!r}")
    db.x(
        conn,
        "UPDATE attempt SET resolution_decision = %s, resolved_by = %s, resolved_at = now() "
        "WHERE id = %s",
        (decision, resolved_by, attempt_id),
    )
    # the attempt was found and updated above, so this read-back is a row
    return cast(dict[str, Any],
                db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,)))
