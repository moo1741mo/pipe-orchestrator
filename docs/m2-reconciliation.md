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
| Every provider's allowed data classes set by hand from its current terms, with the terms URL and the date recorded, free tiers synthetic and public only | Holds for the two providers that have rows | `fixtures/registry.json`: groq and openrouter carry `allowed_data_classes` `["synthetic","public"]`, a `terms_url` and and a `terms_checked_on` of 2026-12-09 for groq and 2026-12-10 for openrouter, both inside the 90-day freshness window in `src/pipe/terms.py`. The 2026-12-05 dates in that file belong to the three local-stub rows, not to a provider |
| The M1 battery green on M2's own tree, which means the battery runs there rather than being inherited from a5a442f1 | Not satisfied yet, and not claimed | The 32-gate pass is recorded against tree a5a442f1 at round4-candidate 98e2ecc. This tree measures 633fb185, and `M1-CHECKLIST` refuses on it by its own words because the run its pointer names was produced on another tree |

### Gemini: implemented, and nothing else, on purpose

Gemini has an adapter (`src/pipe/adapters/gemini.py`) and no registry row, and that is the decided
state rather than an omission. The plan separates implemented, configured and activated, and says
implementation alone makes a provider usable for nothing. A registry row is not a neutral record: it
asserts that a person read that provider's current terms and hand-set its allowed data classes,
which nobody has done for Gemini. Adding one would also create a 90-day staleness obligation on
terms nobody read and a bake-off entry for a model that was never measured, and it would make the
tree look as though a decision had been taken that has not been.

What follows is enforced rather than described: `activation.require_activated` refuses Gemini and
names it, the router refuses a model row whose provider is not the activated one, and the database
refuses a model row that references a provider with no row at all. The three are held by
`tests/test_m2_gemini_implemented_only.py`. The rule lives in code and tests, not in the registry
fixtures, because it is a statement about what the data means rather than data.

### Two activation entries: ruled, and the plan is what changed

The plan says the allowlist holds exactly one entry in M2. `fixtures/provider_activation.json` holds
two: groq, on the record `docs/00-m0-decisions/11-owner-decisions-2026-12-09.md`, and openrouter, on
`docs/00-m0-decisions/14-openrouter-free-2026-12-10.md`.

Record 14 is the later decision and it is written to the standard the plan sets for one: a numbered
document that quotes the owner's messages verbatim with their times, and it opens by saying it
supersedes the provider choice in record 12 for the live route. Its two quoted messages, as they
stand in the file, are:

> طب انت معاك الاكونت سجل ب open router وشوف كل ال ai الفري اللي نقدر نشغل المشروع

(16:37 EET, glossed in the file as: sign in to OpenRouter and look at every free model we can run
the project on.)

> انا عاوز اخلص المشروه كامل 100 في الميه مع chatgpt ب senior عشان نقدر نجرب بقا ونرفع المشروع

(16:44 EET, glossed as: he wants the project finished completely, with a senior reviewer, so it can
be tried and shipped.)

Both entries are his own recorded decisions: record 11 for groq, record 14 for openrouter, each a
numbered document quoting his words. The plan's section 3 says the allowlist holds exactly one entry
in M2, and this tree holds two. The question is with him, put to him as a plain choice between the
two readings below, and nothing here is decided until he answers. Under the first, record 14 moves
the live route to OpenRouter's free models, which supersedes groq's activation in practice and
leaves the allowlist with one entry, OpenRouter. Under the second, record 14 supersedes record 12,
the provider-choice record, and says nothing about record 11, where groq's activation lives; the
first quoted message also asks for OpenRouter to be looked at rather than naming the provider the
pipeline must run on. On that reading the two entries are both his recorded decisions and the plan's
"exactly one entry in M2" is the statement that is out of date.

**Ruled on 11 December 2026.** The owner was asked which reading was his and delegated the choice
(relayed to this task as: اختار الافضل مع ChatGPT). The ruling: both entries stand, OpenRouter is
the provider the pipeline runs on, and groq's activation is not removed. The plan's "one entry in
M2" was the stale artifact, so the plan is what changed: revision 9 replaces that sentence with the
rule, quotes the 16:37 message above, and names both entries with their dates. The allowlist is
untouched.

The reasoning, recorded because it is the part that has to survive a later reader: record 11 is his
own authorization, quoting his answer at 12:10 on 9 December, with the terms read that day, the key
created in his account and the free-tier limits measured. Record 12 is the part that was delegated,
and record 14 supersedes record 12's pick and says in its own words that it is "not an allowlist
change beyond the one entry it names". Removing groq's entry would reverse an activation he
personally authorized, on the strength of a message that says it is not doing that.

The sequence, as it actually happened, because writing it as though the conflict never existed would
be a lie of omission: record 11, 9 December, says Groq and only Groq is activated. Record 14, 10
December, adds a second activation and makes OpenRouter the route the pipeline runs on. Both were
true at their own dates, and both are still true; what changed on 11 December is the plan's summary
sentence, which had frozen the earlier state.

Four tests now hold what only makes sense with two activations, in
`tests/test_m2_activation_pair.py`: the allowlist holds both recorded activations; the router never
treats the second activated provider as a candidate, and its refusal names both; a pin naming a
dormant provider refuses; and every stage pin's provider is activated, so a quiet removal from the
allowlist fails a test that names the pin and the provider it lost. The last one was proved by
committing the removal of the openrouter entry on a scratch branch: three of the five tests fail,
and pass again on the real tree. There is no "current provider" flag anywhere: the pin is the
selector, and changing a pin is a code change with a record.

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

## 5. Consequence for step 10, now that both activations stand

The boundary canary's configuration, as it must appear in the step-10 bundle: both free providers
enabled and both activated, stage pins on OpenRouter's free models, the project confidential, the
stage ending in `waiting_capacity`, and zero outbound connections to any provider host proved at the
network layer. The bundle names both providers, both model sets, the exact pins and the CI run id.

The bake-off runs on the pinned provider, OpenRouter, and the bundle says so and says why: groq's
models are activated but unpinned, so a bake-off that included them would measure models the
pipeline does not use.

## 6. The obstacle I expect first

The battery is coupled to a run and a checklist that describe a5a442f1, and `M1-CHECKLIST` refuses
on any other tree by design. A battery on M2's tree therefore needs its own checklist regenerated
from a run on that tree, which means pointing the carrier workflow at this branch and re-proving its
step sequence. That is also where the two red `ci.yml` jobs would matter, if they matter at all:
they fail today on the hosted image's unprivileged-userns restriction, and the carrier workflow
already carries the lift that `ci.yml` lacks. Nothing in `ci.yml` is touched on this branch, and if
the M2 battery cannot run without that change it is reported for a decision rather than made.

## The bundle gains sections 9 and 10, and the plan's eight keep their numbers

Plan step 11 asks the bundle to carry activation evidence, dormant isolation, the terms review,
quota-wall parking and resumption, the token reconciliation, and an explicit list of unmeasured
results. The format in plan section 4.2 has eight sections, so `render_bundle` now writes
`9. PROVIDER EVIDENCE` and `10. RECONCILIATION` after the asks, and section 8 closes with one line
pointing at both. The eight keep their order and their numbers, ASKS stays eighth, and the header
gains one line naming the four provider states, the way it already carries one line each for
source_tree and live_validation.

The reconciliation is its own section rather than part of section 9, and its verdict is not
computed there. `budget.reconciliation_verdict` is the pure comparison: it takes the tolerance and
the four numbers and returns the verdict and its reason, with no connection, no reservation and no
writes. `quota.reconcile` applies it, and the bundle prints it, so there is one implementation of
"within tolerance" rather than two that can drift. The call-path inspection keeps its rule that one
module reserves, and the bundle reads the tolerance row with a plain SELECT instead of importing the
reserving module.

Two consequences, both deliberate. The sections are written even when they have nothing to show,
and say what they do not claim: no capacity park in this project is reported as no park, not as a
clean run, and a bundle that names no git commit says so rather than reading the working tree for an
allowlist. And the golden files carry the new sections; the terms block prints the commit each row
was bound to, which moves with the tree, so that one line is masked from the golden comparison by a
pattern anchored to its exact shape, and the set of masks is asserted by a test so a further one
cannot be added quietly. The block's own evidence is held by
`tests/test_m2_step11_provider_evidence.py`.
