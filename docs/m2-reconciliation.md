# M2 reconciliation: the plan, the reviewer's entry conditions, and this tree

Written 11 December 2026 on branch `m2-router-and-adapters`, cut from merged main at a9f34c8.

The M2 execution plan (`docs/m2-execution-plan.md`, revision 8) says no implementation begins until
the revision is available for review. This note is that step for this tree: it records what the
plan and the reviewer's entry conditions require, what the merged tree already carries, and what M2
still has to add. Nothing below is a claim about a run that has not happened; where a number is
quoted it is a number I produced on this tree today, and the command is named.

## 1. The reviewer's entry conditions, checked against this tree

| Condition | State on this tree | Evidence |
| --- | --- | --- |
| The seven data-model invariants enforced by the database itself, with violation tests passing | Enforced and passing | `M1-INVARIANTS` exit 0, 5670 ms, run today on a9f34c8 with `scripts/m1_gates.py --only` |
| Models, tiers and pins existing only as registry rows, with migrations that apply up and down on real Postgres | Holds; 29 migrations | `M1-MIGRATIONS` exit 0, 405 ms; `M1-SCHEMA-EQUALITY` exit 0, 387 ms (pg_dump identical after down and up) |
| Every provider's allowed data classes set by hand from its current terms, with the terms URL and the date recorded, free tiers synthetic and public only | Holds for the two providers that have rows | `fixtures/registry.json`: groq and openrouter carry `allowed_data_classes` `["synthetic","public"]`, a `terms_url` and a `terms_checked_on` of 2026-12-05 and 2026-12-10, both inside the 90-day freshness window in `src/pipe/terms.py` |
| The M1 battery green on M2's own tree, which means the battery runs there rather than being inherited from a5a442f1 | Not satisfied yet, and not claimed | The 32-gate pass is recorded against tree a5a442f1 at round4-candidate 98e2ecc. This tree measures 633fb185, and `M1-CHECKLIST` refuses on it by its own words because the run its pointer names was produced on another tree |

Open question on the third row, recorded rather than settled: Gemini has an adapter
(`src/pipe/adapters/gemini.py`) and no provider row. The plan's "three built, one activated" allows
a provider to exist as implemented only, so whether the reviewer wants a terms row and data classes
for a provider that is never configured is a question for the reviewer, not a gap I will close by
guessing.

## 2. What the merged tree already carries

The router, the routed-call boundary, the three adapters, the registry and pins, the terms and
activation records, quota accounting, the headroom and budget arithmetic, the failure taxonomy and
the context packer all exist on this tree: they were built in rounds 24 and 25 and are what the M1
battery measured. M2 is therefore not a greenfield milestone on this tree. What M2 owes is the
work the plan's steps 1 to 11 describe that is still missing or still unproven, and a battery on
M2's own tree.

## 3. What M2 adds, in the plan's order

1. Step 1: the activation model's three states kept distinct, with the refusals the plan lists (a
   dormant provider cannot be selected, a provider with missing or stale terms cannot be
   activated, a non-null date is not sufficient), each with a test that bites.
2. Step 2: the adapter interface held at one boundary, with the plan's five tests (router depends
   only on the interface; disabling one adapter leaves unrelated routing intact; a dormant adapter
   cannot open a network call; no provider code in orchestration; malformed or usage-less responses
   handled safely).
3. Step 3: a stage cannot run unless its pinned model belongs to the activated provider and meets
   the capability and data-class restrictions, and there is no automatic provider selection.
4. Step 4: each provider's current terms read and recorded by hand with URL and date, before any
   activation depends on them. This step reaches the outside world only to read published terms.
5. Steps 5 to 9, independent of each other once 1 to 3 are in: the routing decision wired into the
   routed call and persisted against the exact attempt; quota accounting and reconciliation at the
   settled tolerance; the circuit breaker and `waiting_capacity` parking and resumption; the
   context packer's P0/P1 integrity with the R8-1 ladder; the deviation flag and no implicit
   fallback.
6. Step 10: the only step that may make live provider calls, last.
7. Step 11: the bundle carries activation, dormant-isolation, terms-review, quota-wall and
   unmeasured-result evidence, and names the commit it was built from.

## 4. The choices that are settled, so they are not re-opened in code review

- Token reconciliation tolerance: 5 percent on output tokens, 10 percent on input estimates, and a
  hard failure for any call where the provider reports no usage at all.
- Bake-off tiers: T1 is a clean pass on the contract and schema tasks with no Blocker across two
  consecutive runs; T2 is a pass with Minor defects only; anything needing a repair round is T3.
- The confidential worker pool exists in M2 with the boundary canary as its only exercise; no other
  confidential path is built.

## 5. The obstacle I expect first

The battery is coupled to a run and a checklist that describe a5a442f1, and `M1-CHECKLIST` refuses
on any other tree by design. A battery on M2's tree therefore needs its own checklist regenerated
from a run on that tree, which means pointing the carrier workflow at this branch and re-proving its
step sequence. That is also where the two red `ci.yml` jobs would matter, if they matter at all:
they fail today on the hosted image's unprivileged-userns restriction, and the carrier workflow
already carries the lift that `ci.yml` lacks. Nothing in `ci.yml` is touched on this branch, and if
the M2 battery cannot run without that change it is reported for a decision rather than made.
