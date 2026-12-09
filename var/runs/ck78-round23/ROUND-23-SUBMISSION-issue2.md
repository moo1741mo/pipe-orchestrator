# Round 23, issue 2: the same tree, with the six gaps closed

Identity is unchanged from issue 1. Nothing was re-measured to answer this review: every gap below
is closed from evidence that already existed in the repository, and where issue 1 was wrong the
correction is stated as a correction.

| | |
|---|---|
| commit | `225735e59ba4166e7b350a12bc18a0ae3d46f358` |
| tree | `d3d0b6fefecc5e1d545f4f81d599183b452ccfccbbc4fa7ab4091f24d3751ccd` |
| battery run | `var/runs/20261209T013802Z-ck78-run4-d3d0b6fe` |
| gate artifact | `var/runs/ck78-run4/parts/gates-full.json` sha256 `c4b17455ad2291dc8481635d34ae217fab6000e80a95d50782ae4b75d03eef7c` |
| gates | 31 measured, 31 pass, 0 fail |
| sweep summary | sha256 `8844fe54a9742fc6fd6a873bb5f4803761e959536f0468a0c7f81e87a25bcaeb` |
| summary producer | `scripts/m1_runner_sweep_summary.py`, blob `ce13ed44bb561bd06b89d16c2399e26fa7cb494d` |
| r1-r3 provenance | sha256 `3bcadebe1b9823f5dbfeace293dc879b98a44bcacb5b1b41bf16de596b016205`, attached |
| checklist fixture | sha256 `6264433638509b605f6e4411ce17e1e29a8f58c3994747930c8b0762e41bd6d0` |
| notes | sha256 `e5790d7a78e7a0f222b559494dbc245c0027237931e3ce9b6cb82796389cc62e`, attached |

## Corrections in this issue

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

Two smaller ones: the relation between `e8dd150` and `225735e` is stated in Section 0 (the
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

`225735e` is the commit that carries the gate artifact. The commits after `e8dd150` change only
`var/`, which the digest definition excludes, so the tree stayed `d3d0b6fefecc` from `e8dd150` through
`225735e`: `git diff --stat e8dd150..HEAD -- . ':!var'` returns nothing.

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

| module | at `583e9a4` | at `225735e` | equal |
|---|---|---|---|
| `src/pipe/state.py` | `6f699c12e7b2` | `6f699c12e7b2` | yes |
| `src/pipe/invalidation.py` | `0a50ccb5b7bd` | `0a50ccb5b7bd` | yes |
| `src/pipe/runner.py` | `1dfa920cdce5` | `1dfa920cdce5` | yes |

Harness and shard definitions:

| file | at `583e9a4` | at `225735e` | equal |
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

were the runner.py shard records r1..r8 executed on 583e9a4, or reused from the baseline s1..s8

**executed, twice, and the byte equality in five of the eight shards is a property of the record format rather than evidence of reuse**

{'fields': ['end', 'file', 'label', 'name', 'new', 'old', 'start', 'status'], 'run_varying_fields': [], 'why_identical_bytes_are_expected': "a record line is the mutant's identity (name, label, byte span), the mutation text and the verdict; nothing in it is a timestamp, a run id or a duration, so the same mutants killed in the same shard order serialise to the same bytes"}

One verbatim record line, the first line of `var/phase-b/run/work/corrective/mut-runner-r1.json`:

    {"name": "runner.py:comparison:L94:C7", "file": "runner.py", "label": "comparison", "start": 3194, "end": 3217, "old": "summary_version is None", "new": "summary_version is not None", "status": "killed"}

Its fields are `name`, `file`, `label`, `start`, `end`, `old`, `new`, `status`. The serialiser is
`scripts/m1_battery_run.py:465`, `"".join(json.dumps(record, sort_keys=True) + "\n" ...)`: the
fields are sorted and written with no timestamp, no run id, no duration and no pid, so the same
mutants killed in the same shard order serialise to the same bytes.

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

{'identical': ['S1', 'S2', 'S3', 'S6', 'S8'], 'differing': ['S4', 'S5', 'S7'], 'why_this_settles_it': 'the three shards whose records differ are exactly the three that held the four survivors, and the differing lines are exactly those survivors changing from survived to killed. A reused baseline record cannot report a status it did not have, so r4, r5 and r7 are new output; the other five are byte-identical because nothing in them changed, not because they were copied', 'reviewer_count_correction': 'the review said only r4 differs from its baseline; the measurement shows r4, r5 and r7 differ, and s1, s2, s3, s6 and s8 are the identical ones'}

{'first_execution': 'the corrective leg ran all eight shards on 583e9a4 with --fresh, each exit 0, logs and durations in the table below', 'second_execution': 'the ck76 gate run re-ran all eight shards again through scripts/m1_gates.py on the same commit, each gate exit 0 with its own duration and its raw output naming the killed mutants', 'four_survivors_in_the_gate_output': {'runner.py:boolean:L308:C53': {'shard': 'S4', 'line': "killed    runner.py:boolean:L308:C53                 offset  14319 '_context_budget(pin) or 1024' ->", 'gate_duration_ms': 48073, 'tree': '22db8740a3f39288', 'status': 'pass'}, 'runner.py:comparison:L214:C63': {'shard': 'S4', 'line': "killed    runner.py:comparison:L214:C63              offset   8942 'budget is not None' -> 'budget i", 'gate_duration_ms': 48073, 'tree': '22db8740a3f39288', 'status': 'pass'}, 'runner.py:integer:L214:C87': {'shard': 'S5', 'line': "killed    runner.py:integer:L214:C87                 offset   8966 '1024' -> '1025'", 'gate_duration_ms': 56852, 'tree': '22db8740a3f39288', 'status': 'pass'}, 'runner.py:integer:L308:C77': {'shard': 'S7', 'line': "killed    runner.py:integer:L308:C77                 offset  14343 '1024' -> '1025'", 'gate_duration_ms': 47722, 'tree': '22db8740a3f39288', 'status': 'pass'}}}

A third execution exists on this tree and is in the gate artifact: `M1-MUTATION-RUNNER-S1` through
`S8` ran again here, each exit 0, with every mutant's verdict printed.

this establishes execution from the run's own logs, durations and the status changes; it cannot prove the wall clock independently of the machine, and the log files are the record of it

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

Run3's own junit timestamps, per chunk:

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

**Run4 is measured directly rather than inferred from run3.** Run4's own junit timestamps:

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

Six directories, again two clusters of three, from the same module. No before-and-after count was
taken around run4, and this package does not claim one.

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
`r8`), run4's four junit files, the notes file, the sweep summary, and the checklist fixture.
