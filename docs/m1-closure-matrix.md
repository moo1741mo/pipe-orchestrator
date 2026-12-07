# M1 closure matrix: every defect from D-01 to D-45 in one place

One row per defect, with where its record lives and who accepted it. The point of the
column 'accepted by' is that a closure the reviewer accepted and a closure the build agent
claims are different things, and the bundle should not blur them.

Sources held here, hashed as they are on disk:
  verdict-cc81ecee.txt: 7db01430c81394bf499d71e2d50f0182641f0b6512a93ff43a8728ac78221f17
  verdict-round2-0eb26ab1.txt: 015da432bed2baa558aea52da8f0a8653af85fa78a860f9edb61603f8d4073d8
  verdict-round3-5e85965b-58cb1bff.txt: 5e85965b65686ea86a67d128ee34abfe88971e0ba560446cebdd642a78bd1785
  verdict-round4-2026-12-06-713b793a.txt: df0ef768ff467cee73ca49444f780ea9822535c8606cb07ecbba3ca9720a1e9b
  verdict-delta-2026-12-06-4f6fd95b.txt: de374cc38e807981d007c84fd796aebc0f8a41ed9a40c264a0a0688c8b1b1cfa

| ID | what it was about | severity | source artifact | recorded where | status as recorded | accepted by |
| --- | --- | --- | --- | --- | --- | --- |
| D-01 |  | unknown | not in the artifacts held | no row in either changelog | no status in the artifacts held | not recorded |
| D-02 | replace(old, new, 1) hit the first matching text rather than the mutant's line, so five pairs shared text and the second | major | not in the artifacts held | fixtures/m1_changelog.json | fixed | reviewer (Gate E: CLOSED) |
| D-03 | Partly closed: the foreign-key test was good, but the path-class tests were blind to nesting. | major | not in the artifacts held | fixtures/m1_changelog.json | fixed | build agent's claim only |
| D-04 | Not closed: the required tests were missing (D-18) and D-23 was new. | major | not in the artifacts held | fixtures/m1_changelog.json | fixed | build agent's claim only |
| D-05 |  | unknown | not in the artifacts held | no row in either changelog | no status in the artifacts held | not recorded |
| D-06 | Not closed for the third round: the evidence was one test at one kill point, and exit code 137 came from a literal in ru | major | not in the artifacts held | fixtures/m1_changelog.json | fixed | build agent's claim only |
| D-07 |  | unknown | not in the artifacts held | no row in either changelog | no status in the artifacts held | not recorded |
| D-08 |  | unknown | not in the artifacts held | no row in either changelog | no status in the artifacts held | not recorded |
| D-09 |  | unknown | not in the artifacts held | no row in either changelog | no status in the artifacts held | not recorded |
| D-10 |  | unknown | not in the artifacts held | no row in either changelog | no status in the artifacts held | not recorded |
| D-11 |  | unknown | not in the artifacts held | no row in either changelog | no status in the artifacts held | not recorded |
| D-12 |  | unknown | not in the artifacts held | no row in either changelog | no status in the artifacts held | not recorded |
| D-13 |  | unknown | not in the artifacts held | no row in either changelog | no status in the artifacts held | not recorded |
| D-14 |  | unknown | not in the artifacts held | no row in either changelog | no status in the artifacts held | not recorded |
| D-15 |  | unknown | not in the artifacts held | no row in either changelog | no status in the artifacts held | not recorded |
| D-16 |  | unknown | not in the artifacts held | no row in either changelog | no status in the artifacts held | not recorded |
| D-17 |  | unknown | not in the artifacts held | no row in either changelog | no status in the artifacts held | not recorded |
| D-18 | Three closures cited tests that did not exist: the resume matrix test, two conformance tests, and tests/test_golden_map. | blocker | not in the artifacts held | fixtures/m1_changelog.json | fixed | build agent's claim only |
| D-19 | Only **/ patterns matched nested paths, so the plan's own layout (backend/eslint.config.js, frontend/tsconfig.json, pack | blocker | not in the artifacts held | fixtures/m1_changelog.json | fixed | build agent's claim only |
| D-20 | Evidence was not tied to a fresh run of this tree: M1-MUTATION read a cached report, three gates were 0 ms pseudo-comman | major | not in the artifacts held | fixtures/m1_changelog.json | fixed | build agent's claim only |
| D-21 | ON CONFLICT (id, version) DO UPDATE rewrote command, blocking and version_reason at the same version, so blocking=false  | major | not in the artifacts held | fixtures/m1_changelog.json | fixed | build agent's claim only |
| D-22 | The reviewer kept D-22 partly closed: the review rows are the source of truth, but nothing tied the four rows back to th | major | not in the artifacts held | fixtures/m1_delta_changelog.json | fixed | reviewer (Gate E: CLOSED) |
| D-23 | The trigger was BEFORE INSERT OR UPDATE OF provider_id, model_id, so UPDATE attempt SET stage_id = <a stage of a confide | major | not in the artifacts held | fixtures/m1_changelog.json | fixed | build agent's claim only |
| D-24 | test_bundle_hash_ignores_timing asserted the stored hash equalled itself and never recomputed after the duration change; | minor | not in the artifacts held | fixtures/m1_changelog.json | fixed | build agent's claim only |
| D-25 | Thresholds were weaker than the plan with no recorded reason (G4-05 and G7-10 at 60, G4-04 flat 80), G4-14 p95 was 400 m | minor | not in the artifacts held | fixtures/m1_changelog.json | fixed | build agent's claim only |
| D-26 | not_done items M1-14 and M1-15 had a blank reason, the header showed the pair as certified with no fixture marker, and s | minor | not in the artifacts held | fixtures/m1_changelog.json | fixed | build agent's claim only |
| D-27 | The false positive is closed; see D-39 for the regressions | Major | round-4 verdict | no row in either changelog | The false positive is closed; see D-39 for the regressions | not recorded |
| D-28 | Closed. Residuals are in D-45 | Major | round-4 verdict | no row in either changelog | Closed. Residuals are in D-45 | not recorded |
| D-29 | Not closed. See D-40. The disabled-provider trigger and the preconditions are good and tested | Major | round-4 verdict | no row in either changelog | Not closed. See D-40. The disabled-provider trigger and the preconditions are good and tested | not recorded |
| D-30 | Closed. Early escalation with a reason, and the level, are tested. The reason rule is weak (D-44c) | Major | round-4 verdict | no row in either changelog | Closed. Early escalation with a reason, and the level, are tested. The reason rule is weak (D-44c) | not recorded |
| D-31 | Closed | Major | round-4 verdict | no row in either changelog | Closed | not recorded |
| D-32 | D-22 was only partly closed for m1_gate: only round 3 existed as a review row, so round 4 was derived from a row the sam | Major | round-4 verdict | fixtures/m1_delta_changelog.json | fixed | reviewer (Gate E: CLOSED) |
| D-33 | Closed pending outputs. I need the per-mutant output for state.py and invalidation.py on this tree. The new runner.py te | Major | round-4 verdict | no row in either changelog | Closed pending outputs. I need the per-mutant output for state.py and invalidation.py on this tree. The new runner.py tests pin stub constants (55, 40, 400), which kills mutants but tests little | not recorded |
| D-34 | Closed. It is honest. Add the end-of-life note (see M0) | Major | round-4 verdict | no row in either changelog | Closed. It is honest. Add the end-of-life note (see M0) | not recorded |
| D-35 | Closed | Minor | round-4 verdict | no row in either changelog | Closed | not recorded |
| D-36 | The catalog carried the plan converter's mid-word wraps (probl em+json, sta ging, break s) and two checklist items were  | Minor | round-4 verdict | fixtures/m1_delta_changelog.json | fixed | reviewer (Gate E: CLOSED) |
| D-37 | check_evidence compares gate ids only; version and blocking differences are reported but do not refuse a bundle. gate_re | Minor | round-4 verdict | fixtures/m1_delta_changelog.json | fixed | reviewer (Gate E: CLOSED) |
| D-38 | fnmatchcase is case-sensitive, so PYPROJECT.TOML bypasses it on a case-insensitive filesystem. Symlinks are not handled. | Minor | round-4 verdict | fixtures/m1_delta_changelog.json | fixed | reviewer (Gate E: CLOSED) |
| D-39 | Two regressions from the D-27 fix: suppression markers were checked only in test files, the lookbehind hid test.describe | Major | delta verdict | fixtures/m1_delta_changelog.json | fixed | build agent's claim only |
| D-40 | D-29 was half done: no pipe policy entry point, the seed still upserted the policy and registry tables, nothing defined  | Major | delta verdict | fixtures/m1_delta_changelog.json | fixed | build agent's claim only |
| D-41 | The immutability trigger could be bypassed: NEW.bundle_id <> OLD.bundle_id is NULL when the column is set to NULL, the f | Major | delta verdict | fixtures/m1_delta_changelog.json | fixed | build agent's claim only |
| D-42 | The delta's claims were not under the D-18 gate and its numbers were not from a run: a stale changelog, no failing-then- | Major | delta verdict | fixtures/m1_delta_changelog.json | fixed | build agent's claim only |
| D-43 | The repair seam breaks for the first real agent: the brief carried version names and hashes but no content, it listed ei | Minor | delta verdict | fixtures/m1_delta_changelog.json | fixed | build agent's claim only |
| D-44 | Four weak points: any free-text reason satisfied the invalidation guard, review.py wrote outer_round itself, any non-bla | Minor | delta verdict | fixtures/m1_delta_changelog.json | fixed | build agent's claim only |
| D-45 | Eight clauses in the delta verdict's D-45 cell: approve --bundle optional, the 0004 CHECK constraints untested, 0004 edi | Minor | delta verdict | fixtures/m1_delta_changelog.json | fixed | reviewer (Gate E: CLOSED) |

## The M0 documents

| ID | what it is | recorded where | status | accepted by |
| --- | --- | --- | --- | --- |
| M0.1 | data classification policy | docs/00-m0-decisions/01-data-classification.md | text fixed; owner signature outstanding | owner, or reviewer where noted |
| M0.2 | provider terms table | docs/00-m0-decisions/02-provider-terms.md | deferred to M2 by the reviewer; no signature now | owner, or reviewer where noted |
| M0.3 | funding decision | docs/00-m0-decisions/03-funding-decision.md | owner's decision, not a code item | owner, or reviewer where noted |
| M0.4 | repo and versions | docs/00-m0-decisions/04-repo-and-versions.md | text fixed, including the 3.10 end-of-life position | owner, or reviewer where noted |
| M0.5 | golden project | docs/00-m0-decisions/05-golden-project.md | G1-11 rounding reconciled with the currency-exponent rule | owner, or reviewer where noted |
| M0.6 | sample requests | docs/00-m0-decisions/06-sample-requests.md | unchanged; reviewer asked for no change | owner, or reviewer where noted |

## Where the record is thin, stated plainly

- D-01, D-05 and D-07 to D-17 have no row in either changelog in this bundle and no
  carried-over status in the round-4 or delta verdict. Their record is the round-1 and
  round-2 bundles, which are not in this tree. The matrix says so rather than filling
  the gap with a status nobody gave.
- D-27 to D-31, D-34 and D-35 had no changelog rows when this matrix was written; D-33 has
  one now, in fixtures/m1_delta_changelog.json, with the runner sweep recorded beside it;
  their status here is the reviewer's own carried-over sentence from the delta verdict,
  quoted in the status column.
- Seven closures are the reviewer's: D-02, D-22, D-32, D-36, D-37, D-38 and D-45. Every
  other row is the build agent's claim, with its tests named in the changelog.
