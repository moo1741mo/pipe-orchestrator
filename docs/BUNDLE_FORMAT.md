# Review bundle format (plan section 4.2)

Every stage produces one bundle, and the same sections in the same order: the eight of
plan section 4.2 with ASKS still eighth, then the two sections plan step 11 asks for.
`pipe.bundles.render_bundle` writes it; `tests/golden/bundles/` holds a byte-exact
golden file per stage so any drift fails a test.

1. **HEADER** - project id and name, data class, stage, outer round, the source commit and
   tree when the bundle names one, the bundle hash, the live-validation line, and the providers
   line. It does not print a bundle id, a gate battery, a candidate, a reviewer or a prepared-by
   line: the renderer prints what the data model holds, and the bundle id is the row's identity
   rather than a field in the text.
2. **GATE SUMMARY TABLE** - one row per gate: id, status, one-line evidence. Any
   blocking failure appears here and nothing downstream can pass.
3. **WAIVERS IN EFFECT** - the waivers the bundle's attempt carries, one row each: the
   fingerprint, the reason, the approver and the expiry, or `none`. A waiver's scope is not printed
   because the schema does not store one; the fingerprint names the gate result it covers.
4. **RAW GATE OUTPUT** - the unedited output the table summarizes, so a reviewer can
   check the table instead of trusting it.
5. **CHECKLIST** - the stage's checklist items, each with the evidence that supports
   it, and the known-mistakes sweep.
6. **PRIOR ROUND** - the previous bundle hash, the defects raised, and what changed
   since. Empty on round 1.
7. **ARTIFACTS, upstream first** - the artifacts this stage produced and the upstream
   ones it consumed, in dependency order, with version ids and content hashes.
8. **ASKS** - what the reviewer or the owner has to decide, phrased as questions. It closes with
   one line pointing at sections 9 and 10 for the evidence behind them.
9. **PROVIDER EVIDENCE** - the provider-side facts a reviewer cannot read off the
   artifacts, added for plan step 11: activation evidence (the allowlist entry at the
   commit the bundle names, the record hashed against it, and whether the quoted
   decision is in that record), dormant isolation (every implemented provider the tree
   does not activate, with the pins, routing decisions and attempts that name it),
   the terms review (each row in its own words, the record's hash against the row, the
   data-class agreement, and the gate's own verdict for a live call today), quota-wall
   parking and resumption (each park, the attempts before and after it, and whether any
   completed work appears twice), and an explicit list of what the bundle does not
   measure. A block with nothing to show says what it does not claim: a run that never
   hit a quota wall is not evidence that a wall is handled.

The bundle hash is sha256 over the candidate's sorted artifact versions, keyed by logical name,
version number and content hash (`compute_bundle_hash`). It is not a hash of this text, which is why
the header can carry its own hash without circularity; the render hash, sha256 of the rendered text,
is stored on the bundle row beside it. A bundle holds only the candidate attempt's
gate results and version ids; earlier repair attempts are history and never appear.

10. **RECONCILIATION** - project-wide, not scoped to the bundle's own stage: every `ok` attempt in
   the project, grouped by stage, so a stage the bundle does not own is still judged here. Per
   stage, the calls measured, the estimated tokens in and out against the
   reported tokens in and out, the delta and its percentage in each direction, the verdict for each
   direction, and the call verdict. Each direction is judged by its own tolerance, printed with its
   row id, its source and its date: the tolerance is the newest recorded row for that direction,
   applied to every stage in the table, and the line says so rather than claiming a per-attempt
   tolerance. A stage whose estimate was never recorded prints as not judged in that direction
   rather than as an overspend. The verdict is `budget.reconciliation_verdict`'s, the same function
   the accounting boundary applies, so the two cannot disagree. A call whose provider reported no
   usage, or that could not be judged in a direction, is named with its attempt id and its reason
   and never counted as reconciled.
