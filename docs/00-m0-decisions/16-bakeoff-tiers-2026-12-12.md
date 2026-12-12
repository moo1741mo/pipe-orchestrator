# Bake-off tier floors, 12 December 2026

Decided by: ChatGPT, the project reviewer, under the owner delegation of 12 December 2026 (the owner's message is held with the main agent and is not reproduced here because this repository is public). Source: proposal. Review point: the first measured bake-off.

These are policy numbers, not measurements. They are set before the first table exists so that the table can label something, and they are reviewed once a real distribution exists: if every candidate lands above T1's floor, the floor is too loose and it is re-set. That review is part of the decision, not an afterthought.

## Two inputs, not one

A pass rate alone cannot award a tier. The 11 December definition was written in severity, and a rate averages a Blocker away: a model that passes 96 percent of tasks and produces a Blocker in the contract or schema task is not T1, and a table that called it T1 would be the defect the bake-off exists to prevent.

So the label is the highest tier whose floor the rate clears, then capped by severity:

- any Blocker in the run caps the label at T3;
- any task that needed a repair round caps it at T2;
- a Blocker that appears in both of two consecutive runs on the contract or schema task set makes the model unusable for any stage, whatever its rate.

## Floors

- T1: pass rate at least 0.95 on the contract and schema task set, no Blocker, no task needing a repair round, and the same result on two consecutive runs.
- T2: pass rate at least 0.85 over the full golden task set, no Blocker, at most one task needing a repair round.
- T3: pass rate at least 0.60, and no Blocker repeating across both runs.
- Below 0.60: no tier. The model is recorded as measured and unusable, not pinned for a stage, and not left unmeasured.

A rate is compared as it stands and never rounded up: 0.949 clears nothing above T2.

## Sample size

A pass rate over fewer than 20 scored tasks is recorded as provisional and cannot earn T1, because at 19 tasks one failure is 5.3 percent and the floor sits inside the noise. If the golden set holds fewer than 20 tasks in the T1 set, T1 is unreachable by construction and the floor has to be expressed as a count instead, as a change to this record rather than a quiet exception in code. I do not know the golden set's size today; that is the one thing in this decision that a measurement can invalidate outright.

## Where it is recorded

fixtures/bakeoff_thresholds.json carries the floors in descending order with the tier name, recorded_on 2026-12-12, and record_path this file. bakeoff.load_thresholds already refuses a file with no floors, no record, or a record not in the tree, and that refusal stays as it is.

The severity inputs come from the same run's gate results, not from a second scoring pass: blockers and repair rounds per model are read from the gate_result rows that run produced. So bakeoff.label takes them: label(pass_rate, thresholds, blockers, repair_rounds), and the table prints all three beside the label, so a reader can see why a cap applied rather than taking the letter on trust.
