# M2 step 8: the context budget per tier

What this document is: the documented budget per tier that M2 step 8 asks for. The numbers live
here and in `TIER_SHARES` in `src/pipe/context.py`, and a test holds the two together, so this
table cannot drift away from the code that packs against it.

## The budget

The total context budget for a call is the model's context window, read from the registry against
the stage's pin (`runner._context_budget`). A model row with no window has no budget, and then the
prompt is built whole rather than packed, which is what step 6 already does.

The total budget is divided between the four tiers in these documented shares.

| Tier | What it carries | Share of the context budget |
| --- | --- | --- |
| P0 | the role, the task and the constraints | 40% |
| P1 | the project packs | 30% |
| P2 | the upstream inputs | 20% |
| P3 | the catalog material: known mistakes and the checklist | 10% |

P0 and P1 together are the protected share: 70% of the budget.

## What the shares mean, and what they do not mean

They are an allowance, not a truncation rule. A tier that uses less than its share leaves the rest
to the others; nothing is padded to fill a share. The shares exist so that the budget is a
documented policy rather than one number whose division is decided case by case, and so that a
change in how the budget is split is a change to this table and to `TIER_SHARES` together.

They are never a reason to truncate protected content. P0 and P1 are not dropped, not truncated and
not summarised under any budget. The ladder gives way in this order: drop P3, summarise P2 within
its own budget, drop P2. If the protected content alone is larger than the total budget, no amount
of dropping or summarising helps, and the pack is refused.

## What a refusal says

A refusal names the protected content that could not fit, item by item, with the tokens each item
costs and the budget it was measured against, and it carries the same facts as structured fields
(`protected_keys`, `protected_tokens`, `budget`) so a caller or a test does not have to parse the
message. A refusal is a `ContextOverflow`, which step 6 classifies as `context_overflow` on the
attempt; the stage follows its existing escalation and is never moved to failed by the overflow
alone.

## What a reduced pack records

Every reduction writes a record on the attempt: the items removed, the items summarised, the pack
hash of what was actually sent, the protected items kept, and, added in step 8, the total budget
and the per-tier allowances the pack was measured against. The record reaches the bundle's context
reduction section, so a reduced run cannot be read as a full-context run. The step 8 additions to
the record are stored and are deliberately not rendered into the bundle: the bundle's context
reduction section is unchanged, so a bundle written before step 8 renders byte for byte as it did.
