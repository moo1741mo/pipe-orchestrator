# M4 source provenance

Every M4 source document, its origin and its bytes. Recorded so a reader can check a
document without trusting this file: the hash is of the committed file.

| File | Origin | Lines | Bytes | SHA-256 |
| --- | --- | --- | --- | --- |
| `docs/m4/01-gate-definitions.md` | reviewer-issued v1.6, supersedes v1.0, v1.2, v1.3, v1.4 and v1.5 entirely | 257 | 33,002 | `34548137c50651c99ed0208739455c7fc43b087a9e80cc012de79e11c8b6d1d4` |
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

## The launch marker, and what it discloses

A capture record is only written when the sandbox reports that the producer started, because thirty-one
records in `docs/m4/evidence` were captures of bwrap failing to create a namespace and were filed as producer
evidence: exit 1 from a tool that never launched and exit 1 from a tool that ran and failed are the same
number. The marker is carried over a writable bind mount, a fresh `mkdtemp` directory per run at mode 0700
mounted at `/marker`, written by a guard that then execs the tool, and deleted when the run returns. A
producer can delete its own markers, and the only outcome of that is a record that says `sandbox-failed` and
a writer that refuses it, so tampering can only make a record more conservative and never a false start.

What that mount discloses: `/proc/self/mountinfo` inside the sandbox names the mount source, a host temp path
and the underlying filesystem. Nothing today makes that matter, because the boundary rule confines every
project to synthetic or public until M10 and the pipeline is the only reader of that path. It is a named
obligation rather than a closed item: closing it means carrying the marker over a pipe or a sync-fd instead of
a mount, and it must be closed by the milestone that introduces the confidential class, which is the first
point at which a producer runs over something worth hiding.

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

## Repository state this work rests on

The M4 work sits on the shared working branch `m2-router-and-adapters`. `main` is a strict prefix
of it at `e1b4a81` (2026-12-10 11:27 +02:00): the merge base of `main` and the working branch is
`main`'s own tip, `git rev-list 6151122..main` is empty and `git rev-list main..6151122` is 295, and
no merge commit has ever been recorded on `main`. `main` therefore holds the M1 work up to
2026-12-07 (the closure matrix and the review bundles) but not `docs/evidence/`, and nothing after
2026-12-10.

Whether the signed milestones reach `main`, and in what shape, is **open and awaiting the owner's
decision**. There is no merge policy in the repository's docs, so no standing rule applies. Do not
fast-forward or merge `main` on the strength of this record: a fast-forward would carry 295 commits,
including unsigned in-progress work, and landing signed work and landing unsigned work are different
acts.
