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
