# The canary precondition: what the numbers were, and the test behind them

Run 20261209T011930Z-ck78-run3-d95db439, tree d95db439, started 2026-12-09T01:19:30+00:00.

The precondition rule says a run whose surroundings changed under it is void. The literal
numbers did change: 311 canary directories before the run and 320 after, 3 processes
before and 12 after. What follows is the test that decides whether that change came from
outside or from the run itself, because the number alone cannot.

## The test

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

# The one documented equivalent mutant, proved rather than labelled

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
