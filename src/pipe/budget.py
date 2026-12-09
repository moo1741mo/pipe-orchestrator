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

# An assumption, not a measurement: roughly what a gpt-oss model spends reasoning before it starts
# answering. It stands until recorded usage sets it from completion_tokens_details.reasoning_tokens.
# It is headroom added to the caller's budget, not a cap.
REASONING_HEADROOM_TOKENS = 3000

# Every model in this family reasons before it answers, whatever a provider prefixes its id with:
# the same model is served as "openai/gpt-oss-120b", as "openai/gpt-oss-20b", and as a bare
# "gpt-oss-120b". Orchestration knows the family, never which provider serves it.
REASONING_FAMILY = "gpt-oss"


def is_reasoning_model(model_id: str) -> bool:
    """Whether ``model_id`` names a model whose reasoning shares the completion budget."""
    return REASONING_FAMILY in (model_id or "").lower()


# What a family accepts for reasoning_effort. A value outside it comes back from the provider as a
# 400, which costs a call to learn, so it is refused here instead.
SUPPORTED_EFFORTS: dict[str, tuple[str, ...]] = {REASONING_FAMILY: ("low", "medium", "high")}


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
        raise ValueError(
            f"{model_id} does not take a reasoning effort, so {effort!r} cannot be sent to it")
    if effort not in allowed:
        raise ValueError(
            f"{effort!r} is not a reasoning effort {model_id} accepts: it takes "
            f"{', '.join(allowed)}")
    return effort


def output_budget(model_id: str, wanted: int) -> int:
    """The completion budget to ask the provider for, given the answer size the caller wants.

    A caller's 1024 stays 1024 for a model that does not reason, and becomes 4024 for one that
    does, so the answer the caller asked for survives the thinking in front of it.
    """
    asked = max(int(wanted), 1)
    if is_reasoning_model(model_id):
        return asked + REASONING_HEADROOM_TOKENS
    return asked


def prompt_allowance(ceiling: int, answer_budget: int, headroom: int = 0) -> int:
    """What is left for the prompt when the whole request has to fit ``ceiling`` tokens.

    The ceiling covers the prompt plus the completion, and the completion asked for is the answer
    the caller wants plus the reasoning headroom. A 413 at a ceiling of 8000 with a 1024-token
    answer therefore leaves 8000 - (1024 + 3000) = 3976 tokens of prompt. Shrinking the prompt to
    the ceiling itself re-sends a request that is still over it and earns a second 413.
    """
    return max(int(ceiling) - (int(answer_budget) + int(headroom)), 0)
