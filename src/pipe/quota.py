"""Quota accounting: an estimate before the call, the provider's usage after it, never merged.

The estimate and the reported usage are stored in different columns and reconciliation is a
comparison of the two, not a correction of one by the other. A call whose provider reported no
usage is recorded as unavailable, and unavailable is never a successful reconciliation.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import psycopg

from . import budget, db

WINDOWS = ("minute", "day")

# Requests are counted in their own windows. A provider's token ceiling and its request ceiling are
# different resources that run out at different times, and a 429 names one of them: the body says
# whether it was tokens or requests per minute, and x-ratelimit-limit-requests names the day's
# request budget. Holding only the token window would let a reservation succeed locally and be
# refused by the provider with a 429; holding the token ceiling in the request window is the mirror
# of that mistake, and it leaves the window the reservation actually checks with no ceiling at all.
REQUEST_WINDOWS = ("minute_requests", "day_requests")

RESERVED_FOR = ("synthetic", "public")

# The capability token a reservation carries. It is created once, in this module, and compared by
# identity: a Reservation that a caller built itself does not hold it, so it is not a reservation.
# This is what makes "a live transport needs a reservation" a property of the object rather than a
# promise in a docstring: the only way to hold one is to have been through ``reserve``, which is
# the function that reads and writes the windows.
_MINT = object()


class QuotaRefused(RuntimeError):
    """A reservation that cannot be made, or a tolerance that cannot be set."""


class QuotaExhausted(QuotaRefused):
    """The window has no room left. The caller parks until the reset it names."""

    def __init__(self, message: str, *, window_kind: str, resets_at: datetime | None) -> None:
        super().__init__(message)
        self.window_kind = window_kind
        self.resets_at = resets_at


@dataclass(frozen=True)
class Reservation:
    provider_id: str
    model_id: str
    tokens_in: int
    tokens_out: int
    reserved_at: datetime
    _mint: object = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._mint is not _MINT:
            raise QuotaRefused(
                "a reservation is minted by quota.reserve; a caller cannot construct one")

    @property
    def tokens(self) -> int:
        return self.tokens_in + self.tokens_out


def tolerance(conn: psycopg.Connection) -> dict[str, dict[str, Any]]:
    """The tolerance in force for each direction, with its source and, when measured, its run.

    One row per direction: the input estimate and the output estimate are measured at different
    times and each carries its own provenance, so a single row holding both would misreport one of
    them. Newest per direction wins.
    """
    rows = db.q(
        conn,
        """
        SELECT DISTINCT ON (direction) * FROM quota_tolerance
         ORDER BY direction, set_on DESC, id DESC
        """,
    )
    if not rows:
        raise QuotaRefused("no quota tolerance is recorded, so nothing can be reconciled")
    return {str(row["direction"]): row for row in rows}


def set_tolerance(conn: psycopg.Connection, *, direction: str, tolerance_pct: float, source: str,
                  measured_from_run: str | None = None, set_on: str | None = None) -> dict[str, Any]:
    """Record a tolerance for one direction. A measured one must name the run that measured it."""
    if direction not in ("input", "output"):
        raise QuotaRefused(f"a tolerance is for input or output, not {direction!r}")
    if source not in ("proposal", "measured"):
        raise QuotaRefused(f"a tolerance is a proposal or measured, not {source!r}")
    if source == "measured" and not measured_from_run:
        raise QuotaRefused("a measured tolerance must name the run it came from")
    row_id = f"{source}-{direction}-{str(tolerance_pct).replace('.', '-')}"
    db.x(
        conn,
        """
        INSERT INTO quota_tolerance (id, tolerance_pct, source, measured_from_run, set_on, direction)
        VALUES (%s, %s, %s, %s, COALESCE(%s::date, CURRENT_DATE), %s)
        ON CONFLICT (id) DO NOTHING
        """,
        (row_id, tolerance_pct, source, measured_from_run, set_on, direction),
    )
    return tolerance(conn)


def _window_start(window_kind: str, at: datetime) -> datetime:
    if window_kind.startswith("minute"):
        return at.replace(second=0, microsecond=0)
    return at.replace(hour=0, minute=0, second=0, microsecond=0)


def _next_reset(window_kind: str, at: datetime) -> datetime:
    start = _window_start(window_kind, at)
    return start + (timedelta(minutes=1) if window_kind.startswith("minute")
                    else timedelta(days=1))


def _state_row(conn: psycopg.Connection, provider_id: str, model_id: str,
               window_kind: str) -> dict[str, Any] | None:
    return db.q1(
        conn,
        "SELECT * FROM quota_state WHERE provider_id = %s AND model_id = %s AND window_kind = %s",
        (provider_id, model_id, window_kind),
    )


def roll_window(conn: psycopg.Connection, *, provider_id: str, model_id: str,
                at: datetime | None = None) -> list[str]:
    """Start a fresh window for every window whose reset has passed.

    Nothing rolled a window over before this: ``used`` only ever grew, so a stage parked at a
    reset would find the same wall on the other side of it. A window whose reset has not passed is
    left exactly as it is, which is what keeps a reservation made mid-window honest.
    """
    moment = at or datetime.now(timezone.utc)
    rolled: list[str] = []
    for row in db.q(conn, "SELECT * FROM quota_state WHERE provider_id = %s AND model_id = %s",
                    (provider_id, model_id)):
        if row["resets_at"] is not None and row["resets_at"] <= moment:
            db.x(
                conn,
                """
                UPDATE quota_state SET used = 0, reserved = 0, resets_at = %s
                 WHERE provider_id = %s AND model_id = %s AND window_kind = %s
                """,
                (_next_reset(row["window_kind"], moment), provider_id, model_id,
                 row["window_kind"]),
            )
            rolled.append(row["window_kind"])
    return rolled


def _learn_window(conn: psycopg.Connection, *, provider_id: str, model_id: str, window: str,
                  wanted: int, moment: datetime) -> dict[str, Any]:
    """Store one window's ceiling, never below what this process has already counted.

    A ceiling below what has been counted is stored as what has been counted, so the window sits at
    its limit and the next reservation is refused locally. The stored number is then the smaller of
    the two facts, which is the safe direction: a local ceiling that is too high lets the provider
    do the refusing, and that is the 429 this exists to avoid.
    """
    row = _state_row(conn, provider_id, model_id, window)
    counted = (int(row["used"]) + int(row["reserved"])) if row else 0
    ceiling = max(int(wanted), counted)
    if row is None:
        db.x(conn,
             """
             INSERT INTO quota_state (provider_id, model_id, window_kind, used, reserved,
                                      "limit", resets_at)
             VALUES (%s, %s, %s, 0, 0, %s, %s)
             """,
             (provider_id, model_id, window, ceiling, _next_reset(window, moment)))
    else:
        db.x(conn, 'UPDATE quota_state SET "limit" = %s WHERE provider_id = %s AND model_id = %s '
                   "AND window_kind = %s", (ceiling, provider_id, model_id, window))
    return {"window_kind": window, "limit": ceiling, "provider_said": int(wanted)}


def learn_request_limits(conn: psycopg.Connection, *, provider_id: str, model_id: str,
                         per_minute: int | None = None, per_day: int | None = None,
                         at: datetime | None = None) -> list[dict[str, Any]]:
    """Record the provider's own request ceilings, learned from what it said when it refused."""
    moment = at or datetime.now(timezone.utc)
    learned: list[dict[str, Any]] = []
    for window, wanted in (("minute_requests", per_minute), ("day_requests", per_day)):
        if wanted is not None:
            learned.append(_learn_window(conn, provider_id=provider_id, model_id=model_id,
                                         window=window, wanted=wanted, moment=moment))
    return learned


def learn_refusal(conn: psycopg.Connection, *, provider_id: str, model_id: str, error: Any,
                  at: datetime | None = None) -> list[dict[str, Any]]:
    """Teach the reservation what a refusal said, on the window the refusal actually named.

    Tokens per minute and requests per minute are different resources: a refusal about a token
    window says nothing about how many calls fit, and recording a token ceiling as a request
    ceiling leaves the token window with no ceiling at all. That is not a cosmetic difference: the
    reservation checks the token window, so an unrecorded token ceiling lets every call through
    locally and the provider refuses it with the 429 the accounting exists to avoid.
    """
    moment = at or datetime.now(timezone.utc)
    kind = getattr(error, "window_kind", None)
    limit = getattr(error, "window_limit", None)
    if limit is None:
        limit = getattr(error, "minute_limit", None)
    learned: list[dict[str, Any]] = []
    if limit is not None:
        window = {"tokens_per_minute": "minute", "requests_per_minute": "minute_requests"}.get(
            str(kind), "minute_requests")
        learned.append(_learn_window(conn, provider_id=provider_id, model_id=model_id,
                                     window=window, wanted=int(limit), moment=moment))
    day = getattr(error, "day_limit", None)
    if day is not None:
        learned.append(_learn_window(conn, provider_id=provider_id, model_id=model_id,
                                     window="day_requests", wanted=int(day), moment=moment))
    return learned


def reserve(conn: psycopg.Connection, *, provider_id: str, model_id: str, tokens_in: int,
            tokens_out: int, tier: str | None = None, data_class: str | None = None,
            at: datetime | None = None) -> Reservation:
    """Hold an estimate in every window before the call is made.

    Every window is checked before any of them is written, so a refusal leaves no half
    reservation behind.
    """
    if tokens_in < 0 or tokens_out < 0:
        raise QuotaRefused("a reservation cannot be negative")
    if tier == "T1" and data_class not in RESERVED_FOR:
        raise QuotaRefused(
            f"T1 capacity is reserved for {' and '.join(RESERVED_FOR)} work, not {data_class!r}")
    moment = at or datetime.now(timezone.utc)
    tokens = tokens_in + tokens_out
    # a reservation made after a reset starts in the new window, not the spent one
    roll_window(conn, provider_id=provider_id, model_id=model_id, at=moment)
    rows = {window: _state_row(conn, provider_id, model_id, window) for window in WINDOWS}
    request_rows = {window: _state_row(conn, provider_id, model_id, window)
                    for window in REQUEST_WINDOWS}
    for window, row in {**rows, **request_rows}.items():
        if row is None:
            continue
        limit = row["limit"]
        asked = tokens if window in WINDOWS else 1
        if limit is not None and row["used"] + row["reserved"] + asked > limit:
            raise QuotaExhausted(
                f"{provider_id}/{model_id} has no room in its {window} window: "
                f"{row['used']} used, {row['reserved']} reserved, {limit} allowed",
                window_kind=window,
                resets_at=row["resets_at"] or _next_reset(window, moment),
            )
    for window, row in rows.items():
        resets_at = _next_reset(window, moment)
        if row is None:
            db.x(
                conn,
                """
                INSERT INTO quota_state (provider_id, model_id, window_kind, used, reserved, resets_at)
                VALUES (%s, %s, %s, 0, %s, %s)
                """,
                (provider_id, model_id, window, tokens, resets_at),
            )
        else:
            db.x(
                conn,
                """
                UPDATE quota_state SET reserved = reserved + %s, resets_at = COALESCE(resets_at, %s)
                 WHERE provider_id = %s AND model_id = %s AND window_kind = %s
                """,
                (tokens, resets_at, provider_id, model_id, window),
            )
    for window in REQUEST_WINDOWS:
        row = request_rows[window]
        resets_at = _next_reset(window, moment)
        if row is None:
            db.x(conn,
                 """
                 INSERT INTO quota_state (provider_id, model_id, window_kind, used, reserved,
                                          resets_at)
                 VALUES (%s, %s, %s, 0, 1, %s)
                 """,
                 (provider_id, model_id, window, resets_at))
        else:
            db.x(conn,
                 "UPDATE quota_state SET reserved = reserved + 1, resets_at = COALESCE(resets_at, %s) "
                 "WHERE provider_id = %s AND model_id = %s AND window_kind = %s",
                 (resets_at, provider_id, model_id, window))
    return Reservation(provider_id=provider_id, model_id=model_id, tokens_in=tokens_in,
                       tokens_out=tokens_out, reserved_at=moment, _mint=_MINT)


def settle(conn: psycopg.Connection, reservation: Reservation, *, tokens_in: int, tokens_out: int,
           usage_available: bool = True, at: datetime | None = None,
           requests_used: int = 1) -> None:
    """Release the estimate and move the counters by what the provider actually reported.

    Missing usage releases the estimate and moves `used` by nothing: the window is left as it
    was rather than being credited with a number nobody measured.
    """
    reported = tokens_in + tokens_out if usage_available else 0
    for window in WINDOWS:
        db.x(
            conn,
            """
            UPDATE quota_state
               SET reserved = GREATEST(reserved - %s, 0), used = used + %s
             WHERE provider_id = %s AND model_id = %s AND window_kind = %s
            """,
            (reservation.tokens, reported, reservation.provider_id, reservation.model_id, window),
        )
    # the request windows count requests, not tokens: one reservation held one request, and it is
    # counted as used here whether or not the provider reported tokens, because it was sent
    for window in REQUEST_WINDOWS:
        db.x(
            conn,
            """
            UPDATE quota_state
               SET reserved = GREATEST(reserved - 1, 0), used = used + %s
             WHERE provider_id = %s AND model_id = %s AND window_kind = %s
            """,
            (max(int(requests_used), 0), reservation.provider_id, reservation.model_id, window),
        )


def release(conn: psycopg.Connection, reservation: Reservation) -> None:
    """Give the estimate back and credit nothing: the call reported no usage to credit.

    This is the failure path of the single execution path. It is ``settle`` with nothing
    measured, which is a different thing from a successful call whose provider said nothing.
    """
    settle(conn, reservation, tokens_in=0, tokens_out=0, usage_available=False, requests_used=0)


def record_estimate(conn: psycopg.Connection, attempt_id: str, *, tokens_in: int,
                    tokens_out: int) -> dict[str, Any]:
    db.x(conn, "UPDATE attempt SET tokens_estimated_in = %s, tokens_estimated_out = %s WHERE id = %s",
         (tokens_in, tokens_out, attempt_id))
    row = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))
    assert row is not None
    return row


def record_usage(conn: psycopg.Connection, attempt_id: str, *, tokens_in: int, tokens_out: int,
                 usage_available: bool = True, reasoning_tokens: int | None = None) -> dict[str, Any]:
    """Store what the provider reported. No usage means no numbers at all, not zeros that add up.

    ``reasoning_tokens`` is stored only when the provider reported it, and only on a schema that has
    the column: a call that reported none leaves the field absent rather than writing a zero.
    """
    if not usage_available and (tokens_in or tokens_out):
        raise QuotaRefused("an attempt with no usage cannot carry token counts")
    db.x(conn, "UPDATE attempt SET tokens_in = %s, tokens_out = %s, usage_available = %s WHERE id = %s",
         (tokens_in, tokens_out, usage_available, attempt_id))
    if reasoning_tokens is not None and _has_column(conn, "attempt", "reasoning_tokens"):
        db.x(conn, "UPDATE attempt SET reasoning_tokens = %s WHERE id = %s",
             (int(reasoning_tokens), attempt_id))
    row = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))
    assert row is not None
    return row


def _has_column(conn: psycopg.Connection, table: str, column: str) -> bool:
    """Whether this schema carries the column. A pre-migration database answers no."""
    row = db.q1(
        conn,
        "SELECT 1 AS present FROM information_schema.columns "
        "WHERE table_name = %s AND column_name = %s",
        (table, column),
    )
    return row is not None


def reconcile(conn: psycopg.Connection, attempt: dict[str, Any]) -> dict[str, Any]:
    """Compare the estimate with the reported usage. The tolerance comes from the registry.

    The arithmetic is budget.reconciliation_verdict's, and this module applies it: one rule, one
    implementation, so what a call is judged by and what the review bundle prints cannot drift.
    """
    in_force = tolerance(conn)
    return budget.reconciliation_verdict(
        float(in_force["input"]["tolerance_pct"]),
        float(in_force["output"]["tolerance_pct"]),
        estimated_in=attempt["tokens_estimated_in"],
        estimated_out=attempt["tokens_estimated_out"],
        reported_in=attempt["tokens_in"],
        reported_out=attempt["tokens_out"],
        usage_available=bool(attempt["usage_available"]),
    )
