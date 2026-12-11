# Review bundle format (plan section 4.2)

Every stage produces one bundle, and the same sections in the same order: the eight
of plan section 4.2, then the provider evidence that plan step 11 asks the bundle to
carry, then the asks.
`pipe.bundles.render_bundle` writes it; `tests/golden/bundles/` holds a byte-exact
golden file per stage so any drift fails a test.

1. **HEADER** - bundle id, project, data class, stage, outer round, gate battery,
   candidate, bundle hash, reviewer, who prepared it.
2. **GATE SUMMARY TABLE** - one row per gate: id, status, one-line evidence. Any
   blocking failure appears here and nothing downstream can pass.
3. **WAIVERS IN EFFECT** - every waiver with its scope, who granted it and when, or
   `none`.
4. **RAW GATE OUTPUT** - the unedited output the table summarizes, so a reviewer can
   check the table instead of trusting it.
5. **CHECKLIST** - the stage's checklist items, each with the evidence that supports
   it, and the known-mistakes sweep.
6. **PRIOR ROUND** - the previous bundle hash, the defects raised, and what changed
   since. Empty on round 1.
7. **ARTIFACTS, upstream first** - the artifacts this stage produced and the upstream
   ones it consumed, in dependency order, with version ids and content hashes.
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
10. **ASKS** - what the reviewer or the owner has to decide, phrased as questions.

The bundle hash is sha256 over the candidate's artifact versions (sections 2-8 in the
M1 wording, which predates the provider evidence section), so the header can
carry its own hash without circularity. A bundle holds only the candidate attempt's
gate results and version ids; earlier repair attempts are history and never appear.
