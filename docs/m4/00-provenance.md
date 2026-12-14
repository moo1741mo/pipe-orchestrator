# M4 source provenance

Every M4 source document, its origin and its bytes. Recorded so a reader can check a
document without trusting this file: the hash is of the committed file.

| File | Origin | Lines | Bytes | SHA-256 |
| --- | --- | --- | --- | --- |
| `docs/m4/01-gate-definitions.md` | reviewer-issued v1.9, supersedes v1.8 entirely, and v1.0 to v1.7 before it | 265 | 39,205 | `b69c2013629c3edaaf6c543b96c263fa9d32517d23c7f24301c9c5a3a14df654` |
| `docs/m4/03-appendix-c-checklist.md` | `docs/reference/pipeline-build-plan.txt` lines 3244-3459 at `37026ce`, ending where Appendix D begins at 3460 | 216 | 9,513 | `46e8d75dae6c77cf500e5ae14cac329741c29f99490d6252b2f775913f95183a` |
| `docs/m4/04-appendix-d-known-mistakes.md` | `docs/reference/pipeline-build-plan.txt` lines 3460-3496 at `37026ce`, ending where Appendix E begins at 3497 | 37 | 4,274 | `a9958657c3a220dba3114c05016b967c0fe18c86b25e9e99318a7442d4eaa831` |

Appendix A (lines 1354-1477, 124 lines, 5,134 bytes, SHA-256
`3190f244a36797245c7eae1d1aba1d7dd82c30a50ae855ef20b955b93d2f8ce6`) is not duplicated here:
v1.3 cites it by hash and it is delivered as an attachment, so a copy in the tree would be a
second record that could drift from the first.

## Revision history of the definition

v1.0 (13,423 bytes) cited the M4 section at lines 1137-1153; the real section is 1245-1261. v1.2
(18,690 bytes, `0e21b011a5f835a73b5c4579102c5d12f57229f196bcdb27e9e456601dae9d67`) corrected the
coordinates and added Appendix A's four skeletons. v1.3 (25,501 bytes,
`0bac066079318d4b940eca2ba439995c2a0feed22622af29f0f11e0ac5dcfc67`) added the environment
declarations and the receipts, and carried a contradiction of its own on Appendix C and D: the
receipts section said they are committed as M4 artifacts, while the closing note still said they are
bundle attachments only. v1.4 (219 lines, 26,709 bytes,
`c28a366a386f580c461631ad8cf1963af687b264c1f54d20df3267b3905b511d`) resolves that in favour of the
receipts section and is the canonical file. v1.5 (239 lines, 30,307 bytes,
`f766ca56669d37bc4e645956ac8cc2450c85879cdc96bc345052e64d5fa7ad4a`) settles G1-11: it rules that the
gate reads a critic report and that the report becomes a first-class stage artifact authored by the
critic role, adds the six conditions that go with it (absence is never a pass, a malformed report is an
error rather than a pass, a blocker refuses whatever its subject, every cited story id must resolve, the
report carries the critic's model id and its own hash with the attempt record binding the gate result to
that hash, and the checks-ran line is required on every report), and states that requiring the line on
every report is stricter than Appendix A's letter, with the reason. Each version was committed verbatim
and superseded in a separate commit, never merged; v1.5 replaced v1.4 in one commit, unedited. v1.6 (257
lines, 33,002 bytes, `34548137c50651c99ed0208739455c7fc43b087a9e80cc012de79e11c8b6d1d4`) adds two sections,
Plan assembly and run modes, and The pack. It rules that a plan assembled by a test holding the artifact
bytes is assembled by hand and so fails cross-cutting requirement 1, which makes production plan assembly the
requirement being met for the first time rather than new scope, and it sets four conditions on that assembly:
the read is scoped to the project and the stage with a test proving a cross-project read is refused, the plan
records which artifact versions it fed the gates, every row carries at least one run with no override
alongside its plant run, and the override names the file it replaces with the mode recorded per run. It also
rules that the pack cites one run on one head in which every row's live test executes with artifacts
attached, with no third column for unexecuted rows, and that a row depending on a toolchain not yet
installed waits for the run in which it is.

v1.7 (259 lines, 33,941 bytes, `15866d99085f297b5e56c1c9b8cfbafd5ace59285028b7e1da2099ddbc484eb0`)
replaces v1.6 in one commit, unedited, and rewrites condition two of the G1-11 wiring. It rules that the
absence of a declared gate input is refused by the plan assembly rather than by a gate finding, because a
gate's contract is to judge the inputs it is given and a gate with a mode for reporting on the absence of its
own input is a different check from the one the row defines; a report that is present but malformed remains
an error at the gate. Both are non-pass and only the layer differs. It adds two conditions: the refusal is
recorded against the stage with the missing input named, since a refusal that leaves no trace is
indistinguishable from a stage that never ran and the pack cites these refusals as the evidence that absence
is not a pass; and the refusal for a missing input must be distinguishable from the assembly's other refusal,
a stage that has produced nothing at all, with a test for each.

v1.8 (263 lines, 37,427 bytes, `27b38c83bbf9d868aaa234a9cd336d703b50c09c6d68bdeb8c6ceebc7090b634`) replaces v1.7
in one commit, unedited, and withdraws a condition the reviewer wrote in v1.3 and could not defend once it
was measured. v1.3 required the four rendered gates to carry an address-space limit with the measured reason
the defaults cannot host a browser launch. Address space means RLIMIT_AS, and no value of it hosts a browser
on this toolchain, so the condition is corrected rather than left standing: the withdrawal is the reviewer's
own, recorded as its error and not as a relaxation by the builder. Its reason generalises and is kept here
for the next definition that asks for something nobody measured - a condition nobody can satisfy does not
make a gate stricter, it makes the row unfalsifiable, and a row that can never be satisfied gets signed by
whoever reads the evidence and not the condition. The condition now names three terms separately, the
wall-clock limit, the CPU seconds consumed and the memory bound actually applied, with RLIMIT_DATA as the
per-process bound and its gaps stated in the row itself: shared mappings, which is where chromium puts what
it puts in `/dev/shm`, and file-backed mappings. Where the sandbox runs inside a container with a memory
ceiling the record names its value and how it was read; where there is no ceiling the record says so in that
word and does not let RLIMIT_DATA borrow authority from a ceiling that does not exist. CPU seconds are a
measurement summed across the process tree and the wall-clock limit is the enforced one, because RLIMIT_CPU
is per process and a scan that finishes inside the wall-clock limit can exceed it and still pass. A browser
killed at the wall-clock limit is a timeout and never a pass, and a death on a memory signal, a fork failure
or any other resource error is a resource failure recorded with the limit values and the process-table state
at that moment. One sentence is added to the M4-G2-RULES empty-pass boundary: a limits block that states
values without the measurement that chose them is a claim rather than evidence, and a limits block naming a
bound the run was not actually held to is worse than a missing one. The nine rows, their claims, artifacts,
refusal shapes, non-coverage and empty-pass boundaries are otherwise unchanged, so nothing already built is
reopened by this version.

v1.9 (265 lines, 39,205 bytes, `b69c2013629c3edaaf6c543b96c263fa9d32517d23c7f24301c9c5a3a14df654`) replaces v1.8
in one commit, unedited, and adds one sentence to the empty-pass boundary of M4-DESIGN-SYSTEM. It is the
outcome of a measurement rather than a reading. The design system declares a focus state for four components
and a focus-ring token with two contrast pairs behind it, and the stylesheet implemented that state only as
`[data-state="focus"]`, markup the specimens carry. A real tab-through on the clean screens found the
browser's own outline, `auto 1px`, and not the system's ring, so the manifest check passed while the token was
used by nothing a user receives. The reviewer's ground for making it the row's requirement rather than a design
improvement is recorded here because it is the reason and not the outcome: under the alternative, G2-05's clean
control would be produced by the browser and not by the artifact, so deleting the design system entirely would
leave the control still passing, and a control that cannot discriminate is worth less than a named gap because
the gap is visible and a false control is not. The boundary now also refuses a state the stylesheet implements
only for the specimen attribute, says that for the states accessibility depends on the evidence is the
interaction rather than the specimen, and requires pointer-driven states that stay specimen-only to be recorded
in those terms rather than counted as live. The nine rows are otherwise unchanged.

## What the design sheet was actually doing

Two findings, both made by measurement and both about the generated stylesheet rather than about a gate.

The first: every focus rule in `design/app.css` referenced `var(--focus-ring)` while the `:root` block the
generator writes defines `--colors-focus-ring`. The declaration was invalid at computed-value time, so the
computed outline was style `none` with width `3px` left behind, and no focus rule rendered at all - not the
live one, and not the three specimen rules that predate this work. `[data-state="focus"]` therefore never
drew a ring either, which is a different fact from the state existing only in a picture: the state did not
exist anywhere.

The second, and it is the general one: that was not confined to the focus rules. At `4d12cb5` the sheet
referenced 36 distinct custom properties, defined 45, and 20 of the referenced ones were defined by nothing,
all 20 of them colours, because the generator writes colours with their group prefix and the sheet referred
to them without it. Every colour declaration in the sheet was invalid, so the mockups were rendering with no
colour at all. `docs/m4/evidence/g2-design-resolution-check.json` carries the check at both ends: 36
referenced, 45 defined, 20 undefined before the fix, and 36 referenced, 45 defined, none undefined after it.
`build()` now rewrites any `var(--name)` that resolves under no definition into `var(--colors-name)` when
that name is defined, so the sheet cannot reference a colour it does not define.

The consequence for the evidence is that every rendered result taken before the fix is superseded as a clean
control: axe had no real colour to evaluate, so a zero on that sheet says nothing about the sheet whose
tokens resolve. The four gates were re-run afterwards and each reports 0 findings on the fixed sheet, and
that is the zero the pack may cite.

Three sheet states are named here so nobody chases a hash that never described the tree. `5c49d8bf` was an
intermediate sheet from the run before the variable-name fix and was reported once in prose as if it were the
committed value; it was never committed. `7c491c35` is the sheet at `4d12cb5`, 5,586 bytes: the focus ring is
wired and the colours are still bare, so the resolution check reads 20 undefined properties there. `bc5ad772`
is the resolved sheet, 5,824 bytes, first produced by the rewrite at `8e469f6` and then produced again
byte-for-byte by the literal names in the generator at `6fbcf00`, where the resolution check reads none
undefined. The resolution pair is therefore 20 undefined to 0 across the last two, and the third state is the
same bytes as the second.

The lesson, which is not about CSS and belongs here rather than in a commit message: the pinned test that
`design/app.css` equals its generator passed throughout, and it was telling the truth. Both sides of that
comparison were wrong in the same way. A pin proves the artifact was not hand-edited; it cannot prove the
artifact works.

## The launch marker, and what it discloses

A capture record is only written when the sandbox reports that the producer started, because thirty-one
records in `docs/m4/evidence` were captures of bwrap failing to create a namespace and were filed as producer
evidence: exit 1 from a tool that never launched and exit 1 from a tool that ran and failed are the same
number. The marker travels on the launch channel rather than over a mount. The guard is `/bin/sh -c` running
before the exec; it writes two fixed lines to stderr, `gate-launch sandbox` and then `gate-launch started` or
`gate-launch producer-missing`, and the host requires those two lines as the first two lines of the stream.
The write is the shell's `printf`, a builtin that issues a single `write(2)` with no stdio buffer, which is
what makes the ordering argument a property of the mechanism rather than a discipline about flushing: nothing
can be buffered and lost between the guard and the exec.

It cannot be forged for an ordering reason rather than a permission reason. The producer only exists after the
exec, so nothing it prints can precede the guard's lines, and a producer that prints the same text later is a
second line the parser ignores - the test writes those lines from inside a producer and the record still reads
started with the producer's own stream intact. The three states are: `started` means the producer was reached,
`producer-missing` means the interpreter was not executable, and no marker line at all means the namespace
never came up. A `sandbox` line with no `started` line means the namespace came up and the producer was never
reached, which is a refusal like the others and not a record that says the sandbox was fine: the writer
accepts a record only when the started line is present. The guard tests `[ -x "$1" ]`, which is the
interpreter rather than the script, so a missing script still records started and then carries the
interpreter's own exit code.

What the sandbox still discloses, measured rather than read. The marker mount was removed, so there is no
writable host path inside the sandbox at all. The residual disclosure is that every bind in the launcher names
its host source in `/proc/self/mountinfo`, and a probe inside the sandbox shows it: the workspace bind appears
as `... /tmp/tmpoluamthj /work ro,...` and the toolchain bind as `... /usr /usr ro,...`. For the pipeline's own
runs that path is a working clone under the runner's home, which tells a producer where the repository lives.
Closing it means feeding inputs over file descriptors into a tmpfs inside the sandbox rather than binding
them, which is a larger launcher change and must be closed by the milestone that introduces the confidential
class, alongside the marker mount obligation that is now discharged.

## Two exclusions the critic pass needed, and the fuse in one of them

Counters that say "author and one repair" exclude the critic attempt, because a critic pass is not an
authoring attempt: that exclusion is permanent and needs no condition.

The token-sample and routing queries also exclude it today, and that exclusion is a fuse. It is right while
the critic is the stub, which reaches no provider, routes nowhere and reports no usage. On the day a real
critic runs it will make a model call, route somewhere and report usage, and these queries would then
under-count a stage's token rate and its routing without saying so. The conditional form was tried and does
not work as written: the stub critic attempt carries `usage_available` true while reporting zero tokens, so
keying on that flag counts it as a measured sample of zero. The exclusion therefore stays unconditional and
this paragraph is the obligation: when the critic becomes a real provider, the predicate must key on what the
attempt actually reports - a non-zero token count or a routing decision - and both queries must be revisited
with a test that a critic attempt carrying usage is counted.

## The critic pass, and where it runs

The pipeline has a critic attempt in the stage sequence, after the authoring attempt it judges and before the
gates that read its report. It is present at every stage and judged only at stages 1 and 2: the pass records
`<stage>/critic_report.json` as an artifact of the critic attempt wherever the stage has a critic pin, and
G1-11 is declared only on the requirements stage. It exists because no stage produced a critic report before
M4 - the only critic attempt was created at review time, after the gates - so a gate over a critic report
would have had nothing to read. A stage with no critic pin, which is staging_acceptance, has no pass and no
report.

The report's hash is over the canonical form the producer writes: the report object with the
`report_sha256` key removed, serialised with keys sorted and separators `(',', ':')`, encoded UTF-8, and
hashed with SHA-256. A reader can recompute it from the stored bytes and check that both sides meant the
same canonical form rather than trusting that they did.

Appendix C and D are committed as M4 artifacts at `docs/m4/03-appendix-c-checklist.md` and
`docs/m4/04-appendix-d-known-mistakes.md`, and their presence in the tree is a stated condition of
M4-PROMPT-BINDING being claimable, because a checklist that does not exist cannot be filled.

## Repository state this work rests on, and the one fast-forward to main

The M4 work sits on the working branch `m4-plan`. The milestones are sequential in that branch's graph and on
the clock: the three M2 commits `6c77888`, `3fe3b70` and `c24ae50` are dated 2026-12-11 21:15-21:19, the M3
commits run 2026-12-13 16:39-18:18, and the evidence commit `6151122` is 2026-12-13 19:45 +02:00.
`git merge-base --is-ancestor 6c77888 6151122` exits 0, and `6151122` is not an ancestor of `6c77888`. An
earlier reading in this project reported M2 commits sitting after M3 commits; that came from a date-ordered
`git log` listing rather than from the graph, and the tangle it described does not exist. It is recorded here so
nobody re-derives it, and so no merge policy is written to work around a non-sequence that is not there.

M3 was certified on a source commit and a run rather than on a commit of its own: the reviewer's v1.7
definition, at `docs/m4/01-gate-definitions.md:25`, records M3 as certified on source
`37026ce0261075b69f9200e168ea4b6b8a7258e5`, tree `e3901b9a`, run `49134129508`. `6151122` is not that
certification. Its parent is `37026ce` itself and its subject names that source, so it is the CI evidence
commit for the certified source - the battery's evidence, row state and capture for it - sitting one step
above it.

The three M2 commits are ancestors of `37026ce`: `git merge-base --is-ancestor` exits 0 for `6c77888` and for
`c24ae50`. The M3 certification of that source therefore already contains them. They add a reconciliation
record at `docs/m2-reconciliation.md`, an adapter-boundary test, a Gemini-implemented-only test, and one
classification line in `scripts/inspect_call_paths.py`; no production code. There is no M2 signing record in
the tree and none is claimed here: what covers them is the certification that came after them.

On 2026-12-14 the owner approved moving the signed work to `main`, to the last signed milestone only. `main`
was fast-forwarded from `a9f34c8f7bc86882dd1895bb165f42a7879e39c1` to
`6151122408d529d904080422af392f2279f8834c`: 137 commits, no merge commit, no force, no tag, no release. The
push was `git push git@github.com:moo1741mo/pipe-orchestrator.git 6151122408d529d904080422af392f2279f8834c:refs/heads/main`,
and `git ls-remote origin refs/heads/main` read back `6151122408d529d904080422af392f2279f8834c` after it. The
pushed tree carries no M4 path: `git ls-tree -r --name-only 6151122` returns 0 paths matching `m4`, and
`src/pipe/critic.py`, `src/pipe/gate_plans.py` and `scripts/m4_capture_gate.py` are absent from it. The 87 M4
paths in this branch appear only between `6151122` and the tip.

Two corrections belong in the record with the push. `main` was not at `e1b4a81` when this was decided, and
this was not the first update to `main`: `a9f34c8` (2026-12-11 20:42) already carried two merges, `1149732`
merging round-24-provenance and `10714b1` merging round4-candidate. An earlier note in this project reported
`main` at `e1b4a81` with no merge ever recorded because it read a local `main` ref rather than `origin/main`,
which is the failure this section is written to make checkable rather than memorable.

## The stderr hypothesis, and a count that was attached to the wrong commit

Run `49215986763` at `8dd2a42` is red. The reviewer's reading of it was that a failing test might assert on the
sandbox's stderr, which would make the marker strip incomplete rather than the tests wrong. The run's JUnit
artifact cannot be read from this box - artifact download needs a credential and the job-logs endpoint answers
403 - so the question was settled by reproducing the red commit instead of by reading a summary. At `8dd2a42`,
in a worktree of its own, the seven files that failed:

    python3 -m pytest tests/test_kill_matrix.py tests/test_m2_row_state.py \
      tests/test_m2_step11_provider_evidence.py tests/test_m2_step5_routing.py \
      tests/test_state_and_artifacts.py tests/test_paper_run.py tests/test_tooling_identity.py -q
    -> 15 failed, 71 passed in 42.31s

The fifteen are named rather than counted: the five parametrisations of
`test_a_sigkill_at_a_named_point_resumes_without_duplicate_work`, then
`test_the_built_state_round_trips_and_the_six_database_rows_read_it`,
`test_m2_assembler_exports_real_producer_output_from_a_disposable_restore`,
`test_the_unmeasured_block_names_the_gaps_instead_of_staying_silent`,
`test_run_stage_records_the_decision_and_the_bundle_carries_it`,
`test_inner_budget_is_three_then_the_candidate_goes_to_review_as_a_fail_bundle`,
`test_the_stub_attempt_records_its_token_counts`,
`test_every_stage_has_exactly_one_attempt_per_kind_and_round`,
`test_prompt_is_rebuilt_from_stored_artifacts_and_is_stable`,
`test_digest_is_deterministic_across_processes` and `test_the_runner_is_out_of_its_own_manifest`. Every one of
them is the critic pass appearing as an attempt: an extra row where "author + one repair" was counted, a missing
routing decision for the critic attempt, a kind list that now contains it, a thin-sample line that moved. None
asserts on stderr.

The one test in the tree that does assert on the gate stderr stream is
`tests/test_state_and_artifacts.py::test_live_dispatch_runs_reviewed_command_and_records_non_replay_evidence`,
whose producer writes `dispatch sentinel` to stderr and which requires that text to survive into the stored raw
output. It passes at `8dd2a42` (2 passed, 34 deselected, run alone). So the strip reconstructs the producer's
stream correctly and the hypothesis is closed by measurement rather than by withdrawal.

An earlier report of this project put the red commit's failure count at nine. That figure was produced at a later
head and reported as the red commit's, which is the shape of the mistake rather than a detail of it: a number true
of one thing stated as true of another. Fifteen is the count at `8dd2a42`, it supersedes the nine, and the two are
not to be reconciled by assuming a fix landed between them.

## The process table these runs depend on

The container's PID 1 does not reap, so every sandboxed run that leaves a child behind leaves a zombie that
nothing available here can clear. Baseline taken at 2026-12-14T10:21:58+02:00, immediately before the first
rendered-gate run, with `ps -eo stat,comm | awk '$1 ~ /^Z/' | wc -l`:

    168 zombies in total, of which 129 are defunct bwrap
    /proc/sys/kernel/pid_max 262144, /proc/sys/kernel/threads-max 65536

A run that dies with a fork, `EAGAIN`, `No space left on device` from namespace creation or any other
resource-shaped error is attributed to this table and recorded with the count at that moment, not to the gate or
to the code under test. The counts above are the baseline that attribution is measured against.

## No push without the whole fast suite, and why the rule exists

On 14 December the branch was pushed eight times on a suite that was red for three independent reasons, and
none of the three was visible to the person pushing. The habit behind it is worth naming because the rule is
the answer to it: the local check before a push was `python3 -m pytest` on two M4 test files, the rendered
live tests and the design components, never the whole suite. Two files passing says the two files pass; it
says nothing about the golden bundle comparison, the call-path inspection or the M2 execution path, and all
three were red while the two files were green.

The rule, from here: no push happens without the whole fast suite exiting 0. Not a file list, not the tests
that look related to the change. The pre-push check is the suite CI runs in its fast gates job, which is the
only local check whose green means what the hosted job's green means:

    python3 -m pytest

The cost of the habit is on the record rather than in a resolution: one stale golden (the four rendered rows
recorded at gate_def_version 1 while the catalogue declares 2), one inspection failure (a subprocess added to
production code outside the reviewed inventory) and one behaviour regression (a browser-served stage's attempt
row read back as a stub once the critic pass began writing an attempt after it) all rode along on a day of
pushes, and each was found by CI reporting a step name rather than by the person who pushed it.

Two consequences follow. A green run of a subset is never reported as "the suite passes", and a red CI step is
reported as a step name until the failing tests are named from a local reproduction, because the hosted logs
answer 403 without a credential and a step name is not a test name.

## The pin ceremony, and why it is not an obstacle

The tooling identity could not be recomputed while eighteen committed probe scripts were unclassified, so they
were classified with a reason each. That edit could not be applied quietly, because `var/followup/tooling_identity.py`
is the runner, and the runner is pinned by a value it cannot rewrite: `var/followup/gates_merge.py` holds its
path, sha256 and the commit it was taken from, and `check_runner_pin` refuses evidence from an unpinned runner.

So the change went in twice. `3a13ec2` carries the classification and the reason for each script. `2bf49bf` records
that commit and the runner's sha256 in the pin, and moves the two constants the pin test reads. The pin's own check
then passes, which is the only way it can pass: a pin that a change to the runner does not move is not a pin.

That is the mechanism working rather than a cost of it. Every other red in this round came from a record that had
silently stopped matching the thing it named, and this is the one place where the tree refuses to let that happen:
the runner cannot describe itself as unchanged when it has changed. The ceremony is the price of that refusal, and
it is worth paying once per change to the instrument rather than once per defect it would have hidden.

## v1.12 supersedes v1.11, and v1.11 is not in the tree

v1.12 is the definition at 299 lines, 47,719 bytes, sha256 308cefbd278b7e363ec8588bbe0211c967de27c60e9952db899fb3b7dd83de97, committed verbatim as
`docs/m4/01-gate-definitions.md`. It supersedes v1.11 (281 lines, 44,488 bytes, sha256
db0af7182921ba2ab6ec574ac2ca8138a90c0e52de5abc836350a37e59aa1c20), which was reviewed and never committed, so
there is no commit of it to point at and nothing to revert.

Two reasons, both in v1.12 itself. The first is the list: v1.11 said four of the nine G2 gates need a rendering
engine and named those four, but the only G2 ids it mentioned anywhere were G2-01 through G2-07, so it asserted
nine and named seven. v1.12 names all nine by id with the catalogue's names and says which are rendered, which is
what made the declared-gate-set red settleable at all. The second is a correction to v1.11: it said the four
rendered gates were at catalogue version 2 and the other design gates at version 1. All nine are at version 2,
the five static gates having reached 2 before the last golden was made. That also gives the better account of the
stale golden: it was stale against a bump of four inside a set that had already been bumped once, which is why
four cells moved rather than nine.

## The battery record's acceptance rule

The checklist gate that requires a committed battery record could not be satisfied on any fresh tree: the record
can only be committed after the battery runs, and committing it moves the tree, so a record whose measured tree
equals the tree under test cannot exist on that tree. The reviewer's ruling of 14 December 2026 is committed
verbatim at `docs/00-m0-decisions/17-checklist-battery-record-acceptance-2026-12-14.md`, 20 lines, 3,821 bytes,
sha256 e989bdeb6b01fd908e9a63f2effbeeff6cd5437bdd94e9ff00ff5aa2c4a85e87, and it is the authority for what that gate
accepts. Revision 1 of the ruling, sha256 3047588ceb89fdd63feffded5c10397ac46d47a6c73480a36bebe811febd2b32, was
superseded before either was committed, because clause 4 did not yet say that the manifest lists the record's own
path; revision 2 says it, so the checker implements clause 3 literally rather than special-casing the record.

It is not in `docs/m4/01-gate-definitions.md`, which is scoped to the nine M4 rows and is the wrong home for an M1
gate's acceptance rule. The M3 scope receipt stays pinned to `37026ce` and does not acquire the exception.
