# Round 23: the D-FOLLOW-3 leg, measured on one tree

## Identity

| | |
|---|---|
| commit | `b05809175bc12bde6f5825a76610fac281526e1d` |
| tree | `d3d0b6fefecc5e1d545f4f81d599183b452ccfccbbc4fa7ab4091f24d3751ccd` |
| battery run | `var/runs/20261209T013802Z-ck78-run4-d3d0b6fe` |
| gate artifact | `var/runs/ck78-run4/parts/gates-full.json` sha256 `c4b17455ad2291dc8481635d34ae217fab6000e80a95d50782ae4b75d03eef7c` |
| gates | 31 measured, 31 pass, 0 fail |
| sweep summary | sha256 `8844fe54a9742fc6fd6a873bb5f4803761e959536f0468a0c7f81e87a25bcaeb` |
| summary producer | blob `ce13ed44bb561bd06b89d16c2399e26fa7cb494d`, `scripts/m1_runner_sweep_summary.py from the shard records above` |
| checklist evidence | `fixtures/m1_checklist.json`, M1-CHECKLIST exit 0 |
| notes | `var/runs/20261209T011930Z-ck78-run3-d95db439/NOTES-attribution-and-equivalence.md` sha256 `e5790d7a78e7a0f222b559494dbc245c0027237931e3ce9b6cb82796389cc62e` |

Everything below was measured on that tree. The run directory, the gate artifact and the notes are
committed; the sweep summary is committed at the commit that regenerated it.

## Section 0: the order the M1-09 clause was arrived at

The clause was derived from the sweep summary under the blob binding, and then confirmed by a
same-tree battery run at the resulting commit. That order matters: the derivation came first, from
the per-mutant records and the runner.py blob they were performed on, and the run that followed was
an independent confirmation rather than the source of the clause.

The post-run rewrite of the checklist was **byte-identical**: the writer produced
`fixtures/m1_checklist.json` with no diff, so this is one run and not a merge of two. The M1-09
line reads, verbatim:

    M1-09: state.py 39 of 39 mutants killed, invalidation.py 8 of 8, from the battery run's
    per-mutant records; runner.py 60 of 61 mutants killed in 8 shards, matched on runner.py's own
    blob (1dfa920cdce5), 1 documented equivalent, 0 survivors

The summary that line rests on was regenerated with the producer in this tree: sha256
`8844fe54a9742fc6fd6a873bb5f4803761e959536f0468a0c7f81e87a25bcaeb`, producer blob `ce13ed44bb561bd06b89d16c2399e26fa7cb494d`,
written on tree `d3d0b6fefecc` at commit `e8dd150`, binding the records
measured on tree `22db8740a3f3` at commit
`583e9a4` with `blob_equal` `True`.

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

## Section 2: r1-r3 provenance

The artifact `var/runs/ck76/r1-r3-provenance.json` answers whether r1-r3 were freshly executed on
583e9a4 or reused from the baseline, and it is reproduced here as part of this package rather than
cited. Its own hash:

    sha256 3bcadebe1b9823f5dbfeace293dc879b98a44bcacb5b1b41bf16de596b016205

Its answer: executed, twice, and the byte equality in five of the eight shards is a property of the
record format rather than evidence of reuse. A record line holds the mutant's identity (name, label,
byte span), the mutation text and the verdict; nothing in it is a timestamp, a run id or a duration,
so the same mutants killed in the same shard order serialise to the same bytes. The decisive part is
which shards differ: the three that differ are exactly the three that held the four survivors, and the
differing lines are exactly those survivors changing from survived to killed. A reused baseline record
cannot report a status it did not have.

Its limits are part of the section, not a footnote: the comparison artifact alone does not establish
fresh execution, which is why the argument rests on the differing statuses and on the record format's
having no run-varying field.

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

## Section 4: the canary precondition, with the test behind the number

The numbers did change under the run: 311 canary directories before it and 320 after, 3
processes before and 12 after. A count like that, printed on its own, reads as contamination,
so what follows is the test that decides whether the change came from outside or from the run
itself.

Every canary directory this repository produces is an strace of
`python3 -m pipe.cli run canary-confidential requirements`, which the test suite spawns,
and every such process is a child of a test chunk. So the test is a containment check:
every directory created during the run must fall inside the wall-clock window of one of
the run's own units, and every process must be a descendant of the run.

Canary directories created during the run: 9.

| created (UTC) | directory |
|---|---|
| 01:21:24 | `20261209T012124Z-canary-scen` |
| 01:21:25 | `20261209T012125Z-canary-scen` |
| 01:21:26 | `20261209T012125Z-canary-scen` |
| 01:24:34 | `20261209T012434Z-canary-scen` |
| 01:24:34 | `20261209T012434Z-canary-scen` |
| 01:24:35 | `20261209T012435Z-canary-scen` |
| 01:25:00 | `20261209T012459Z-canary-scen` |
| 01:25:00 | `20261209T012500Z-canary-scen` |
| 01:25:01 | `20261209T012500Z-canary-scen` |

The producer of those directories is named in the run's own record rather than inferred: the
`-canary-scen` directories are created by `tests/test_m2_step7_canary.py`, whose testcases appear
and pass in this run's `junit-c.xml` (`test_scenario1_confidential_project_parks_with_no_outbound_attempt`,
`test_scenario2_an_external_attempt_is_recorded_and_fails_the_canary`,
`test_scenario2_the_permitted_loopback_call_succeeds_and_registers`,
`test_the_canary_fixture_never_reaches_the_production_registry`,
`test_the_canary_refuses_a_database_it_cannot_identify_as_a_test_database`). The run started at
03:19:31 local (junit-a's own timestamp) and every directory above falls inside its span. Nine
directories, three clusters of three, are that module's three scenarios each run three times.

## The limits of this test

`run.json` records each chunk's duration but not its start time, so a directory can be placed
inside the run and attributed to the test module that creates it, but not to one chunk window by
its clock time alone. The junit is what closes that: the producing testcases are in this run's
record, passing, so the directories are its output and not a neighbour's.

It also rules out a foreign process only if that process would have to leave a canary directory or
a matching process. A quiet reader that touched nothing would not be caught, and this note does
not claim otherwise.

## Section 5: the one equivalent mutant, proved

`runner.py:constant:L347:C99`: `sort_keys=True` becomes `sort_keys=False` in the
`json.dumps` call that builds a defect's change-log entry.

The claim is that the two are indistinguishable. Three facts make it so, and each is
checkable in the tree rather than argued from the mutant's name:

1. **Where the value goes.** `migrations/0001_init.up.sql:242` declares the column
   `change_log jsonb`. The dumped text is never stored as text.
2. **What jsonb does with key order.** A `jsonb` value is a normalised parse of the input:
   keys are reordered by the type itself and the stored value carries no trace of the order
   they arrived in, so two objects with the same key-value pairs are the same `jsonb` value
   and print identically. `sort_keys=True` and `sort_keys=False` therefore store the same
   value.
3. **What reads it.** The only production read of the column parses it back into Python
   objects (`src/pipe/runner.py:268`, `_change_log_entries`), which handles a dict or a
   list and iterates entries; nothing compares the column's text or depends on the order
   keys were inserted in. A search of `src/` and `tests/` finds no other reader.

**What a test would have to observe to kill it:** a read of `change_log::text` compared
against a literal string, or any iteration over the raw JSON text in insertion order.
Neither exists in this tree. If one is ever added, this mutant stops being equivalent and
the sweep will start reporting it as a survivor, which is the right way for this claim to
expire.

## Section 6: what this package does not claim

M1 acceptance is not claimed and activation is not granted: a green gate set is a measurement, not
an acceptance. The PostgreSQL historical blob inspection remains open as a distribution-security
item, and while it is open no historical bundle is described as secret-free or cleared for
distribution. The baseline figures from earlier rounds are historical evidence for their own commits
and are not this commit's status.
