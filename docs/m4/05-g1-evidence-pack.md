# M4 G1 evidence pack

What this is: the reviewer-facing evidence for the G1 rows of M4-G1-RULES, one row per declared gate,
each pointing at the producer, the plant that proves it refuses, the control that proves it can pass,
the captured output, and the live test that ties them together through the dispatcher.

Branch `m4-plan`, tree `0383e88` as of this revision. That is not the tree this pack will be submitted on: it
is regenerated on the head of the single run it cites, and the run it cites is named in section 5. The only
claim here about `main` is the one recorded in `docs/m4/00-provenance.md`: `main` was fast-forwarded to
`6151122`, the evidence commit for the M3-certified source, on 2026-12-14, and carries nothing from M4.

## 1. The count, and where it comes from

Eleven gates are declared for the requirements stage and five for the design stage, printed from one
command rather than recalled:

```
PYTHONPATH=src python3 -c "from pipe import stage_gates
for stage in ('requirements','design'):
    ids=[g['id'] for g in stage_gates.declared_gates(stage)]
    print(stage, ids, len(ids))"
requirements ['G1-01', 'G1-02', 'G1-03', 'G1-04', 'G1-05', 'G1-06', 'G1-07', 'G1-08', 'G1-09', 'G1-10', 'G1-11'] 11
design ['G2-02', 'G2-03', 'G2-07', 'G2-08', 'G2-09'] 5
```

"Declared" means the catalogue entry carries a `command`. Every one of the ten is at version 2, and
each version's `version_reason` says what v1 was: the placeholder string `pipe-gate <id> --stage
requirements`, which no executable ever provided. So the ten are not ten additions to a working set;
they are the ten placeholders replaced by real producers, one row at a time.

G1-11 is the eleventh, and section 8 says what it took to make it a gate rather than a harness.

## 2. The rows, as built

Each row: the claim the definition makes, the producer that enforces it, the plant derived from the
control by one declared mutation, the control that must pass, and the live test that runs the pair
through `runner.run_stage` and asserts that the plant trips that gate and no other.

| Gate | Claim | Producer | Plant (derived) | Captures | Live test |
| --- | --- | --- | --- | --- | --- |
| G1-01 | the PRD conforms to the schema | `gates/g1_01_prd_schema.py` | `g1_01_missing_section` (removes `risks`) | clean, plant, malformed | `tests/test_m4_g1_01_live.py` |
| G1-02 | every story has a Given/When/Then criterion | `gates/g1_02_testable_criteria.py` | `g1_02_untestable_criterion` | clean, plant | `tests/test_m4_g1_02_live.py` |
| G1-03 | no unquantified vague term in a criterion | `gates/g1_03_vague_words.py` | `g1_03_vague_criterion` | clean, plant | `tests/test_m4_g1_03_live.py` |
| G1-04 | every named NFR carries a number or a standard | `gates/g1_04_numeric_nfrs.py` | `g1_04_vague_nfr` | clean, plant | `tests/test_m4_g1_04_live.py` |
| G1-05 | no open question; assumptions have owner and confirm-by | `gates/g1_05_open_questions.py` | `g1_05_unresolved_question` | clean, plant | `tests/test_m4_g1_05_live.py` |
| G1-06 | stories, roles and the permission matrix cover each other | `gates/g1_06_role_coverage.py` | `g1_06_unknown_role` | clean, plant | `tests/test_m4_g1_06_live.py` |
| G1-07 | every entity has a PII class and a retention rule | `gates/g1_07_data_inventory.py` | `g1_07_no_retention` | clean, plant | `tests/test_m4_g1_07_live.py` |
| G1-08 | the chosen pair is certified and both packs are available | `gates/g1_08_req_stack.py` | `g1_08_unavailable_stack` | clean, plant | `tests/test_m4_g1_08_live.py` |
| G1-09 | every feasibility flag is accepted, scoped out or rejected | `gates/g1_09_feasibility_decisions.py` | `g1_09_undecided_flag` | clean, plant | `tests/test_m4_g1_09_live.py` |
| G1-10 | the five standard requirements are named | `gates/g1_10_standard_requirements.py` | `g1_10_no_deletion` | clean, plant | `tests/test_m4_g1_10_live.py` |

Every plant is produced by `scripts/make_m4_plants.py` from the stage-1 control
`fixtures/m4/plants/clean/prd.json`, which is byte-identical to `fixtures/stubs/requirements/files/prd.json`.
So a green control is a statement about the artifact the pipeline produces, not about a fixture written
to be green.

Every capture in `docs/m4/evidence/` records the producer's own `argv`, its process exit code, its exact
stdout bytes and its stderr, taken through `pipe.gate_sandbox.run`. Two numbers therefore appear in the
evidence and they belong to different layers: the producer's exit code says whether the tool ran, and
the recorded `gate_result`'s status and `exit_code` say what the gate decided, per
`src/pipe/gate_execution.py:34-50` (findings with a clean process exit is `fail`, recorded code
`native or 1`; an undeclared exit is `error`; a clean exit with no findings is `pass`). The table
showing both numbers side by side is in `docs/m4/02-plan.md` under "Two exit numbers, and why they differ".

Each row's own evidence section, with the refusal shape, the locations and the limits of the check, is in
`docs/m4/02-plan.md` under "G1-0x evidence, as built".

## 3. The three framings the reviewer asked to see explicitly

**G1-01: the plant was superseded, and the history stays visible.** The first plant removed `roles`,
which proved G1-01 until G1-06 existed and then tripped two components: a PRD with no roles section has
no role coverage either, so the plant could no longer attribute its own failure. The plant moved to
`risks`, a section the schema requires (`schemas/prd.schema.json`, `required`) and no other declared gate
reads, so G1-01 is again the only component that can fire. The earlier roles-based plant is recorded in
the G1-01 evidence section with that reasoning rather than removed, because a record showing only the
current answer cannot be audited, and a reviewer who can see the plant that stopped working can tell a
gate that was fixed from a plant that was moved. The gate itself did not change.

**G1-07: the row named a field the artifact does not have.** The plan row said the plant would be "an
entity with `pii_class` absent". The artifact's entities carry `name`, `pii` and `retention`
(`schemas/prd.schema.json`), and there is no `pii_class` field anywhere in the PRD. So the row's wording
against the artifact reads: `pii` is the PII class, a list whose empty value is the entity stating it
holds no personal data, and `retention` is the retention rule. The gate reads those two fields. The plant
blanks `retention` rather than removing `pii`, because the schema requires `pii`, so removing it would
trip G1-01 as well and prove neither gate. The gate was not rewritten to pass; the row named a field that
does not exist and the evidence says so.

**G1-06: the control could not pass, and the artifact was corrected.** This needs no special framing
because it is the same shape as G1-04, G1-05 and G1-10. The stub PRD's `permissions` matrix carried three
rows for two roles and three entities, leaving five of the six (role, entity) pairs silent. The matrix is
now six rows, one per pair, and the goldens were regenerated from it.

## 4. The gates that found real defects before M4

The question a reviewer actually asks is not whether the gates pass their plants, which is arranged, but
whether they find anything when nobody arranged it. Four of the ten did, on artifacts that predate M4,
and each was corrected at the artifact rather than at the gate:

- **G1-04** found `nfrs.retention` reading "see data inventory": no number, no named standard, and a
  pointer where a retention period belongs.
- **G1-05** found an assumption carrying `"owner": "product"` and no `confirm_by`, so nothing obliged
  anyone to confirm it by any date.
- **G1-06** found the permissions matrix silent on five of six (role, entity) pairs.
- **G1-10** found a PRD whose three non-goals covered none of the five standard requirements, and whose
  stories mentioned none of them either: no auth, no audit trail, no deletion or export, no error
  handling, no notifications, anywhere in the document.

The other six found only what their plants were built to be found. That ratio is the strongest evidence
in the milestone that these gates are not fitted to their plants, and it is the reason each correction is
recorded with the gate that found it rather than quietly fixed.

## 5. The named job, and the artifacts a reader can open

The suite result this pack cites is the `fast gates (blocking)` job in `.github/workflows/ci.yml`
(job at :367), which runs, in order: `python -m mypy src`; the inventory check; `python -m pytest
--junitxml=ci-artifacts/fast-gates/junit.xml`; an upload of that JUnit report; the M4 capture step, which
regenerates `docs/m4/evidence/` on the runner and fails if `git diff --exit-code` finds any difference;
an upload of those captures; the unsigned M3 toy evidence and its upload; and the claims gate.

Three artifacts travel with a run of that job: `fast-gates-junit-<run_id>-<run_attempt>`,
`m4-gate-captures-<run_id>-<run_attempt>` and `m3-toy-evidence-<run_id>-<run_attempt>`. The capture
artifact is the point of the capture step: the committed captures must be the bytes the tree produces,
which the diff proves, and the upload means the reviewer can open them rather than trust a conclusion.

**The run this pack cites: pending.** The rule for this pack is one run, on the branch tip as it stands
when the pack is written, with every step of that job green and the artifacts attached. The tip is
`1808a91` and no green run on it has been recorded yet; the run id, the JUnit result and the artifact names
go here when one finishes. If the tip moves after that, the pack either waits for a green run on the new tip
or states the exact commit it certifies and that the branch has since moved.

**Thirty-one capture records in `docs/m4/evidence/` were captures of a sandbox failure and have been
regenerated on this tip.** Every one of them recorded `producer_exit_code` 1 with
`bwrap: Creating new namespace failed: No space left on device` on stderr and no stdout: they were captures
of a sandbox that never started, filed as producer evidence, and earlier rows of this pack cited them. What
replaced them, from one command over the directory: 36 records, 33 with exit 0 and 3 with exit 65 (the
malformed PRD, the invented story id and the report that does not validate against A.2), none carrying a
sandbox error. The class is now closed at write time rather than by care: the sandbox reports whether the
producer actually started, set from a launch marker and never inferred from the exit code, and the capture
writer refuses any record whose marker is absent (`tests/test_m4_capture_records.py`).

The launch marker travels on the launch channel: two fixed lines the guard writes to stderr with the shell's
`printf`, a builtin that issues one `write(2)` with no buffer, before it execs the producer, and the host
requires them as the first two lines of the stream. A producer that prints the same text later is a second
line the parser ignores, and a run whose namespace never came up carries no marker line at all, which is a
refusal rather than a record.

That is also why this pack waited for one run on one head. A pack assembled from per-file runs would have
carried those thirty-one records forward as though they were output, and the alternative to waiting was
shipping a pack whose evidence was a tool that never started.

The canary was red on lint for a period before it was fixed: run `49215986763` at `8dd2a42` failed the canary
job at its lint step, and `f6df035` fixed the ten lint errors that run reported. A reader who sees the canary
green in the cited run is seeing a result produced after that fix, not a state the job was ever in by default.

## 6. Which rows were proven where, and which were not proven at all

A row's evidence is only as good as the run that executed it, so this table says where each row's
dispatcher-level proof happened rather than implying one environment covered everything.

| Row | Producer run directly | Captures through the sandbox | Live test through `runner.run_stage` |
| --- | --- | --- | --- |
| G1-01 to G1-10 | yes, control and plant | yes | yes, in this box |
| G2-02, G2-03, G2-07, G2-09 | yes, control and plant | yes | yes, in this box |
| G2-08 | yes, control and plant | yes | **not yet executed**: written and pushed, awaiting a green CI run |

G2-08 is the one row whose dispatcher-level evidence has never run. It was written after the box had
exhausted its user namespaces (`bwrap: Creating new namespace failed: No space left on device`), so every
sandboxed test in the box failed for that reason rather than for its own, and the row is pushed with its
live test unexecuted. It closes when a green CI run executes it; until then this row is proven at producer
level and not at dispatcher level, and the pack says so rather than counting it with the others.

The box's behaviour is itself worth recording for anyone re-running this: roughly half an hour of sandboxed
gate runs accumulates enough defunct `bwrap` processes to exhaust the user-namespace limit, after which
every sandboxed test fails for the environment rather than for its subject. The sandbox was never weakened,
bypassed or given an unsandboxed fallback to get a green; the work moved to a fresh box instead.

## 7. What the pre-push check proves, and where

`scripts/prepush_check.py` runs the job's steps in the job's order and stops at the first failure:
typecheck, inventory, the suite with the JUnit report, the M4 captures regenerated, the capture diff,
then the claims gate. `--fast` swaps the whole suite for the M4 live tests and the tree guards and skips
the claims gate, which reads the full suite's report. Its docstring says that if it and the job ever
disagree, the script is the one that is wrong.

Which environment proved which step, stated because a green claim about a step nobody could run is the
failure this project keeps removing:

- **In this box**, `--fast` passed all five steps: typecheck, inventory, the M4 suite (twelve files), the
  captures regenerated, and the captures unchanged.
- **In CI**, run 49196899776 on `d1e4b06` proved the whole suite and the claims gate, which the local
  fast pass does not run.

An earlier attempt at the local pass could not run its sandbox steps at all: this box had accumulated
1927 defunct `bwrap` processes and `unshare -rn true` failed with "No space left on device". The sandbox
was not weakened, bypassed or given an unsandboxed fallback to make the script green; the box was
restarted and the pass was run afterwards. That episode is recorded here rather than left out, because
the same script in a box in that state would fail and a reader deserves to know why.

## 8. G1-11, and the pipeline change it needed

G1-11 was not declarable when the rest of this pack was written, and the reason was structural rather than
a missing entry: no stage produced a critic report. The only critic attempt in the pipeline was created at
review time, after the gates, so a gate over a critic report had nothing to read and any version of it that
passed would have had to be handed a report by the test.

**This is a change to the stage sequence, not to a gate.** The pipeline now has a critic pass inside the
stage: after the authoring attempt it judges and before the gates that read its report, it records
`<stage>/critic_report.json` as an artifact of a critic attempt, carrying the critic's pinned model id and
its own sha256. It is present at every stage and judged only at stages 1 and 2, since G1-11 is declared on
requirements alone; staging_acceptance has no critic pin, so it has no pass and no report. A reader who sees
a new critic attempt in the sequence should know it is new, that it is why G1-11 can be a gate, and that the
provenance record states the scope.

The hash is over the canonical form: the report object with `report_sha256` removed, keys sorted, separators
`(',', ':')`, UTF-8, SHA-256. A reader can recompute it from the stored bytes.

What is proven, with the case that produced it:
- The control judges the report the stage itself produced, and the report names its own hash and the critic's
  model id (`tests/test_m4_g1_11_live.py`).
- Absence is refused rather than read as clean. The stage runs with a stub that carries no report, so nothing
  produces one, and the plan refuses to assemble because a declared input has no artifact behind it. That
  refusal is recorded against the stage, and it reads differently from the assembly's other refusal - a stage
  that has produced nothing at all (`critic_report.json` versus `has produced no artifact`).
- A blocker refuses whatever its subject and names every story id it cites: the captured
  `docs/m4/evidence/g1-11-blocker.json` says "blocker C1 citing S1, S2".
- An invented story id is an error about the report, not a finding about the PRD: exit 65, no finding
  (`g1-11-invented-id.json`), as is a report that does not validate against A.2 (`g1-11-malformed.json`) and
  one naming a hash that is not its own.
- A clean report without the checks-ran line fails (`g1-11-no-checks-ran.json`).

What this cannot prove, as the definition says: no provider call happens in M4, so the critic is the stub.
A green G1-11 proves the gate's refusals over a report shape; it does not prove that a model finds a
contradiction. The report carries the critic's model id so the row can be re-read unchanged when a real
provider runs.

## 9. What this pack does not claim

- No provider call happens anywhere in M4. Every model role is a stub, and every "bundle" or "report"
  in this evidence is produced by a stub rather than a model.
- G1-03 and G1-10 are lexical checks. They prove a term or a requirement is present or absent, not that
  the writing is good, and each producer's docstring states that cost.
- G1-04 is key-based: it checks the seven NFR keys the catalogue names, so a PRD that quantified latency
  under a different key would be refused for a missing NFR rather than accepted for having one.
- G1-06 does not cross-check `roles[].permissions` against the `permissions` matrix; that is a
  consistency question between two sections, not the coverage question the row asks.
- G1-08 reads `fixtures/registry.json`, the fixture registry, because a gate runs in a sandbox with no
  database. It applies the same four rules the intake applies at `src/pipe/projects.py:39-48`.
- Every project in this milestone is synthetic or public, per the boundary rule; the confidential class
  is exercised only by the canary.
