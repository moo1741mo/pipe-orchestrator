"""Context reduction ladder: what goes when the context does not fit, and what never goes.

P0 and P1 are protected: they are never dropped, never truncated and never summarised, so the
protected content of a reduced pack is byte-identical to the same content in the full pack. What
gives way, in order, is P3, then P2 summarised within its budget, then P2 dropped. If it still does
not fit the pack is refused with a ContextOverflow rather than quietly truncated.

A reduced pack is a materially different input, so every reduction leaves a record: which items
were removed, which were summarised, the resulting pack hash, and whether the run proceeded
reduced. The record is what makes a reduced run impossible to mistake for a full one.
"""
from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from .failures import ContextOverflow

PRIORITIES = ("P0", "P1", "P2", "P3")
PROTECTED = ("P0", "P1")

# The documented budget per tier, as shares of the context budget. The same numbers are in
# docs/m2-step8-context-budget.md and a test holds the two together, so neither can drift.
TIER_SHARES = {"P0": 0.40, "P1": 0.30, "P2": 0.20, "P3": 0.10}
PROTECTED_SHARE = sum(TIER_SHARES[priority] for priority in PROTECTED)

# The summarisation budget for one P2 item: a quarter of what it cost, and never less than a token.
# A summary that is allowed to grow is not a reduction, so the ladder enforces this rather than
# trusting whatever the summariser returns.
SUMMARISE_SHARE = 0.25


@dataclass(frozen=True)
class Item:
    key: str
    priority: str
    text: str

    def __post_init__(self) -> None:
        if self.priority not in PRIORITIES:
            raise ContextOverflow(f"{self.key}: unknown priority {self.priority!r}")

    @property
    def tokens(self) -> int:
        return len(self.text) // 4


@dataclass(frozen=True)
class Pack:
    items: tuple[Item, ...]
    record: dict[str, Any]

    @property
    def tokens(self) -> int:
        return sum(item.tokens for item in self.items)

    @property
    def pack_hash(self) -> str:
        return str(self.record["pack_hash"])

    @property
    def reduced(self) -> bool:
        return bool(self.record["reduced"])


def pack_hash(items: Iterable[Item]) -> str:
    """The identity of a pack: its items in a fixed order, with priority and text."""
    digest = hashlib.sha256()
    for item in sorted(items, key=lambda i: (i.priority, i.key)):
        digest.update(f"{item.priority}\x00{item.key}\x00{item.text}\x00".encode())
    return digest.hexdigest()


def _fits(items: Iterable[Item], budget: int) -> bool:
    return sum(item.tokens for item in items) <= budget


def tier_budgets(total: int) -> dict[str, int]:
    """The tokens each tier may occupy inside a total context budget, in the documented shares."""
    return {tier: int(total * share) for tier, share in TIER_SHARES.items()}


def summarise_budget(item: Item) -> int:
    """The tokens a P2 summary of this item may use."""
    return max(1, int(item.tokens * SUMMARISE_SHARE))


def _record(items: list[Item], *, removed: list[str], summarised: list[str],
            reduced: bool, budget: int) -> dict[str, Any]:
    items_hash = pack_hash(items)
    protected = [i for i in items if i.priority in PROTECTED]
    return {
        "pack_hash": items_hash,
        "items_hash": items_hash,
        "reduced": reduced,
        "removed": sorted(removed),
        "summarised": sorted(summarised),
        "kept_protected": sorted(i.key for i in protected),
        "tokens": sum(i.tokens for i in items),
        # Step 8: the budget the pack was measured against, and how it was divided. Stored, and
        # deliberately not rendered into the bundle, so the bundle's rendering is unchanged.
        "budget": budget,
        "tier_budgets": tier_budgets(budget),
        "protected_tokens": sum(i.tokens for i in protected),
        "protected_share_used": round(sum(i.tokens for i in protected) / budget, 4) if budget else None,
    }


def pack(items: list[Item], *, budget: int,
         summarise: Callable[[Item], str] | None = None) -> Pack:
    """Reduce to fit ``budget``, or refuse. P0 and P1 are never touched."""
    if _fits(items, budget):
        return Pack(items=tuple(items),
                    record=_record(items, removed=[], summarised=[], reduced=False, budget=budget))
    current = list(items)
    removed: list[str] = []
    summarised: list[str] = []

    dropped = [i for i in current if i.priority == "P3"]
    if dropped:
        current = [i for i in current if i.priority != "P3"]
        removed.extend(i.key for i in dropped)
        if _fits(current, budget):
            return Pack(items=tuple(current),
                        record=_record(current, removed=removed, summarised=summarised,
                                       reduced=True, budget=budget))

    # Summarise P2 before dropping it. The plan's literal order puts summarising after dropping P2,
    # which makes the rung unreachable: dropping P2 can only help when the protected content fits
    # without it, and in that case summarising was never needed. This order keeps every rung live.
    if summarise is not None and any(i.priority == "P2" for i in current):
        rewritten: list[Item] = []
        for item in current:
            if item.priority == "P2":
                allowed = summarise_budget(item) * 4
                rewritten.append(Item(key=item.key, priority="P2",
                                      text=summarise(item)[:allowed]))
                summarised.append(item.key)
            else:
                rewritten.append(item)
        current = rewritten
        if _fits(current, budget):
            return Pack(items=tuple(current),
                        record=_record(current, removed=removed, summarised=summarised,
                                       reduced=True, budget=budget))

    dropped = [i for i in current if i.priority == "P2"]
    if dropped:
        current = [i for i in current if i.priority != "P2"]
        removed.extend(i.key for i in dropped)
        if _fits(current, budget):
            return Pack(items=tuple(current),
                        record=_record(current, removed=removed, summarised=summarised,
                                       reduced=True, budget=budget))

    protected = sorted((i for i in current if i.priority in PROTECTED), key=lambda i: i.key)
    protected_tokens = sum(i.tokens for i in protected)
    named = ", ".join(f"{i.key} ({i.tokens} tokens)" for i in protected) or "none"
    raise ContextOverflow(
        "the context does not fit even after dropping P3, summarising P2 and dropping P2; "
        f"protected content alone is {protected_tokens} tokens against a budget of {budget}, "
        f"and these protected items cannot fit: {named}",
        reduced=True,
        protected_keys=[i.key for i in protected],
        protected_tokens=protected_tokens,
        budget=budget)
