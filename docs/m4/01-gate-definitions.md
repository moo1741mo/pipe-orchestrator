# M4 gate definitions, v1.12

Reviewer-issued definition of the rows M4 is certified against. Issued 13 December 2026.

Source of scope: `docs/reference/pipeline-build-plan.txt` in the repository, commit `37026ce0261075b69f9200e168ea4b6b8a7258e5`, blob `555708112f63`, 100,593 bytes, 4,050 lines. The M4 section is lines 1245 to 1261, headed "M4. Stages 1 and 2: requirements, feasibility, design (M)". The two rules that apply from M4 onward are at line 1166. The review-side checks for stages 1 and 2 come from section 4.6 at line 1035, and the repair and round rules from section 4.4 at line 995 and section 4.5 at line 1017. Appendix A runs from line 1354 to line 1477, where Appendix B begins.

Revision note for v1.2. v1.0 cited the M4 section at lines 1137 to 1153. Those coordinates are wrong: they are the tail of section 4.7 and all of 4.8. The error came from reading the file through a text fetch that collapses blank lines, which shifts every line number after the first collapsed block and shifts it further the deeper the read goes. The content in v1.0 was checked against the text and stands; only the coordinates were wrong. All coordinates here come from a raw-bytes read of the file, and every citation names the heading as well as the number, so a reader can land the passage even if a coordinate drifts.

v1.2 adds what Appendix A actually says, now that its text has been read rather than inferred: the four prompt skeletons and the fields each one must carry. That changes M4-INTAKE and M4-PROMPT-BINDING from claims about prompts existing to claims about specific required content, and it settles the contradictory-stories question, because Appendix A's critic procedure is where a semantic contradiction is caught.

v1.3 records three rulings that came out of the builder's gate-by-gate plan. The four G2 gates that need a rendering engine are certified under a pinned toolchain with their own recorded limits, on conditions set out in M4-G2-RULES and in Environment declarations. The sample batch is the 23 requests that exist, with the plan's 20 as a floor and a stated denominator. And the critic's model half is recorded as unproven under the stub, because M4 proves the gate and not the model. v1.3 also adds the receipt rule for the implemented-against-placeholder split.

v1.4 changes one paragraph and nothing else. The closing note on Appendix C and D still said, from v1.2, that they belong in the bundle as referenced material, which contradicted Receipts item 3 in the same document. It now states the commitment with both line ranges and hashes, and keeps the part that was true and worth keeping: no row is defined on their content, but their presence is a condition of M4-PROMPT-BINDING being claimable. A reader who diffs v1.3 against v1.4 should see that paragraph and no other change.

v1.5 rules on how G1-11 is wired, after the builder found that no critic report exists anywhere in the pipeline as an artifact. The gate reads a report, which is the catalogue's own rule text rather than a choice made now; what needed settling was provenance, and the conditions are that the report is a first-class artifact authored by the critic role with its model id and hash, that its absence or malformation is a refusal or an error and never a pass, and that the checks-ran line is required. The section is in M4-G1-RULES.

v1.6 adds two things the builder's own trace made necessary. The first is that a gate plan built by whoever calls the runner is hand assembly, so production plan assembly is required before any row's evidence counts, with a declared override for plants and a recorded run mode. The second is that the pack cites one run on one head in which every row's live test executes, with no third column for rows that were only proven somewhere else.

v1.7 names the layer at which a missing critic report is refused, after the builder found that no stage produced a critic report at all. Absence is refused by plan assembly before the gate runs, and the refusal is recorded against the stage with the missing input named. A report that is present but malformed stays an error at the gate. Both are non-pass; the difference is which layer says so.

v1.8 corrects a condition I wrote in v1.3 and could not defend once it was measured. That condition required the four rendered gates to carry an address-space limit, with the measured reason the defaults cannot host a browser launch. Address space means RLIMIT_AS, and the builder measured that no value of it hosts a browser: the table is in the condition now. The word was mine and it was wrong, so the condition is corrected rather than left standing as a requirement that cannot be met, because a condition nobody can satisfy does not make a gate stricter, it makes the row unfalsifiable. The three limit terms are now named separately, the memory bound is the one that exists with its gaps stated, and the CPU limit is recorded as a measurement rather than as the enforcement, since it is per process and cannot bound a browser. Nothing else changes: the nine rows, their claims, artifacts, refusal shapes, non-coverage and empty-pass boundaries are as they were, apart from one added sentence on limits blocks in M4-G2-RULES.

v1.9 adds one sentence to the empty-pass boundary of M4-DESIGN-SYSTEM, and it comes from a measurement rather than a reading. The design system declares a focus state for four components and a focus.ring token with two contrast pairs behind it, and the stylesheet implements that state only as [data-state="focus"], which is markup the specimens carry. A real tab-through on the clean screens found the browser's own outline, auto 1px, and not the system's 3px solid ring, so the manifest check passed while the token was used by nothing a user receives. The boundary as written caught the version of that failure where a state is declared and never rendered, and missed the version where it is rendered as a specimen and never implemented for the interaction. The sentence now names that version. It adds no new work to the design stage: the ring is already declared, the width and offset are already in the generator, and what changes is that the row can no longer pass while the state exists only in a picture. Pointer-driven states that are specimen-only are recorded in those terms rather than fixed here, because accessibility is the promise this row carries and hover styling is a design-quality question for a later round.

v1.10 corrects the account in v1.9 and adds the check whose absence let the defect through. v1.9 said the stylesheet implements the focus state only as a specimen attribute, so the token was used by nothing a user receives. That was too generous: the specimen did not receive it either. The generated sheet references its colour tokens without the group prefix the generator writes, var(--focus-ring) where the :root block defines --colors-focus-ring, so the declaration is invalid at computed-value time and the ring never rendered anywhere. Read out of the sheet itself: 36 distinct custom properties are referenced, 21 of them are defined by nothing, and all 21 are colours. So every colour declaration in the sheet was invalid, not only the focus rules, and the spacing, type and radius references, which do carry their prefix, were the only ones that ever applied. The empty-pass boundary from v1.9 stands as written and needs no change. What was missing was a check, so the artifact for M4-DESIGN-SYSTEM now includes one: every custom property the stylesheet references must be defined by the token file, with the counts of references and definitions reported. A sheet that names a property nothing defines renders as though the token did not exist, and a row about a token scale that cannot see that is a row about a token file rather than about a design system.

v1.11 answers two questions about what this document does and does not own, because the answers were implicit and an implicit answer is what produced a red suite. The first is versioning. This document's version versions the nine rows. A gate's catalogue version versions what that gate declares: its command, its limits, its mounts and its inputs. A golden is a record of what a tree produced and is neither of those. The three were being read as one thing, so a bump of four gates from catalogue version 1 to 2 appeared nowhere except in a golden that had not been regenerated, and the only way to discover that a row's evidence had changed meaning was a failing suite. There is now a section that says which version is which, records that the four rendered gates are at catalogue version 2 as of this version, and requires a bump to be announced, recorded and landed in the same commit as the golden it moves.

The second is what the tree has to contain. A pin that the repository's ignore rules excluded existed only on the machine that ran the job, and the four rendered rows would have cited it as the thing that fixed the engine behind a certified result. The entry conditions now require that any file a row's evidence cites is tracked, proved by a check rather than by an eye. The shape that hid it is worth recording: a var/ directory with negations for two paths makes tracked-ness something a reader has to reason about, where a plain tracked directory is checkable at a glance, which is what the pin became.

Neither change alters any row's claim, artifact, refusal shape, non-coverage or empty-pass boundary.

v1.12 supersedes v1.11 before either is committed, for two reasons, and the second is a correction of my own sentence rather than an addition. The first is that this document asserted nine G2 gates and named seven: the ids that appeared anywhere in it were G2-01 to G2-07, because each had been named where a row needed it and G2-08 and G2-09 were never mentioned at all. A document that says nine and names seven cannot settle what a stage declares, which is why a test, a catalogue and a bundle line could each hold a different number and none of them be checkable against the definition. The design stage's declared set is now written out in M4-G2-RULES, by id, with the catalogue's own name for each, and with the rule that a declared set larger or smaller than the nine is a finding to be explained rather than a definition change.

The second is that v1.11 said the four rendered gates were at catalogue version 2 and the other design gates at version 1. Read out of the catalogue, all nine are at version 2: the five static gates reached 2 before the golden was last made, and the four rendered ones moved to 2 when they gained their own limits and a toolchain mount. That reconciles with the golden diff, which moved four cells rather than nine, and it is a better account of the same defect than the one I gave: the golden was stale against a bump of four, inside a set that had already been bumped once. Correcting it matters because a document that states the wrong version for five gates is the same class of error as the golden it was complaining about.

Nothing here adds scope to the milestone. Every row names something the plan already promises, and where I could not read a promised detail the row says so instead of inventing it.

## Entry conditions

1. M3 is certified on source `37026ce0261075b69f9200e168ea4b6b8a7258e5`, tree `e3901b9a`, run 49134129508. Its eight rows are not re-opened by M4.
2. The boundary rule applies from M4 onward: every project in the system is synthetic or public until M10. The confidential class exists in the schema and is exercised only by the canary test.
3. The regression rule applies from M4 onward: after any change to a prompt, model pin, gate, pack or skeleton, the synthetic sample-request suite and the seeded-defect suite both re-run, and nothing is accepted if either regresses.
4. The egress allowlist stays empty, no tier is claimed anywhere, and the push guard and one-writer rule are unchanged.
5. No provider call is required by any M4 row. The 20 sample requests run on synthetic input, and the tier question belongs to the router work already signed at M2.
6. Every file a row's evidence cites exists in the committed tree. A pin, a fixture or a record that exists only on the machine that ran the job is not evidence, and a path the repository's ignore rules exclude is the same as a path that does not exist. A mechanical check proves that the paths the evidence names are tracked, so that this is found by a check rather than by a reader who happens to notice.

## Row format

Each row states the claim in one sentence, the artifact that proves it, what a refusal looks like where refusal is the correct outcome, what the row does not cover, and the boundary where a pass could be empty. That last line is the one that matters: it names the failure this row exists to catch.

## Three versions, and which one is which

1. The version in this document's title versions the nine rows. It moves when a row's claim, artifact, refusal shape, non-coverage or empty-pass boundary changes.
2. A gate carries its own catalogue version, which versions what that gate declares: its command, the limits it runs under, the mounts it needs and the inputs it reads. As of v1.12 every gate in the design stage's declared set, G2-01 through G2-09, is at catalogue version 2: the five static gates reached 2 before the last golden was made, and the four rendered ones moved to 2 when they gained their own limits and a pinned toolchain mount. Every other gate's version is read from the catalogue rather than from this document, and the evidence names the id and the version of every gate a row rests on.
3. A golden is neither of those. It is a record of what a particular tree produced, and it is regenerated by the documented script in the same commit as any change that moves it.
4. A bump to a gate's catalogue version changes what a row's evidence means, so it is announced and recorded rather than discovered. A bump that arrives without the golden it moves has put the version somewhere the only evidence of it is a red suite, which is what happened here: four gates moved to version 2, the golden still said 1, and nothing in this document said either number.

## The nine rows

### M4-INTAKE

Claim: a request naming a pack that is coming soon is captured as a waitlist request and never produces a PRD.

Artifact: the intake record for each of the two planted coming-soon requests, holding the request text, the pack named, the timestamp and the waitlist entry; plus proof that no PRD artifact version exists for that project.

Refusal shape: the intake refuses to start stage 1, names the pack as coming soon, and records the waitlist request rather than discarding the submission.

Does not cover: whether the waitlist is ever followed up on, and whether the pack catalogue is correct. Those belong to the pack registry.

Empty-pass boundary: a waitlist row on its own is not evidence. The row fails if a PRD version exists for that project, and it fails if the only proof that the PRD was never created is a log line rather than the artifact store.

What Appendix A adds, from A.4: the intake is a structured questionnaire, not a free-text box. The stack question offers only the registry's certified pairs, with coming-soon packs shown disabled, and it carries an explicit non-goals question and a question about how the client will decide the result is accepted. So this row also requires the intake capture to hold the client's answers to the A.4 questions for each of the two planted requests, with the coming-soon pack visible and disabled in the recorded form rather than absent from it. A form that hides the unavailable pack is not the behaviour the plan asks for.

The row is about coming-soon packs only. A request naming a pack that does not exist, or a pair that is not certified, is refused with its own named reason and is not written to the waitlist. Three outcomes that look alike at a glance must stay distinguishable in the record, because a waitlist entry where a refusal belongs would report the wrong rule as working.

### M4-PRD-SCHEMA

Claim: the PRD is validated against a JSON schema whose stack enum is generated from the pack registry rather than written by hand, and an invalid PRD is refused with the offending field named.

Artifact: the schema file; a validation run over one PRD that omits a required section, showing the refusal naming that field; and a regeneration of the enum from the registry that is byte-identical to the committed schema, so the enum is provably generated.

Refusal shape: schema validation fails, and the error names the field and the section, not just "invalid".

Does not cover: whether the PRD content is any good. Quality is the critic's and the reviewer's business, not the schema's.

Empty-pass boundary: a schema that accepts an empty object, or whose required list does not include the sections the plan names (stories, roles and permissions matrix, data inventory with PII classes, NFRs, non-goals, assumptions, open questions, feasibility flags and decisions, risk list), is not a pass. The refusal must name the specific field that was missing.

### M4-PROMPT-BINDING

Claim: the author, critic, repair and intake prompts are the four skeletons of Appendix A, versioned, and each stage 1 attempt records which versions produced it, with the critic running on a different model family from the author.

Artifact: the four prompt artifacts with stable identifiers and hashes; the attempt record for each sample request naming the author prompt hash, the critic prompt hash and the two model families; and the critic report present in the G1 bundle in A.2's output shape, authored by the critic role with the critic's model id on it rather than filed under the author's files, with the attempt binding the gate result to the report's hash.

The four skeletons, from Appendix A at lines 1354 to 1477, 124 lines, SHA-256 3190f244a36797245c7eae1d1aba1d7dd82c30a50ae855ef20b955b93d2f8ce6:
- A.1 author prompt, whose output schema is files, checklist, assumptions, asks and contract_issues, and whose checklist items each carry a status of done, not_applicable or not_done plus evidence of file:line, test name or rule id, with a reason where the status is not done and no item left blank.
- A.2 critic prompt, whose output schema is defects with id, severity as blocker, major or minor, location, defect, why_it_matters, required_fix and verification, plus unverifiable_items and gate_gap_suggestions. Its rule that a clean run returns an empty list plus one line naming the checks it ran is the empty-pass control for this row.
- A.3 repair brief, whose output is files plus a change log keyed by defect id with status fixed, cannot_fix or disagree, a change, a verification and a reason.
- A.4 requirements intake questionnaire, which is M4-INTAKE's form.

Refusal shape: an attempt that cannot name its prompt versions and model families is refused rather than recorded, because a result whose prompt is unknown cannot be reproduced or tuned. An author output missing a checklist item, or carrying one with no evidence, is refused at the schema step rather than passed to the critic.

Does not cover: prompt quality, which is measured by M4-SAMPLE-BATCH, and the contents of the known-mistakes and checklist appendices, which the prompts reference as Appendix C and D and which are outside M4's four skeletons.

Empty-pass boundary: a prompt file existing is not a pass. The row fails if the recorded hashes do not match the files in the tree, if the critic ran on the same model family as the author, which Appendix A forbids in the heading of A.2, if the critic's report is absent, or if a clean critic run is recorded as an empty object with no line naming the checks it ran.

### M4-G1-RULES

Claim: each of the five planted bad PRDs fails the G1 component that should catch it, and the clean candidate passes, so the gate discriminates rather than failing everything.

Artifact: five runs, one per planted defect, each showing the G1 raw output and the component that fired; plus the clean candidate's G1 output showing a pass.

The five planted defects, the catalogue identifier each must trip, and the rule behind it:
- vague NFR: G1-04, numeric NFRs. The plant must be an NFR with no number in it, so exactly one component fires. If a plant would trip both G1-03, the vague-word lint, and G1-04, it is ambiguous and does not count, because the row cannot attribute the refusal.
- missing role: G1-06, roles and permissions coverage.
- contradictory stories: G1-11, the critic report, on the consistency check in A.2 procedure step 4. This is the ruling on the one identifier that was open. The plan lists the critic report as a G1 component in section 4.6, and Appendix A puts cross-artifact consistency in the critic's procedure, so a semantic contradiction belongs to the critic rather than to a linter that does not exist. The row accepts G1-11 on one condition: the refusal must come from the critic's defect list at blocker severity and must name both conflicting story ids, so a reader sees the contradiction rather than a verdict. If the catalogue's identifier for the critic-report component turns out not to be G1-11, the row follows the catalogue's identifier for that component and the mapping line changes, nothing else.
- unresolved open question: G1-05.
- unavailable stack: G1-08, REQ-STACK, the same rule the intake uses.

Refusal shape: G1 fails, the raw output names the component that fired and the location in the PRD, and the failure is recorded against that artifact version.

Does not cover: PRD quality beyond the five planted classes. A sixth class of bad PRD that G1 misses is a finding for a later round, not a failure of this row.

Empty-pass boundary: five failures with no clean pass is a gate that rejects everything, and it fails this row. A failure that names no component, or names a component whose stated rule does not correspond to the planted defect, also fails. This is the control that M3-CERT-DEFECTS established and it carries over.

What this row does not prove about the critic, stated here rather than discovered at review. No provider call is permitted in M4, so the critic runs on the stub model. The contradiction plant therefore proves the gate: that a blocker-severity critic item naming both story ids is refused and that the refusal quotes both. It does not prove that a model finds a semantic contradiction, and the record says so where a reader will meet it. The same applies to A.2's different-model-family control: with two stub families it is satisfied structurally, and it becomes a substantive check only when a real provider model authors and a different family criticises. The contradiction plant is re-run as a model test at the first milestone where that happens, and until then the model half is recorded as unproven rather than implied by a green gate.

How G1-11 is wired, ruled after the builder found that no critic report exists as an artifact today.

The gate reads a report. That is not a choice being made now: the catalogue's rule text for G1-11 is "Structured critic report; any blocker-severity item blocks", and section 4.6 lists the critic report among the components of G1's raw output. The alternative, a linter judging contradictions directly, is the rule invented to fill a gap that this document already rules out.

So the work is provenance, and these are the conditions.

1. The critic report is a first-class stage artifact authored by the critic role, carrying the critic's model id, its own hash, and A.2's output shape: defects with id, severity, location, defect, why_it_matters, required_fix and verification, plus unverifiable_items and gate_gap_suggestions. It is not filed under the author's files, because a report attributed to its author is a false record. The attempt record binds the gate result to the report's hash, so a gate result names the report it judged rather than the file that happened to be on disk.

2. Absence is never a pass. A missing report is refused before the gate runs, by the plan assembly, because a gate whose declared input is absent has nothing to judge and a gate that reports on the absence of its own input is a different check from the one this row defines. The refusal is recorded against the stage and names the missing input, so a reader can tell a stage that refused for a missing report from a stage that has not produced anything yet, which the assembly refuses for a different reason. A report that is present but does not validate against A.2's shape is an error at the gate rather than a pass, because a malformed report is indistinguishable from a clean one to a reader and the gate must not resolve that ambiguity in the direction of green. Both outcomes are non-pass; the layer that says so differs.

3. A blocker refuses whatever its subject. Where a blocker's location cites more than one story id, the refusal names every id it cites, and each cited id must resolve to a story in the PRD. A blocker citing an id that does not exist is an error about the report rather than a finding about the PRD, because otherwise the "names both ids" requirement can be satisfied with invented ids.

4. A clean report is an empty defects list plus the line naming the checks it ran, as Appendix A.2 requires, and a clean report without that line fails. I am also requiring the checks-ran line on reports that carry defects, which is stricter than Appendix A's letter. The reason is that one line is what distinguishes a critic that looked from one that returned what it was primed to return. If that is too strict for the builder's liking, the fallback is Appendix A's letter, with the line enforced only on the clean case, and the record then says so instead of leaving it ambiguous.

5. First-class beyond M4: yes. A.2's output is a product of the pipeline at every stage, and section 4.6 pastes it in every stage's bundle, so the shape is set here rather than retrofitted at M5. Later stages adopt the same artifact when they are built; M4's obligation is the shape and the instances for stages 1 and 2.

6. The model half stays unproven under the stub, as the paragraph above says. The artifact carries the critic's model id precisely so that when a real provider runs, the same row can be re-read without changing its shape.

### M4-DESIGN-SYSTEM

Claim: the design token scale carries computed contrast for every pair the component set uses, against a stated threshold, and every component in the accessible set declares the states the design stage requires.

Artifact: the token file; the computed contrast matrix with the actual ratios and the threshold applied; the component state manifest naming, for each component, which states exist; a check that runs the computation rather than reading a table; and a check that every custom property the stylesheet references is defined by the token file, reporting the number of references and the number of definitions, because a sheet whose references do not resolve renders as though the tokens were not there at all.

Refusal shape: a token pair below threshold is refused at the point of use, naming the pair and the measured ratio.

Does not cover: taste, hierarchy or brand. Those are review judgements at stage 2, not gate results.

Empty-pass boundary: a contrast table that lists pairs without computed ratios is a claim, not evidence. So is a component set whose "states" are declared in a manifest that nothing checks against the rendered component. And so is a state the stylesheet implements only for the specimen's data-state attribute, where the user's own interaction with the same component produces nothing: a specimen that demonstrates a state the component does not have is a picture of the state, not the state. For the states accessibility depends on, focus first among them, the evidence is the interaction and not the specimen. Where a declared state is specimen-only and pointer-driven, hover and active for example, the record says so in those terms and does not count it as live.

### M4-G2-RULES

Claim: each of the five planted bad mockups fails the G2 component that should catch it, and the clean mockup passes.

Artifact: five runs, one per planted defect, each showing the G2 raw output and the component that fired; plus the clean mockup's G2 output showing a pass.

The five planted defects, the catalogue identifier each must trip, and the rule behind it:
- hard-coded colour: G2-02, token lint.
- contrast failure: G2-03, with the measured ratio printed next to the threshold.
- missing error state: G2-07, the state-manifest check.
- keyboard trap: G2-05, the keyboard test.
- overflow at 360px: G2-04, the overflow check, which the plan requires at three viewports, so a run that only checked one width fails this case even if it caught the defect.

Refusal shape: G2 fails, the raw output names the component, and where the defect is measurable the measurement is printed rather than asserted.

Does not cover: flows, copy or screen-to-requirement traceability, which the review checks cover at stage 2 rather than the gate.

Empty-pass boundary: the same control as G1. Five failures without a clean pass fails the row. A viewport claim that only ran one width fails the overflow case even if the defect was caught, because the plan asks for three. A limits block that states values without the measurement that chose them is a claim rather than evidence, and a limits block naming a bound the run was not actually held to is worse than a missing one, because it reads as a bound. Either fails the row.

The design stage's declared set is these nine gates. The id and the name are the catalogue's; the sentence after each is the catalogue's own description of what the producer does, and the rule text governs where the two differ.

- G2-01 Accessibility scan. axe-core over every screen in every state, serious and critical blocking. Rendered.
- G2-02 Token lint. Refuses a colour literal, an inline style and a hard-coded dimension in a screen or a component. Static.
- G2-03 Contrast. Computed ratios from the token file against the stated thresholds. Static.
- G2-04 Responsive. No clipped or overflowing content at 360, 768 and 1280. Rendered.
- G2-05 Keyboard. A scripted tab-through reaching every interactive element with visible focus and no trap. Rendered.
- G2-06 Touch targets. Every interactive target at or above the WCAG 2.2 minimum, stated as a number. Rendered.
- G2-07 State manifest. Every declared screen state rendered, and every rendered state declared. Static.
- G2-08 Traceability. Both directions: every screen maps to a story that exists, and every story maps to a screen. Static.
- G2-09 HTML hygiene. No external reference, no placeholder text, balanced markup. Static.

A stage that declares more or fewer than these nine is a finding to be explained, not a definition change. This document names the set, so a declared set of twelve means either three gates have been added that M4 does not certify or the reader is looking at another stage's set, and either way the number to reconcile is the declared set against this list rather than against another count.

Four of the nine G2 gates need a rendering engine: G2-01 axe, G2-04 Playwright at three viewports, G2-05 a scripted tab-through, G2-06 measured touch targets. The ruling is to build them on a real engine rather than replace them with static approximations, and the conditions are these.

- The toolchain is pinned at exact versions and named in the evidence per gate: node, chromium, playwright, axe-core and html-validate, each with its version, plus the hash of the pin or lock file that fixed them. A later image change must not be able to change the engine behind a certified result without changing the evidence.
- The install happens in the CI setup step where the network exists. The run happens inside the sandbox with no network, and the row requires a rendered gate producing a real report inside that sandbox while the M3 network probe still refuses. "The toolchain is present" is not evidence that the tool ran under the conditions the row claims.
- The four rendered gates carry their own recorded limits, named in the evidence, in three separate terms rather than one: the wall-clock limit, the CPU seconds the run consumed, and the memory bound the run was actually held to. The record keeps the three apart, because each does a different job and two of them do less than their names suggest.
- The memory bound is the bound that exists, named with its value and how it was read, not the bound that is easiest to state. A browser cannot be held to RLIMIT_AS, and that is measured rather than argued. On the pinned toolchain, in the sandbox shape the gates already use: 128MB hangs and is killed by the wall-clock limit, 512MB dies on SIGTRAP, 1024MB on SIGABRT, 4GB and 8GB fail inside node first with a WebAssembly out-of-memory raised from undici's llhttp, and 16GB lets node survive while the browser itself closes. The mechanism is that virtual address space is reserved far beyond what is committed, by node and by chromium both, so a limit on it bounds a quantity nobody cares about. The row therefore records RLIMIT_DATA at a stated value as the per-process bound, and states what that bound does not cover: shared mappings, which is where chromium puts what it puts in /dev/shm, and file-backed mappings. Where the sandbox runs inside a container with a memory ceiling, that ceiling is the total bound and the record names its value and how it was read; where there is no such ceiling, the record says so in that word and does not present RLIMIT_DATA as a total bound. The measurement table itself is carried in the evidence, dated and tied to the pinned toolchain version and the kernel version it was taken on, as the measured reason an address-space limit cannot host a browser launch.
- CPU seconds are recorded as what the run consumed, summed across the process tree, and not as the thing that enforces anything. RLIMIT_CPU is per process, and the record shows by measurement that a scan finishing inside the wall-clock limit can exceed a per-process CPU limit and still pass, because the process holding the limit sits idle while each chromium child gets its own allowance. So the CPU figure is a measurement and the wall-clock limit is the enforced one. A browser killed at the wall-clock limit is recorded as a timeout, never as a pass. A run that dies on a signal from a memory bound, on a failure to fork, or on any other resource error is recorded as a resource failure with the limit values and the process-table state at that moment, and never as a gate result.
- The assertions do not move. Same tools named, axe blocking at serious and critical, the same three viewports at 360, 768 and 1280, a tab-through that must reach every interactive element with visible focus and no trap, and the WCAG 2.2 minimum for touch targets stated as a number. Any reduction in those is option B by stealth and needs a new ruling rather than a note.
- The clean mockup control passes the same gate on two consecutive runs on the same source, with both runs recorded. A rendered check that passes once may be a flake, and a flake is not a pass.
- Font availability is part of the measurement, because text metrics decide overflow at 360px. The font set is pinned or the measurement runs against a fixed fallback, and the evidence says which. An unpinned font set makes the overflow result depend on the machine that ran it.

### M4-SAMPLE-BATCH

Claim: the 20 sample requests run through stage 1 as a measured batch, with the pass rate recorded against the inner repair budget, and every request that does not pass carries a written failure analysis.

Artifact: a per-request record holding the attempts used, the G1 output of the final attempt, the verdict and the attempt count; the aggregate pass rate over the 20; and one failure analysis per non-pass, naming the component that blocked it and the direction of the fix.

Refusal shape: a request that exhausts the inner repair budget of three attempts is recorded as a non-pass with its analysis, not retried silently until it passes.

Does not cover: the 80% target as a hard pass mark. The plan says to start there and tune it, so the number is measured and recorded, not enforced.

Empty-pass boundary: a "pass" that carries no G1 output is not a pass. A batch whose attempts are not counted cannot show it stayed inside the repair budget. And a target change with no date, no reason and no record is a moved goalpost rather than a measurement.

Count ruling: the batch is the 23 requests the repository already holds with expected outcomes, and the plan's 20 is recorded as a floor that 23 satisfies. The set is committed with a hash before the run and is not curated afterwards. The denominator is stated rather than implied: 23 total, of which the waitlist rows never reach G1 and are recorded as waitlist outcomes, and the G1 pass rate is computed over the rows that reached stage 1, with both numbers in the record. The plan's 80 percent starting target applies to that judged set, and the rate is labelled as a mechanism measurement on stub-authored candidates, not a model-quality measurement.

The four waitlist rows are not interchangeable and the record must not merge them. Two name a coming_soon pack and belong to M4-INTAKE. The other two are refused for different reasons, an unknown pack and an uncertified pair, and each must produce its own named refusal rather than a waitlist entry. A record that calls all four waitlist would hide which rule fired.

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

## Environment declarations

A row's claim is about what a check asserts, not about the machine that hosted it. So an environment may be declared and an assertion may not be reduced.

1. Where a gate cannot run inside the default runner limits, the gate records its own limits and the measured reason, and the runner still kills at those limits. A limit that is declared but not enforced is a hole.
2. Where a gate needs a tool that is not in the base image, the toolchain is pinned at exact versions, installed where the network exists, and named per gate in the evidence. The run itself happens with no network. Where the lock file does not pin a runtime, the version the evidence cites for that runtime is recorded from the tool itself at install time rather than read out of package metadata, because a lock file that does not pin a runtime cannot supply its version, and a tool string that cites a declaration is not a measurement.
3. The egress allowlist rule is unchanged. It governs the pipeline's own runtime egress, not the setup step that installs a build toolchain, and the record says so, so that "no network at run time" and "installed from the network at setup" do not read as a contradiction.
4. Anything that varies between machines and changes a measurement, fonts being the obvious one, is pinned or declared with the measurement it affects.

## Receipts

1. The M3 scope receipt stays pinned to the source it was generated on, `37026ce`, because it asserts that all 95 ordinary gates are placeholders and an M4 tree makes that false. It is not regenerated.
2. From M4 the receipt counts implemented and placeholder gates separately, and each count carries a test. The test fails if a gate is implemented while still labelled placeholder, and it fails if a gate is labelled implemented while its catalogue command is still the placeholder string. A split that nothing checks is a label, not a count.
3. Appendix C, the checklist, and Appendix D, the known-mistakes list, are committed as M4 artifacts with their source line range and hash, not carried only as bundle attachments. A prompt that cites an appendix which exists only in a message thread is not reproducible.

## Plan assembly and run modes

A gate plan built by whoever calls the runner is hand assembly, even when the caller reads the store faithfully. The cross-cutting rule that evidence be regenerated rather than assembled by hand is not satisfied by a test that holds the artifact bytes in its own hand, and until production plan assembly exists no row's evidence meets it.

1. A production path assembles the plan for a stage from the store: the stage's own artifacts, and the predecessor stage's approved artifacts, with an approval check so an unapproved predecessor cannot be read. The read is scoped to the project and the stage, so a plan cannot draw an artifact from another project, and a test proves a cross-project read is refused.
2. The live tests use that same path rather than building plans themselves, which is what makes a row's evidence evidence about the pipeline instead of about a harness.
3. A plant is injected through a declared override that names the file it replaces. The evidence records, per run, whether it ran on the production path or with an override, and which file the override replaced. A run with no override is the production path.
4. Every row carries at least one run with no override, the clean control through the real pipeline, in addition to its plant run. A row proven only by overridden runs has shown that a gate fires, not that a stage can be gated.
5. The plan records which artifact versions it fed the gates, so a reader can see which bytes were judged rather than inferring it from what was on disk.

## The pack

1. The pack cites one run, on one head, in which every row's live test executes, with the artifacts attached. A pack stitched from rows proven in different places at different heads is assembled by hand in the sense the cross-cutting rule forbids, however honest each row is.
2. There is no third column. A row whose live test has not executed is not in the pack; the pack waits, or the row is reported as not claimable. A caveat beside an unproven row is the same shape as a pass that could be empty.
3. Where a row depends on a toolchain that is not installed yet, the pack waits for the run in which it is, which means the four rendered gates land before the pack rather than after it.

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

## Rulings on the questions earlier versions raised

1. The 80 percent figure stays a measurement, not a pass mark. Line 1251 says the target to start with is at least 80 percent passing G1 within the inner repair budget, with a written failure analysis for every miss, and to tune the target as you learn. So M4-SAMPLE-BATCH measures and records the rate and the per-request records, and a target change is allowed only with a date, a reason and a record. It is not hardened into a pass mark.
2. The gate catalogue identifiers replace the plan's prose class names in the two seeded-defect rows, on the condition that the mapping from each planted defect to the component that must catch it is stated in the row, which it now is. Where a plant could trip two components, the plant is the problem and does not count until it trips exactly one.
3. Contradictory stories is settled against G1-11, the critic report, with the conditions stated in M4-G1-RULES. It is the one case where the plan has no dedicated linter, and the honest answer is the component the plan does provide for semantic checks rather than a rule invented to fill the gap.

## Appendix A, read

Appendix A is lines 1354 to 1477 of the plan, 124 lines, 5,134 bytes, SHA-256 3190f244a36797245c7eae1d1aba1d7dd82c30a50ae855ef20b955b93d2f8ce6. It holds four skeletons: A.1 the author prompt, A.2 the critic prompt on a different model family, A.3 the repair brief, and A.4 the requirements intake questionnaire. The rows above cite the fields each skeleton must carry, so a reader can check a prompt artifact against the plan without opening the plan.

What M4 requires of Appendix C and D, and what it does not. Both are committed as M4 artifacts in the tree with their source line range and hash, as Receipts item 3 says, because a prompt that cites an appendix living only in a message thread is not reproducible. Appendix C, the checklist, is lines 3244 to 3459 of the plan, 216 lines, 9,513 bytes, SHA-256 46e8d75dae6c77cf500e5ae14cac329741c29f99490d6252b2f775913f95183a. Appendix D, the known-mistakes list, is lines 3460 to 3496, 37 lines, 4,274 bytes, SHA-256 a9958657c3a220dba3114c05016b967c0fe18c86b25e9e99318a7442d4eaa831.

No row is defined on their content, and that stays true. The rows judge the prompts, the gates and the evidence, not whether the known-mistakes list is well chosen. But their absence would make every prompt artifact untestable, since a checklist that does not exist cannot be filled and a known-mistakes list that does not exist cannot be checked against. So their presence in the tree is a condition of M4-PROMPT-BINDING being claimable, recorded there rather than as a row of its own.
