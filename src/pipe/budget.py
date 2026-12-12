"""Output-token budgets, and the headroom a reasoning model spends inside the same budget.

A reasoning model bills its thinking to the completion budget the caller asked for: the tokens
spent reasoning and the tokens spent answering come out of one number. Ask for a 1024-token
completion from a model that reasons and the answer is truncated, not because the request was
wrong but because most of the budget went to thinking the caller never sees.

So the number a caller asks for is the answer it wants, and the number the provider is asked for
is that plus the headroom the model needs to think. The model choice is not changed by this: a
reasoning model still reasons, and a model that does not reason is asked for exactly what the
caller wanted.
"""
from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any

# The p95 of what six real calls reported, and nothing more than that: 54, 84, 96, 100, 117 and 333
# reasoning tokens on gpt-oss-120b, which is 333. The sample is
# fixtures/reasoning-headroom-sample.json and a test ties this number to it, so the two cannot drift
# apart. The top of the sample came from adding constraints rather than length, and a stage holding a
# schema, a conflict and a budget at once sits above it, so it is the nearest hard shape measured
# rather than a ceiling. That is affordable
# because a completion cut at the budget is its own class and is held, never repaired, so an
# underestimated headroom fails visibly and cheaply instead of silently truncating an answer.
# Once attempts report reasoning tokens, ``observed_headroom`` replaces this with their percentile.
# It is headroom added to the caller's budget, not a cap.
REASONING_HEADROOM_TOKENS = 333

# Which percentile of observed reasoning the headroom has to cover. Most calls think less than the
# worst one, and paying the maximum on every call buys prompt room nothing needs.
HEADROOM_PERCENTILE = 95

# Below this many samples a percentile is not a distribution: nearest-rank p95 of 19 calls is the
# 19th, which is the observed maximum. That is the conservative choice and it stays, but the number
# must say so rather than dressing a maximum up as a percentile.
HEADROOM_MIN_SAMPLE = 20

# Every model in this family reasons before it answers, whatever a provider prefixes its id with:
# the same model is served as "openai/gpt-oss-120b", as "openai/gpt-oss-20b", and as a bare
# "gpt-oss-120b". Orchestration knows the family, never which provider serves it.
REASONING_FAMILY = "gpt-oss"

# Families whose thinking is paid for out of the completion budget. muse-ember is here because the
# live model list says so: ``"reasoning": {"mandatory": true, "default_effort": "max"}``. Its
# reasoning is not optional and, left unsent, it runs at max and eats an entire stage-sized answer,
# which is how a 2048-token ask came back with no content at all.
REASONING_FAMILIES: tuple[str, ...] = (REASONING_FAMILY, "muse-ember")

# What each family's request is capped at, in completion tokens. gpt-oss is the free tier of the
# hosted route it was first run on (8,000 tokens a minute, prompt and completion together). muse-ember's number is the
# ``max_completion_tokens`` the live model list publishes for its top provider: 524,288.
REQUEST_CEILINGS: dict[str, int] = {REASONING_FAMILY: 8000, "muse-ember": 524288}


def is_reasoning_model(model_id: str) -> bool:
    """Whether ``model_id`` names a model whose reasoning shares the completion budget."""
    lowered = (model_id or "").lower()
    return any(family in lowered for family in REASONING_FAMILIES)


def request_ceiling(model_id: str) -> int | None:
    """The completion ceiling this model's provider publishes, or None when none was read."""
    lowered = (model_id or "").lower()
    for family, ceiling in REQUEST_CEILINGS.items():
        if family in lowered:
            return ceiling
    return None


# What a family accepts for reasoning_effort. A value outside it comes back from the provider as a
# 400, which costs a call to learn, so it is refused here instead. muse-ember's list is the
# ``supported_efforts`` the live model list publishes.
SUPPORTED_EFFORTS: dict[str, tuple[str, ...]] = {
    REASONING_FAMILY: ("low", "medium", "high"),
    "muse-ember": ("minimal", "low", "medium", "high", "xhigh", "max"),
}


def supported_efforts(model_id: str) -> tuple[str, ...]:
    """The effort values this model accepts, or none if it does not take one at all."""
    for family, efforts in SUPPORTED_EFFORTS.items():
        if family in (model_id or "").lower():
            return efforts
    return ()


def validate_effort(model_id: str, effort: str | None) -> str | None:
    """The effort to send, or a refusal naming what the family does accept."""
    if not effort:
        return None
    allowed = supported_efforts(model_id)
    if not allowed:
        # a model that takes no effort has none to send; the declared value is not applicable
        return None
    if effort not in allowed:
        raise ValueError(
            f"{effort!r} is not a reasoning effort {model_id} accepts: it takes "
            f"{', '.join(allowed)}")
    return effort


# What a corrected ask adds on top of the reasoning a cut call actually spent. It is not a
# measurement: a call cut at the budget reports what it spent before it was stopped, and the true
# need is above that, so the retry asks for the observed count plus this margin. A source literal
# with a test that holds it, for the same reason the headroom has one: a margin a caller could set
# would be a way to buy prompt room by making the retry fail.
#
# Basis, and its expiry: 128 is unmeasured. It stands for the distance between what a cut call
# reported and what it would have needed, which no call has yet measured, so it is a margin wide
# enough to cover a short continuation rather than a computed figure. It expires when there are
# samples of the same shape from the same stage: the margin then becomes the observed spread
# between consecutive calls at that stage rather than a constant, and this literal goes away with a
# record of what replaced it. Until then a reader should read 128 as "not yet measured", not as a
# measurement.
TRUNCATION_MARGIN_TOKENS = 128


# The floor under what a reasoning model is asked for as a completion. The provider's own guidance
# for this family puts the practical completion floor at about 1500 to 2000 tokens: below it the
# model spends the budget thinking and the answer never arrives, whatever a headroom sample says.
# The guidance is recorded with its source in
# docs/00-m0-decisions/provider-terms-recommendation-m2-step10-2026-12-09-e74da3a3.md; orchestration
# knows the family and never the provider that serves it, which is why no provider is named here. The
# bottom of that range is the number here, because the answer is what the caller wants on top of it
# and a stage that wants a short answer should still be able to get one.
#
# It is a source literal with a test that holds it, for the same reason the headroom has one, and it
# is documentation rather than measurement: no call in the sample was completed below 1500. It
# expires when completed calls at a lower ask exist, and the floor then becomes the lowest ask that
# actually completed, measured rather than read. A model that does not reason is never floored:
# nothing of its budget is spent thinking, so its ask is its answer.
COMPLETION_FLOOR_TOKENS = 1500


def observed_headroom(observed: Iterable[int]) -> int | None:
    """The headroom a percentile of recorded reasoning spends supports, or None if nothing recorded.

    None is the answer that matters: it says the pipeline has no measurement, and a caller that
    turns None into zero would silently ask every reasoning model for exactly its answer and
    truncate it. Nearest-rank, so the result is always a number some call actually spent.
    """
    values = sorted(int(v) for v in observed)
    if not values:
        return None
    rank = max(math.ceil(HEADROOM_PERCENTILE / 100 * len(values)), 1)
    return values[rank - 1]


def output_budget(model_id: str, wanted: int, *, headroom: int | None = None) -> int:
    """The completion budget to ask the provider for, given the answer size the caller wants.

    A caller's 1024 stays 1024 for a model that does not reason. For one that does it becomes
    1500: 1024 plus the measured headroom of 333 is 1357, the completion floor of 1500 is above
    that, and the floor is what is asked. ``headroom`` is
    the observed percentile when one exists; the constant stands only while nothing is recorded.
    """
    asked = max(int(wanted), 1)
    if is_reasoning_model(model_id):
        room = REASONING_HEADROOM_TOKENS if headroom is None else max(int(headroom), 0)
        return max(asked + room, COMPLETION_FLOOR_TOKENS)
    return asked


def prompt_allowance(ceiling: int, completion_ask: int) -> int:
    """What is left for the prompt when the whole request has to fit ``ceiling`` tokens.

    The ceiling covers the prompt plus the completion, and ``completion_ask`` is the completion the
    request will actually ask for, taken from ``output_budget`` so the floor and the headroom are
    already inside it and cannot be left out by a caller. A window of 8000 with a 1024-token answer
    on gpt-oss leaves 8000 - 1500 = 6500 tokens of prompt, because 1500 is the floor under what that
    model is asked for; on a model that does not reason it leaves 8000 - 1024 = 6976. Shrinking the
    prompt to the ceiling itself re-sends a request that is still over it and earns a second 413.
    """
    return max(int(ceiling) - int(completion_ask), 0)


def reconciliation_verdict(tolerance_in_pct: float, tolerance_out_pct: float, *,
                           estimated_in: int | None, estimated_out: int | None,
                           reported_in: int | None, reported_out: int | None,
                           usage_available: bool) -> dict[str, Any]:
    """Compare an estimate with what the provider reported, direction by direction.

    Pure arithmetic: no connection, no reservation, no writes. Each direction is judged by its own
    tolerance and carries its own status, because the two estimates miss differently: the prompt is
    counted before the call and the completion is not. An estimate of zero in one direction is
    unestimated for that direction, never a hundred percent miss, and the other direction is still
    judged and printed.

    A call with one unjudged direction is not fully reconciled, and a call whose provider reported
    no usage is not reconciled at all.
    """
    tolerances = {"input": float(tolerance_in_pct), "output": float(tolerance_out_pct)}
    estimates = {"input": int(estimated_in or 0), "output": int(estimated_out or 0)}
    reported = {"input": int(reported_in or 0), "output": int(reported_out or 0)}

    directions: dict[str, dict[str, Any]] = {}
    for name in ("input", "output"):
        estimate = estimates[name]
        entry: dict[str, Any] = {
            "estimate": estimate,
            "reported": reported[name] if usage_available else None,
            "delta": None,
            "delta_pct": None,
            "tolerance_pct": tolerances[name],
        }
        if not usage_available:
            entry.update(status="unavailable",
                         reason="the provider reported no usage for this call")
        elif estimate == 0:
            entry.update(status="unestimated",
                         reason="the estimate was not recorded for this direction")
        else:
            delta = reported[name] - estimate
            delta_pct = abs(delta) / estimate * 100
            entry.update(delta=delta, delta_pct=delta_pct)
            if delta == 0:
                entry["status"] = "exact"
            elif delta_pct <= tolerances[name]:
                entry["status"] = "within_tolerance"
            else:
                entry["status"] = "outside_tolerance"
        directions[name] = entry

    failing = [name for name, entry in directions.items()
               if entry["status"] == "outside_tolerance"]
    unjudged = [name for name, entry in directions.items()
                if entry["status"] in ("unavailable", "unestimated")]

    if not usage_available:
        status = "unavailable"
        reason = "the provider reported no usage, so there is nothing to reconcile against"
    elif failing:
        status = "outside_tolerance"
        reason = "outside the recorded tolerance on " + " and ".join(failing) + " tokens"
    elif unjudged:
        status = "unestimated"
        reason = ("not judged on " + " and ".join(unjudged)
                  + " tokens: a call with one unjudged direction is not fully reconciled")
    elif all(entry["status"] == "exact" for entry in directions.values()):
        status = "exact"
        reason = "both directions matched the report exactly"
    else:
        status = "within_tolerance"
        reason = "both directions are inside the recorded tolerance"

    return {
        "status": status,
        "counted_as_reconciled": bool(not failing and not unjudged),
        "directions": directions,
        "failing": failing,
        "reason": reason,
    }
