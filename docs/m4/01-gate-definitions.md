# M4 gate definitions, v1.0

Reviewer-issued definition of the rows M4 is certified against. Issued 13 December 2026.

Source of scope: `docs/reference/pipeline-build-plan.txt` in the repository, commit `37026ce0261075b69f9200e168ea4b6b8a7258e5`, blob `555708112f63`, 100,593 bytes. The M4 section is lines 1137 to 1153 of that file. The review-side checks for stages 1 and 2 come from its section 4.6, and the repair and round rules from sections 4.4 and 4.5.

Nothing here adds scope to the milestone. Every row names something the plan already promises, and where I could not read a promised detail the row says so instead of inventing it.

## Entry conditions

1. M3 is certified on source `37026ce0261075b69f9200e168ea4b6b8a7258e5`, tree `e3901b9a`, run 49134129508. Its eight rows are not re-opened by M4.
2. The boundary rule applies from M4 onward: every project in the system is synthetic or public until M10. The confidential class exists in the schema and is exercised only by the canary test.
3. The regression rule applies from M4 onward: after any change to a prompt, model pin, gate, pack or skeleton, the synthetic sample-request suite and the seeded-defect suite both re-run, and nothing is accepted if either regresses.
4. The egress allowlist stays empty, no tier is claimed anywhere, and the push guard and one-writer rule are unchanged.
5. No provider call is required by any M4 row. The 20 sample requests run on synthetic input, and the tier question belongs to the router work already signed at M2.

## Row format

Each row states the claim in one sentence, the artifact that proves it, what a refusal looks like where refusal is the correct outcome, what the row does not cover, and the boundary where a pass could be empty. That last line is the one that matters: it names the failure this row exists to catch.

## The nine rows

### M4-INTAKE

Claim: a request naming a pack that is coming soon is captured as a waitlist request and never produces a PRD.

Artifact: the intake record for each of the two planted coming-soon requests, holding the request text, the pack named, the timestamp and the waitlist entry; plus proof that no PRD artifact version exists for that project.

Refusal shape: the intake refuses to start stage 1, names the pack as coming soon, and records the waitlist request rather than discarding the submission.

Does not cover: whether the waitlist is ever followed up on, and whether the pack catalogue is correct. Those belong to the pack registry.

Empty-pass boundary: a waitlist row on its own is not evidence. The row fails if a PRD version exists for that project, and it fails if the only proof that the PRD was never created is a log line rather than the artifact store.

### M4-PRD-SCHEMA

Claim: the PRD is validated against a JSON schema whose stack enum is generated from the pack registry rather than written by hand, and an invalid PRD is refused with the offending field named.

Artifact: the schema file; a validation run over one PRD that omits a required section, showing the refusal naming that field; and a regeneration of the enum from the registry that is byte-identical to the committed schema, so the enum is provably generated.

Refusal shape: schema validation fails, and the error names the field and the section, not just "invalid".

Does not cover: whether the PRD content is any good. Quality is the critic's and the reviewer's business, not the schema's.

Empty-pass boundary: a schema that accepts an empty object, or whose required list does not include the sections the plan names (stories, roles and permissions matrix, data inventory with PII classes, NFRs, non-goals, assumptions, open questions, feasibility flags and decisions, risk list), is not a pass. The refusal must name the specific field that was missing.

### M4-PROMPT-BINDING

Claim: the author and critic prompts are versioned artifacts, and each stage 1 attempt records which prompt versions produced it, so a result can never be attributed to an unknown prompt.

Artifact: the prompt files with a stable identifier and a hash; the attempt record for each sample request naming the author prompt hash and the critic prompt hash; and the critic report present in the G1 bundle.

Refusal shape: an attempt that cannot name its prompt versions is refused rather than recorded, because a result whose prompt is unknown cannot be reproduced or tuned.

Does not cover: prompt quality, which is measured by M4-SAMPLE-BATCH. It also does not cover the prompt specification itself: the plan says the prompts are built from Appendix A, and Appendix A sits past the point I could read from the plan file (see open questions).

Empty-pass boundary: a prompt file existing is not a pass. The row fails if the recorded hashes do not match the files in the tree, or if the critic's report is absent or is the author's own text restated.

### M4-G1-RULES

Claim: each of the five planted bad PRDs fails the G1 component that should catch it, and the clean candidate passes, so the gate discriminates rather than failing everything.

Artifact: five runs, one per planted defect, each showing the G1 raw output and the component that fired; plus the clean candidate's G1 output showing a pass.

The five planted defects and the component each must trip, in the plan's own language:
- vague NFR: the numeric-NFR check, or the vague-word lint where the vagueness is lexical rather than numeric.
- missing role: the roles and permissions coverage check.
- contradictory stories: the contradiction check, or the critic report where the contradiction is semantic.
- unresolved open question: the open-question rule.
- unavailable stack: REQ-STACK, the same rule the intake uses.

Refusal shape: G1 fails, the raw output names the component that fired and the location in the PRD, and the failure is recorded against that artifact version.

Does not cover: PRD quality beyond the five planted classes. A sixth class of bad PRD that G1 misses is a finding for a later round, not a failure of this row.

Empty-pass boundary: five failures with no clean pass is a gate that rejects everything, and it fails this row. A failure that names no component, or names a component whose stated rule does not correspond to the planted defect, also fails. This is the control that M3-CERT-DEFECTS established and it carries over.

### M4-DESIGN-SYSTEM

Claim: the design token scale carries computed contrast for every pair the component set uses, against a stated threshold, and every component in the accessible set declares the states the design stage requires.

Artifact: the token file; the computed contrast matrix with the actual ratios and the threshold applied; the component state manifest naming, for each component, which states exist; and a check that runs the computation rather than reading a table.

Refusal shape: a token pair below threshold is refused at the point of use, naming the pair and the measured ratio.

Does not cover: taste, hierarchy or brand. Those are review judgements at stage 2, not gate results.

Empty-pass boundary: a contrast table that lists pairs without computed ratios is a claim, not evidence. So is a component set whose "states" are declared in a manifest that nothing checks against the rendered component.

### M4-G2-RULES

Claim: each of the five planted bad mockups fails the G2 component that should catch it, and the clean mockup passes.

Artifact: five runs, one per planted defect, each showing the G2 raw output and the component that fired; plus the clean mockup's G2 output showing a pass.

The five planted defects and the component each must trip, in the plan's own language:
- hard-coded colour: token lint.
- contrast failure: axe, or the contrast check, with the measured ratio.
- missing error state: the state-manifest check.
- keyboard trap: the keyboard test.
- overflow at 360px: the overflow check at three viewports, naming the narrowest one.

Refusal shape: G2 fails, the raw output names the component, and where the defect is measurable the measurement is printed rather than asserted.

Does not cover: flows, copy or screen-to-requirement traceability, which the review checks cover at stage 2 rather than the gate.

Empty-pass boundary: the same control as G1. Five failures without a clean pass fails the row. A viewport claim that only ran one width fails the overflow case even if the defect was caught, because the plan asks for three.

### M4-SAMPLE-BATCH

Claim: the 20 sample requests run through stage 1 as a measured batch, with the pass rate recorded against the inner repair budget, and every request that does not pass carries a written failure analysis.

Artifact: a per-request record holding the attempts used, the G1 output of the final attempt, the verdict and the attempt count; the aggregate pass rate over the 20; and one failure analysis per non-pass, naming the component that blocked it and the direction of the fix.

Refusal shape: a request that exhausts the inner repair budget of three attempts is recorded as a non-pass with its analysis, not retried silently until it passes.

Does not cover: the 80% target as a hard pass mark. The plan says to start there and tune it, so the number is measured and recorded, not enforced.

Empty-pass boundary: a "pass" that carries no G1 output is not a pass. A batch whose attempts are not counted cannot show it stayed inside the repair budget. And a target change with no date, no reason and no record is a moved goalpost rather than a measurement.

### M4-BUNDLE-REHEARSAL

Claim: for stages 1 and 2, a verdict can be reached from the bundle alone, without opening the repository.

Artifact: the first three real bundles as pasted, in the format of section 4.2, carrying the G1 or G2 raw output first, the artifact versions with their hashes, the screenshots at three viewports for the design stage, and the as-asks section. My verdict on each, and the format changes made in response, recorded with the date they took effect.

Refusal shape: a bundle that leaves me needing the repository to judge an artifact fails the row, and the format changes until it does not.

Does not cover: the content verdicts themselves. This row is about whether the evidence travels, not whether the work is good.

Empty-pass boundary: a bundle that is complete in structure but whose raw output is a summary rather than the tool's own text fails. So does a bundle whose artifact hashes do not resolve to the versions named.

### M4-REGRESSION

Claim: the regression rule is enforced mechanically, so a change to a prompt, model pin, gate, pack or skeleton re-runs both the synthetic sample-request suite and the seeded-defect suite, and a regression in either blocks acceptance.

Artifact: the run record for one change that touches a prompt or gate, showing both suites ran on the same source and both results, and the mechanism that ties the re-run to the change rather than relying on memory.

Refusal shape: a change with either suite red is refused, and a change with either suite missing is refused as unproven rather than treated as green.

Does not cover: which changes are trivial enough to skip. If the list is prompts, model pins, gates, packs and skeletons, that is the list.

Empty-pass boundary: two green suites on different sources do not satisfy this row. Neither does a green suite that ran because someone remembered to run it.

## Cross-cutting requirements

1. Every row's evidence is regenerated by a named job on the certified source, not assembled by hand. A record that names a source whose evidence was produced elsewhere is not evidence.
2. Where a row has a refusal, the refusal names the field, component or artifact it is about. A refusal that only says "failed" does not satisfy the row.
3. Where a row has a control, meaning a clean candidate that must pass, the control is required. A gate that fails everything must not be able to satisfy a seeded-defect row.
4. Counts are recorded with the artifacts that produce them. A number in a summary that no artifact supports is not a result.

## What M4 does not cover

- Stages 3 onward, including the contract and schema work, HR1, the backend and frontend packs, integration, QA and security, staging and acceptance, and handoff.
- The router, adapters and tiers, which were signed at M2.
- Client-facing approval mechanics beyond the intake form and the coming-soon routing.
- Any provider call or tier claim.

## Open questions

1. Appendix A. The plan file is 100,593 bytes and my fetch of it caps at 50,000 characters, so I have read through line 1164 and Appendix A sits beyond that. M4-PROMPT-BINDING is defined on what the plan says in its M4 section, and the prompt contract itself has to be checked against Appendix A when it lands. If the builder can paste Appendix A, the row can name the prompt sections properly rather than generically.
2. The 80% figure. I have treated it as a measurement rather than a pass mark because the plan says to tune it. If the intent is a hard mark at 80% for the first certification, say so and the row changes.
3. The five G1 classes and five G2 classes are the plan's own words. If the repository's gate catalogue already assigns identifiers to the G1 and G2 components, the row should cite those identifiers rather than the descriptions I used. I will take the catalogue's names when they exist, provided the mapping to the planted defect is stated.
