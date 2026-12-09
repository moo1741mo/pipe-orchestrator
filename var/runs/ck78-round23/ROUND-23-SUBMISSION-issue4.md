# Round 23, issue 4: the same tree, with the last six corrections

The measurement is unchanged and this is the last pass. Issue 4 fixes six things in issue 3, none of
which touches a number: two canary sentences that the attached timestamps contradict, the third
identity row, the citation of the run's own start commit, the run3 junits that the retraction rests
on, and the `grep` claim that was asserted rather than shown. Nothing was re-measured; where an
earlier issue was wrong it says so.

| | |
|---|---|
| commit the gates ran on | `9d3d733caa775b77150633ab05310122c604ef3d`, the artifact's own `source_commit` |
| commit the battery run started from | `26a11b42be163fd110bd1fe97be9562cda4df156`, from its own `run.json` |
| commit that carries this document | `PENDING_COMMIT`; the hash in this cell was inserted by the `var/`-only commit after it |
| tree, identical at every commit named here | `d3d0b6fefecc5e1d545f4f81d599183b452ccfccbbc4fa7ab4091f24d3751ccd` |
| battery run | `var/runs/20261209T013802Z-ck78-run4-d3d0b6fe` |
| gate artifact | `var/runs/ck78-run4/parts/gates-full.json` sha256 `c4b17455ad2291dc8481635d34ae217fab6000e80a95d50782ae4b75d03eef7c` |
| gates | 31 measured, 31 pass, 0 fail |
| sweep summary | sha256 `8844fe54a9742fc6fd6a873bb5f4803761e959536f0468a0c7f81e87a25bcaeb` |
| summary producer | `scripts/m1_runner_sweep_summary.py`, blob `ce13ed44bb561bd06b89d16c2399e26fa7cb494d` |
| r1-r3 provenance | sha256 `3bcadebe1b9823f5dbfeace293dc879b98a44bcacb5b1b41bf16de596b016205`, attached |
| checklist fixture | sha256 `6264433638509b605f6e4411ce17e1e29a8f58c3994747930c8b0762e41bd6d0` |
| notes | sha256 `e5790d7a78e7a0f222b559494dbc245c0027237931e3ce9b6cb82796389cc62e`, attached |

## What this issue fixes

1. **Two canary sentences.** Section 4 had run4's first cluster in `junit-a`'s window when the
   attached junits put it in `junit-c`'s, and put run4's second cluster in a coverage phase the gate
   artifact contradicts. Both are corrected, and the second now carries the same honest statement
   as run3's later clusters.
2. **The identity row** now names a commit rather than a role.
3. **The run's own start commit** is quoted with its surrounding fields and the file is attached.
4. **Run3's four junits** are attached, so the retraction can be checked rather than taken.
5. **The `grep`** claim is shown with both counts and the four extra lines.
0. **The commit identity.** Issue 2's identity block named `225735e` while the artifact names
   `9d3d733`. Both are on the same tree and the commits between them change only `var/`, but a
   reader opening the artifact beside the identity block found two commits and nothing explaining
   them. The identity block above now names each commit by the role it plays, and Section 0
   explains the two test executions.
2. **The record-schema sentence.** Issue 2 said nothing in a record line is a timestamp, a run id or
   a duration. That is false as written: the equivalent-mutant line carries `duration_ms` and
   `reason`. Section 2 states the exact position.
3. **The corrective logs** are attached, as asked.
4. **Derivation before the run** now rests on the run's own record of the commit it started from,
   not on two timestamps in the same second.
5. **The `grep` in Section 5** now says why two files are excluded.
6. **Run4's second canary cluster** now carries the same caveat as run3's, and the run4 junit table
   is labelled as the pre-gate run.

## Corrections in issue 2 to issue 1

1. **M1-09 provenance.** Issue 1 let the line read as one run's numbers. It is not, and the true
   statement is stronger than the line's wording. Section 0 now carries the provenance per module,
   the blobs of all three modules at the earlier measured commit and at this one, and the harness
   blobs, including the one harness file that did change.
2. **The provenance artifact.** Issue 1 said it was reproduced in the package and only paraphrased
   it. `var/runs/ck76/r1-r3-provenance.json` is attached with its hash, so the hash recomputes.
3. **Freshness for the identical shards.** Closed in Section 2 with a verbatim record line, the
   serialiser that writes it, both sides' record hashes, and a third execution on this tree.
4. **The canary observation is run3's, not run4's.** Issue 1 presented it under run4's identity and
   that was wrong. Section 4 states the retraction, tabulates run3's four junit timestamps against
   the nine directory names, and gives run4's own six directories inside run4's span.
5. **Derivation before run.** Closed with the checklist fixture hash at the commit that precedes the
   battery run, equal to the hash the gate reads, and the two timestamps.
6. **The `change_log` reader claim.** Issue 1's third fact said a search found no other reader. That
   was false; the command and its full output are in Section 5 and the fact is restated correctly.

Two smaller ones: the relation between `e8dd150` and `9d3d733` is stated in Section 0 (the
commits after it touch only `var/`, and `git diff --stat e8dd150..HEAD -- . ':!var'` is (empty)),
and the producer row now names the producer script and its blob instead of the placeholder wording
issue 1 carried.

## Section 0: the order the M1-09 clause was arrived at, and what each number is measured on

The clause was derived from the sweep summary under the blob binding, and then confirmed by a
same-tree battery run at the resulting commit. The derivation's own evidence: the M1-09 text is
byte-identical at commit `128facd`, committed `2026-12-09 02:21:31 +02:00`, and in the fixture the
gate reads now, whose hash `6264433638509b60` is the hash recorded at commit
`26a11b4`, committed `2026-12-09 03:38:02 +02:00`, the commit that precedes the battery run. The
battery run's own `started_at` is `2026-12-09T01:38:02+00:00`.
The writer's post-run execution produced that same file byte for byte, immediately before the
pointer commit `9d3d733` at `03:50:44 +02:00`, so this is one run and not a merge of two.

`9d3d733` is the commit the gates ran on, and it is the artifact's own `source_commit`. The commits after `e8dd150` change only
`var/`, which the digest definition excludes, so the tree stayed `d3d0b6fefecc` from `e8dd150` through
`9d3d733` and on to the commit that carries this document: `git diff --stat e8dd150..HEAD -- . ':!var'` returns nothing.

**What each module's number is measured on.** The line reads "state.py 39 of 39 mutants killed,
invalidation.py 8 of 8, from the battery run's per-mutant records; runner.py 60 of 61 mutants killed
in 8 shards, matched on runner.py's own blob (1dfa920cdce5), 1 documented equivalent, 0 survivors".
The qualifier applies to runner.py only. Precisely:

- **state.py and invalidation.py** are this run's own records on this tree, from
  `var/runs/20261209T013802Z-ck78-run4-d3d0b6fe/mutation-state.py-shard-*` and `mutation-invalidation.py-shard-*`.
- **runner.py** is measured on this tree twice over: the gate invocation ran all eight
  `M1-MUTATION-RUNNER-S1..S8` shards on this tree, all exit 0, with the per-mutant verdicts in the
  gate artifact (including `equivalent runner.py:constant:L347:C99` in S4); and the same figures are
  independently bound by the sweep summary to records measured on tree `22db8740` at `583e9a4`
  under `blob_equal` `True`.

Blobs of the three modules at the earlier measured commit and at this one:

| module | at `583e9a4` | at `9d3d733` | equal |
|---|---|---|---|
| `src/pipe/state.py` | `6f699c12e7b2` | `6f699c12e7b2` | yes |
| `src/pipe/invalidation.py` | `0a50ccb5b7bd` | `0a50ccb5b7bd` | yes |
| `src/pipe/runner.py` | `1dfa920cdce5` | `1dfa920cdce5` | yes |

Harness and shard definitions:

| file | at `583e9a4` | at `9d3d733` | equal |
|---|---|---|---|
| `scripts/m1_gates.py` | `000250b706c5` | `000250b706c5` | yes |
| `scripts/m1_checklist_evidence.py` | `299badc18125` | `299badc18125` | yes |
| `scripts/m1_battery_run.py` | `11fbab3e804b` | `0ece11a8adfb` | NO |
| `scripts/m1_runner_sweep_summary.py` | (absent at that commit) | `ce13ed44bb56` | n/a, the file did not exist then |

`scripts/m1_battery_run.py` is the harness file that changed between the two trees, in this
run's own commits (the chunked suite, the environment passed only when asked, the shard records
persisting and resuming, and the three lint fixes). That is why the runner sweep is not rested on
harness equality: it is rested on the fresh same-tree measurement above, with the blob binding as a
second, independent check. `scripts/m1_runner_sweep_summary.py` is the producer of the summary,
not the harness that produced the records, and it did not exist at `583e9a4`; the summary it wrote
names its own blob and the tree it was written on. The shard assignment is recorded per shard in
each shard's own `shard.json`, which names the mutants that shard holds.

**Two test executions, one tree, and which is which.** The four junit files in the run directory are
stamped `01:38:03` to `01:40:09` UTC: that is the chunked battery run, started from `26a11b4`, and it
is the run whose records the checklist writer consumed. The gate phase then ran the suite again as
`M1-TESTS`, in a single invocation, `712 passed in 147.86s`, writing
`var/runs/ck78-run4/work/tests.xml`, at commit `9d3d733`. The gates started at `01:50:46` UTC and
finished at `02:12:45`. So run4 contains a test phase that ends ten minutes before the gate phase
begins, at a different commit, on the same tree: the commits between the two change only `var/`,
which the digest definition excludes, and the artifact records `tree_changed_during_run` false.

**Derivation before the run, from the run's own record.** `var/runs/20261209T013802Z-ck78-run4-d3d0b6fe/run.json`,
attached, records the commit the battery run started from among its own fields:

    "commit": "26a11b42be163fd110bd1fe97be9562cda4df156",
    "commit_kind": "git",
    "tree_sha256": "d3d0b6fefecc5e1d545f4f81d599183b452ccfccbbc4fa7ab4091f24d3751ccd",
    "started_at": "2026-12-09T01:38:02+00:00",
    "finished_at": "2026-12-09T01:50:01+00:00",
    "working_tree_clean": true,

The checklist fixture at that commit hashes to
`6264433638509b605f6e4411ce17e1e29a8f58c3994747930c8b0762e41bd6d0`, which is the hash of the file the
checklist gate reads now. The same M1-09 text is already present at `128facd`, committed
`2026-12-09 02:21:31 +02:00`, an hour and a quarter before the run. The derivation therefore predates
the run by the run's own record rather than by two timestamps in the same second.

## Section 1: the shard count in the review, corrected

This is a correction to one number in the review, not a disagreement with it. The review said the
baseline and corrective runner records are byte-identical except r4. The records themselves say
three shards differ: r4, r5 and r7. The conclusion the review drew from the comparison does not
depend on the count, and the larger number is the stronger case, because a reused record cannot
report a status it did not have.

The table below is computed now, from the files, with sha256 over the whole record file.

| shard | baseline s (sha256) | corrective r (sha256) | identical |
|---|---|---|---|
| 1 | `760b6d4052532cf6` | `760b6d4052532cf6` | yes |
| 2 | `58afacb5e8dfc337` | `58afacb5e8dfc337` | yes |
| 3 | `713e7d7cc5824237` | `713e7d7cc5824237` | yes |
| 4 | `a8130fb9fe1af46c` | `1bcced09a1f1bea5` | no |
| 5 | `3a1ec942c50d7ff9` | `dcfe209f966101a4` | no |
| 6 | `ad66e377842ff01f` | `ad66e377842ff01f` | yes |
| 7 | `6c63169c79660147` | `69d9f3bd61ee73fa` | no |
| 8 | `8b5c604d75ce78e5` | `8b5c604d75ce78e5` | yes |

Identical: r1, r2, r3, r6, r8.
Differing: r4, r5, r7.

## Section 2: r1-r3 provenance, with the artifact attached

The artifact's own question: were the runner.py shard records r1..r8 executed on 583e9a4, or reused from the baseline s1..s8? Its answer: **executed, twice, and the byte equality in five of the eight shards is a property of the record format rather than evidence of reuse**

The record format, from the artifact: the fields are `end`, `file`, `label`, `name`, `new`, `old`,
`start`, `status`, and the set of fields that vary between runs is empty **for executed lines**.

Issue 2 overstated this and the correction is here. One line in S4, and the same line in R4, is not
an executed line: the equivalent mutant is written without execution, carries `duration_ms` 0, a
`reason`, and no `end` offset. Verbatim from `mut-runner-r4.json`:

    {"name": "runner.py:constant:L347:C99", "status": "equivalent", "reason": "the entry is inserted into a jsonb column, which normalises key order, so sort_keys=True and sort_keys=False store the same value", "duration_ms": 0, "label": "constant", "file": "runner.py", "start": 16675, "old": "True", "new": "False"}

No executed line carries a field that varies between runs: those carry `name`, `file`, `label`,
`start`, `end`, `old`, `new` and `status`, and nothing else. The equivalent line is byte-identical in
both files, so the conclusion below is untouched.

One verbatim record line, the first line of `var/phase-b/run/work/corrective/mut-runner-r1.json`:

    {"name": "runner.py:comparison:L94:C7", "file": "runner.py", "label": "comparison", "start": 3194, "end": 3217, "old": "summary_version is None", "new": "summary_version is not None", "status": "killed"}

Its fields are `name`, `file`, `label`, `start`, `end`, `old`, `new`, `status`. The serialiser is
`scripts/m1_battery_run.py:465`, `"".join(json.dumps(record, sort_keys=True) + "\n" ...)`: fields are
sorted, and an executed line carries no timestamp, run id, duration or pid, so the same mutants
killed in the same shard order serialise to the same bytes.

Both sides, per shard, from the attached artifact:

| shard | baseline record and sha256 | corrective record and sha256 | identical |
|---|---|---|---|
| S1 | `var/phase-b/run/work/mutations-runner-s1.jsonl` `760b6d4052532cf6` | `var/phase-b/run/work/corrective/mut-runner-r1.json` `760b6d4052532cf6` | True |
| S2 | `var/phase-b/run/work/mutations-runner-s2.jsonl` `58afacb5e8dfc337` | `var/phase-b/run/work/corrective/mut-runner-r2.json` `58afacb5e8dfc337` | True |
| S3 | `var/phase-b/run/work/mutations-runner-s3.jsonl` `713e7d7cc5824237` | `var/phase-b/run/work/corrective/mut-runner-r3.json` `713e7d7cc5824237` | True |
| S4 | `var/phase-b/run/work/mutations-runner-s4.jsonl` `a8130fb9fe1af46c` | `var/phase-b/run/work/corrective/mut-runner-r4.json` `1bcced09a1f1bea5` | False |
| S5 | `var/phase-b/run/work/mutations-runner-s5.jsonl` `3a1ec942c50d7ff9` | `var/phase-b/run/work/corrective/mut-runner-r5.json` `dcfe209f966101a4` | False |
| S6 | `var/phase-b/run/work/mutations-runner-s6.jsonl` `ad66e377842ff01f` | `var/phase-b/run/work/corrective/mut-runner-r6.json` `ad66e377842ff01f` | True |
| S7 | `var/phase-b/run/work/mutations-runner-s7.jsonl` `6c63169c79660147` | `var/phase-b/run/work/corrective/mut-runner-r7.json` `69d9f3bd61ee73fa` | False |
| S8 | `var/phase-b/run/work/mutations-runner-s8.jsonl` `8b5c604d75ce78e5` | `var/phase-b/run/work/corrective/mut-runner-r8.json` `8b5c604d75ce78e5` | True |

What the comparison shows: identical records in S1, S2, S3, S6, S8; differing in S4, S5, S7. The three shards whose records differ are exactly the three that held the four survivors, and the differing lines are exactly those survivors changing from survived to killed. A reused baseline record cannot report a status it did not have, so r4, r5 and r7 are new output; the other five are byte-identical because nothing in them changed, not because they were copied. On the count, the review said only r4 differs from its baseline; the measurement shows r4, r5 and r7 differ, and s1, s2, s3, s6 and s8 are the identical ones.

Two executions are recorded: the corrective leg ran all eight shards on 583e9a4 with --fresh, each exit 0, with its logs and durations recorded in the artifact; the ck76 gate run re-ran all eight shards again through scripts/m1_gates.py on the same commit, each gate exit 0 with its own duration and its raw output naming the killed mutants. The four survivors appear in that second execution's own output, per shard:

| mutant | shard | gate duration | line from the gate output |
|---|---|---|---|
| `runner.py:boolean:L308:C53` | S4 | 48073 ms | `killed    runner.py:boolean:L308:C53                 offset  14319 '_context_budget(pin) or 1024' ->` |
| `runner.py:comparison:L214:C63` | S4 | 48073 ms | `killed    runner.py:comparison:L214:C63              offset   8942 'budget is not None' -> 'budget i` |
| `runner.py:integer:L214:C87` | S5 | 56852 ms | `killed    runner.py:integer:L214:C87                 offset   8966 '1024' -> '1025'` |
| `runner.py:integer:L308:C77` | S7 | 47722 ms | `killed    runner.py:integer:L308:C77                 offset  14343 '1024' -> '1025'` |

A third execution exists on this tree and is in the gate artifact: `M1-MUTATION-RUNNER-S1` through
`S8` ran again here, each exit 0, with every mutant's verdict printed.

This establishes execution from the run's own logs, durations and the status changes; it cannot prove the wall clock independently of the machine, and the log files are the record of it.

## Section 3: the gate set on this tree

One invocation, no `--only`, so every gate saw the same workdir and `M1-CLAIMS` had this tree's own
test run to read. Tree stable across the invocation.

| gate | status | exit | duration | tool |
|---|---|---|---|---|
| `M1-INVENTORY` | pass | 0 | 0.1s | python 3.10.12 |
| `M1-TESTS` | pass | 0 | 148.3s | pytest 9.2.0 |
| `M1-TYPECHECK` | pass | 0 | 0.1s | mypy 2.4.1 (compiled: yes) |
| `M1-LINT` | pass | 0 | 0.0s | ruff 0.17.6 |
| `M1-COVERAGE` | pass | 0 | 169.2s | pytest 9.2.0 |
| `M1-COVERAGE-STATE` | pass | 0 | 0.0s | python 3.10.12 |
| `M1-COVERAGE-INVALIDATION` | pass | 0 | 0.0s | python 3.10.12 |
| `M1-MUTATION-STATE` | pass | 0 | 174.4s | python 3.10.12 |
| `M1-MUTATION-INVALIDATION` | pass | 0 | 78.9s | python 3.10.12 |
| `M1-MUTATION-RUNNER-S1` | pass | 0 | 88.6s | python 3.10.12 |
| `M1-MUTATION-RUNNER-S2` | pass | 0 | 93.6s | python 3.10.12 |
| `M1-MUTATION-RUNNER-S3` | pass | 0 | 73.0s | python 3.10.12 |
| `M1-MUTATION-RUNNER-S4` | pass | 0 | 85.0s | python 3.10.12 |
| `M1-MUTATION-RUNNER-S5` | pass | 0 | 85.2s | python 3.10.12 |
| `M1-MUTATION-RUNNER-S6` | pass | 0 | 64.5s | python 3.10.12 |
| `M1-MUTATION-RUNNER-S7` | pass | 0 | 77.7s | python 3.10.12 |
| `M1-MUTATION-RUNNER-S8` | pass | 0 | 73.9s | python 3.10.12 |
| `M1-MUTATION-INVENTORY` | pass | 0 | 41.5s | python 3.10.12 |
| `M1-MUTATION-SELFTEST` | pass | 0 | 45.4s | python 3.10.12 |
| `M1-THRESHOLDS` | pass | 0 | 0.6s | pytest 9.2.0 |
| `M1-INVARIANTS` | pass | 0 | 3.7s | pytest 9.2.0 |
| `M1-MIGRATIONS` | pass | 0 | 0.3s | python 3.10.12 |
| `M1-SCHEMA-EQUALITY` | pass | 0 | 0.3s | python 3.10.12 |
| `M1-PROTECTED-PATHS` | pass | 0 | 2.0s | pytest 9.2.0 |
| `M1-BUNDLE-GOLDEN` | pass | 0 | 2.7s | pytest 9.2.0 |
| `M1-RESUME` | pass | 0 | 4.6s | pytest 9.2.0 |
| `M1-CLAIMS` | pass | 0 | 0.7s | python 3.10.12 |
| `M1-CHECKLIST` | pass | 0 | 0.2s | python 3.10.12 |
| `M1-GATE-SET` | pass | 0 | 0.1s | python 3.10.12 |
| `M1-SELFBUNDLE` | pass | 0 | 3.4s | pytest 9.2.0 |
| `M1-ROUNDS` | pass | 0 | 2.4s | pytest 9.2.0 |

`M1-CLAIMS` ends with: `PASS: every cited verification id exists in this tree and passed in this
run`, with each cited id listed as passed. An earlier attempt that invoked the gates in two halves
reported `M1-CLAIMS` as failing because no test run existed in its workdir; that was an artefact of
the split invocation, and this single invocation is the proof rather than the explanation.

## Section 4: the canary precondition, corrected to the run it belongs to

**The retraction first.** Issue 1 presented the canary delta under run4's identity and said every
directory fell inside that run's span. That is wrong. The observation belongs to run3, and the clock
says so: the nine directories run from `01:21:24` to `01:25:01` UTC and run4 did not start until
`01:38:02` UTC. Issue 1 is corrected here rather than quietly reworded.

The numbers were measured around run3: `var/runs/PRECONDITION-ck78-run3.json`, written at
`2026-12-09T01:19:30+00:00` for tree `d95db439bbf3`, records `311` canary directories and
three running processes; after run3 the counts were 320 and twelve.

Run3's own junit timestamps, per chunk (its four junit files are attached with this package):

| chunk | junit timestamp |
|---|---|
| junit-a | 2026-12-09T03:19:31.288690+02:00 |
| junit-b | 2026-12-09T03:19:53.858869+02:00 |
| junit-c | 2026-12-09T03:21:13.083382+02:00 |
| junit-d | 2026-12-09T03:21:45.800549+02:00 |

The nine directories created during run3, by the timestamp in their own names:

| directory |
|---|
| `20261209T012124Z-canary-scenario1-aff82428` |
| `20261209T012125Z-canary-scenario2a-31510ded` |
| `20261209T012125Z-canary-scenario2b-6715bae9` |
| `20261209T012434Z-canary-scenario1-b33bf885` |
| `20261209T012434Z-canary-scenario2a-a8acb40b` |
| `20261209T012435Z-canary-scenario2b-3c99509b` |
| `20261209T012459Z-canary-scenario1-080649f7` |
| `20261209T012500Z-canary-scenario2a-5cbd1592` |
| `20261209T012500Z-canary-scenario2b-b8da6d75` |

They fall in three clusters, which are the three canary scenarios the suite runs. The first cluster,
`01:21:24` to `01:21:26`, falls inside `junit-c`'s window, which began at `01:21:13`. The second and
third, `01:24:34` to `01:24:35` and `01:24:59` to `01:25:01`, fall after the four chunk junits, in the
part of run3 that runs the suite again for coverage and for the mutation shards. `run.json` does not
timestamp those later phases, so for those two clusters the attribution rests on the producing
testcases rather than on a window, and this package says so instead of claiming a chunk for them.

The producing testcases are `tests/test_m2_step7_canary.py`, present and passing in run3's `junit-c.xml`
(`test_scenario1_confidential_project_parks_with_no_outbound_attempt`,
`test_scenario2_an_external_attempt_is_recorded_and_fails_the_canary`,
`test_scenario2_the_permitted_loopback_call_succeeds_and_registers`,
`test_the_canary_fixture_never_reaches_the_production_registry`,
`test_the_canary_refuses_a_database_it_cannot_identify_as_a_test_database`).

**Run4 is measured directly rather than inferred from run3.** The timestamps below are run4's
pre-gate chunked run, the four junit files in the run directory, not the gate phase's `M1-TESTS`
output, which is one invocation writing `work/tests.xml`.

| chunk | junit timestamp |
|---|---|
| junit-a | 2026-12-09T03:38:03.261024+02:00 |
| junit-b | 2026-12-09T03:38:26.756941+02:00 |
| junit-c | 2026-12-09T03:39:37.242737+02:00 |
| junit-d | 2026-12-09T03:40:09.511881+02:00 |

and the directories created inside run4's span, by name:

| directory |
|---|
| `20261209T013949Z-canary-scenario1-bd023086` |
| `20261209T013949Z-canary-scenario2a-7ff59886` |
| `20261209T013949Z-canary-scenario2b-1ac048ae` |
| `20261209T014234Z-canary-scenario1-090058e4` |
| `20261209T014235Z-canary-scenario2a-b3ba40b4` |
| `20261209T014235Z-canary-scenario2b-c28ac5e8` |

Six directories, again two clusters of three, from the same module. The first cluster, `01:39:49`,
falls inside `junit-c`'s window, which opened at `01:39:37` and ran until `junit-d` at `01:40:09`.
Issue 3 said `junit-a`, which the attached junits contradict: `junit-a` is stamped `01:38:03` and
`junit-b` `01:38:26`, so its window closes before the cluster opens.

The second cluster, `01:42:34` to `01:42:35`, falls after the four chunk junits and before the gate
phase. Its phase is **not identified**: `run.json` records no phase timestamps, and the gate
artifact puts `M1-COVERAGE` at `01:53:15Z`, eleven minutes later, so the coverage phase is ruled out
rather than assumed. This is the same honest position as run3's later clusters. No before-and-after
count was taken around run4, and this package does not claim one.

## The limits of this test

`run.json` records each chunk's duration but not its start time, so a directory is placed inside a
run and attributed to the test module that creates it by the timestamps in the junit and in the
directory names, not by one chunk window's clock arithmetic. Directory mtimes are not used: they
move when a directory is touched later, so the names and the junit are the evidence.

The test rules out a foreign process only if that process would have to leave a canary directory or
a matching process. A quiet reader that touched nothing would not be caught, and this package does
not claim otherwise.

## Section 5: the one equivalent mutant, proved

`runner.py:constant:L347:C99`: `sort_keys=True` becomes `sort_keys=False` in the `json.dumps` call
that builds a defect's change-log entry.

The claim is that the two are indistinguishable. Three facts make it so, each checkable in the tree:

1. **Where the value goes.** `migrations/0001_init.up.sql:242` declares the column
   `change_log jsonb`. The dumped text is never stored as text.
2. **What jsonb does with key order.** A `jsonb` value is a normalised parse: the type reorders keys
   itself and the stored value carries no trace of input order, so two objects with the same pairs
   are the same `jsonb` value and print identically.
3. **What reads it.** Issue 1 said a search of `src/` and `tests/` found no other reader. That was
   wrong: there are several readers. Every one of them reaches the value by key, none compares the
   column's text and none iterates the raw JSON in insertion order. The command and its full output:

The two excluded files, `prompt.py` and `repair.py`, hold the JSON-schema text that describes the
field to the model, not reads of the column. Shown rather than asserted: with the exclusion the
command prints 27 lines, without it 31, and the four extra lines are these, all schema description:

```
$ grep -rn "change_log" src/ tests/ --include=*.py | grep "prompt.py\|repair.py"
src/pipe/repair.py:131:    lines.append("  change_log: [{id, status: fixed|cannot_fix|disagree, change, verification, reason}] }")
src/pipe/prompt.py:94:  change_log: [{{id, status: fixed|cannot_fix|disagree, change, verification, reason}}] }}
src/pipe/prompt.py:131:        "change_log": {"type": "array", "items": {
src/pipe/prompt.py:141:    "required": ["files", "change_log"],
```

With them included the reader list is unchanged. The command is exhaustive over the rest of `src/`
and `tests/`:

```
$ grep -rn "change_log" src/ tests/ --include=*.py | grep -v "prompt.py\|repair.py"
src/pipe/runner.py:90:        "change_log": output.get("change_log", {}),
src/pipe/runner.py:268:def _change_log_entries(change_log: Any) -> list[dict[str, Any]]:
src/pipe/runner.py:275:    if not change_log:
src/pipe/runner.py:277:    if isinstance(change_log, dict):
src/pipe/runner.py:279:                for key, value in change_log.items()]
src/pipe/runner.py:280:    return [entry for entry in change_log if isinstance(entry, dict)]
src/pipe/runner.py:332:        for entry in _change_log_entries(output.get("change_log")):
src/pipe/runner.py:338:                    f"{stage['stage_key']}: a repair change_log entry has no id; REPAIR_ROLE "
src/pipe/runner.py:343:                UPDATE defect SET change_log = %s
src/pipe/stubs.py:48:        change_log = spec.get("repair_change_log")
src/pipe/stubs.py:49:        if not change_log:
src/pipe/stubs.py:50:            change_log = {
src/pipe/stubs.py:61:        entries = [{"id": defect_id, **entry} for defect_id, entry in change_log.items()]
src/pipe/stubs.py:68:            "change_log": entries,
src/pipe/bundles.py:629:        change_log = defect.get("change_log") or {}
src/pipe/bundles.py:633:            f"change: {change_log.get('status', 'not recorded')}: {change_log.get('change', '-')} | "
src/pipe/bundles.py:634:            f"verification: {change_log.get('verification', '-')}"
src/pipe/selfbundle.py:266:                                required_fix, state, change_log)
tests/test_d43.py:33:def test_a_repair_change_log_is_a_list_of_entries(conn, store, project, tmp_path):
tests/test_d43.py:43:    assert isinstance(summary["change_log"], list), summary["change_log"]
tests/test_d43.py:44:    assert all("id" in entry for entry in summary["change_log"]), summary["change_log"]
tests/test_bundles_and_review.py:106:def test_round_two_bundle_shows_prior_defects_and_the_change_log(conn, store, project, tmp_path):
tests/test_state_and_artifacts.py:413:def test_a_review_repair_writes_the_change_log_onto_each_defect(conn, store, project, tmp_path):
tests/test_state_and_artifacts.py:422:    row = db.q1(conn, "SELECT change_log FROM defect WHERE local_id = 'D1'")
tests/test_state_and_artifacts.py:423:    assert row["change_log"] is not None, "the repair recorded nothing on the defect it was asked to fix"
tests/test_state_and_artifacts.py:424:    assert row["change_log"]["status"] == "fixed", row["change_log"]
tests/test_state_and_artifacts.py:425:    assert row["change_log"]["verification"], row["change_log"]
```

The production reads are `src/pipe/runner.py:268` (`_change_log_entries`, which accepts a dict or a
list and iterates entries), `src/pipe/bundles.py:629-634` (`.get("status")`, `.get("change")`,
`.get("verification")`), and `src/pipe/stubs.py`, which builds the value rather than reading the
column. The tests read `row["change_log"]["status"]` and `row["change_log"]["verification"]`, also by
key.

**What a test would have to observe to kill it:** a read of `change_log::text` compared against a
literal, or an iteration over the raw JSON text in insertion order. Neither exists in this tree. If
one is ever added, this mutant stops being equivalent and the sweep will report it as a survivor,
which is the right way for this claim to expire.

## Section 6: what this package does not claim

M1 acceptance is not claimed and activation is not granted: a green gate set is a measurement, not an
acceptance. The PostgreSQL historical blob inspection remains open as a distribution-security item,
and while it is open no historical bundle is described as secret-free or cleared for distribution.
The baseline figures from earlier rounds are historical evidence for their own commits and are not
this commit's status.

## Attached

`gates-full.json`, `r1-r3-provenance.json`, the eight baseline runner records
(`mutations-runner-s1.jsonl` .. `s8`), the eight corrective runner records (`mut-runner-r1.json` ..
`r8`), the eight corrective logs (`mut-runner-r1.log` .. `r8`), run4's four junit files, run3's four
junit files, run4's `run.json`, the notes file, the sweep summary, and the checklist fixture.

The corrective logs carry per-mutant verdict lines and no timestamps of their own; they are attached
because their hashes are already stated in the provenance artifact, not because they date anything.
The freshness of the five identical shards rests on the differing statuses and on the third
execution in the gate artifact.
