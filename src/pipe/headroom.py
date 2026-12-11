"""The reasoning headroom a stage is given, and where the number came from.

One implementation, because two callers need the same number for two different moments: the build
of a request, and the correction of a call that was cut at its budget. A correction that read the
headroom baked into the failed row would use the number that was already too small; it reads the
sample again, here, so a stage whose other calls landed in the sample between the build and the
failure is corrected with the newest number.
"""
from __future__ import annotations

from typing import Any

import psycopg

from . import budget as budget_mod
from . import db


def for_stage(conn: psycopg.Connection, *, stage_id: str | None, model_id: str,
              reasoning_effort: str | None,
              exclude_attempt_id: str | None = None) -> tuple[int, str]:
    """The tokens added for thinking for this model at this effort, and where the number comes from.

    Scoped to the model and the effort the call will use, because the two are not interchangeable:
    a 120b thinking hard and a 20b thinking little report very different numbers, and a sample that
    mixes them makes the expensive stage set the number every stage pays for. Stage calls only
    (author and repair): a probe call is not a stage and must not set a stage's headroom.

    The basis travels with the number so a reader can tell a measurement from an assumption without
    reading the code, and below ``HEADROOM_MIN_SAMPLE`` it says the number is the observed maximum
    rather than calling it a percentile.

    ``exclude_attempt_id`` is for the caller that is correcting a call which was just cut: that row's
    count is censored at the ask it was given, and it is the one row a correction must not read, or
    the retry would be built from the number that was already too small.
    """
    present = db.q1(
        conn,
        "SELECT 1 AS present FROM information_schema.columns "
        "WHERE table_name = 'attempt' AND column_name = 'reasoning_tokens'",
    )
    def _reported(stage: str | None) -> list[int]:
        if present is None:
            return []
        params: tuple[Any, ...] = ((model_id, reasoning_effort) if stage is None
                                   else (model_id, reasoning_effort, stage))
        if exclude_attempt_id is not None:
            params = (*params, exclude_attempt_id)
        rows = db.q(
            conn,
            # A cut call's count is censored at the ask it was given, so it is a floor and not a
            # sample: letting one in would drag a stage's own headroom down to the budget it was
            # cut at, which is the number that was already too small.
            "SELECT reasoning_tokens FROM attempt "
            " WHERE reasoning_tokens IS NOT NULL AND error_class IS DISTINCT FROM 'output_truncated' "
            "   AND model_id = %s "
            "   AND reasoning_effort_applied IS NOT DISTINCT FROM %s "
            "   AND kind IN ('author', 'repair')"
            + (" AND stage_id = %s" if stage is not None else "")
            + (" AND id <> %s" if exclude_attempt_id is not None else ""),
            params)
        return [int(row["reasoning_tokens"]) for row in rows]

    # A stage's own calls first, because the spread across shapes is six times over and one number
    # cannot be right for both ends of it; then this model at this effort; then the recorded sample.
    observed = _reported(stage_id) if stage_id is not None else []
    scope = "this stage"
    if not observed:
        observed = _reported(None)
        scope = "this model at this effort"
    measured = budget_mod.observed_headroom(observed)
    where = f"{model_id or 'unknown model'} at {reasoning_effort or 'no declared effort'}"
    if measured is None:
        return budget_mod.REASONING_HEADROOM_TOKENS, (
            f"no call at {where} has reported reasoning tokens, so the recorded sample stands: p95 "
            "of six real calls, the hardest of them a constrained extraction, and not a ceiling")
    if len(observed) < budget_mod.HEADROOM_MIN_SAMPLE:
        return measured, (
            f"the observed maximum of {len(observed)} call(s) at {where} ({scope}): below "
            f"{budget_mod.HEADROOM_MIN_SAMPLE} samples a percentile is the maximum")
    return measured, (f"p{budget_mod.HEADROOM_PERCENTILE} of {len(observed)} calls at {where} "
                      f"({scope})")

