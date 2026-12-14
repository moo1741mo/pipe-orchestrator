# M4 build plan, gate by gate

Written against `docs/m4/01-gate-definitions.md` (reviewer v1.2, 18,690 bytes, SHA-256
`0e21b011a5f835a73b5c4579102c5d12f57229f196bcdb27e9e456601dae9d67`, committed verbatim) and
`docs/reference/pipeline-build-plan.txt` at `37026ce0261075b69f9200e168ea4b6b8a7258e5`, blob
`555708112f63`, 4,050 lines. Plan coordinates used here are the raw-bytes ones: M4 at 1245-1261,
the two rules from M4 onward at 1166, section 4.4 at 995, 4.5 at 1017, 4.6 at 1035, Appendix A at
1354-1477, Appendix B at 1478, Appendix C at 3244-3459, Appendix D at 3460-3496.

No code is written against this plan until the parent approves it.

## 1. What exists today, measured

Every line below is a fact from the tree at `6151122`, not a summary of one.

| Claim | Evidence |
| --- | --- |
| All 20 G1/G2 gate definitions are seeded with a placeholder command `pipe-gate <ID> --stage <stage>` and parser `json` | `src/pipe/registry.py:162`, `:167-183` |
| No `pipe-gate` executable exists anywhere; the placeholder is a string, so a live G1/G2 run is impossible by construction | `rg pipe-gate` finds only the seed, the scope receipt and fixture raw text |
| A live gate plan refuses any command whose argv[0] is not under `/usr/bin/`, and refuses a command that differs from the pinned `gate_def.command` | `src/pipe/live_gates.py:54-100` |
| `gate_def` is immutable on `(id, version)`; giving a gate a real command is a new version with a recorded reason | `src/pipe/registry.py:167-183`, `migrations/0001_init.up.sql:171-182` |
| M3's scope receipt refuses to build if any catalog gate has lost its ordinary placeholder, so implementing G1/G2 changes what that receipt can produce | `src/pipe/pack_gates.py:126-142` |
| Gate results are already immutable, fingerprinted and pinned to a source tree hash and an attempt | `src/pipe/gates.py:30-130`, `src/pipe/gate_execution.py:16-60` |
| The sandbox runs only preinstalled tools, in a fresh network/PID/mount namespace, with per-process limits defaulting to 2 CPU-seconds, 4 wall-seconds, 128 MB address space, 256 KB output | `src/pipe/gate_sandbox.py:17-22`, `:35-52` |
| Parsers accept `json`, `sarif` and `junit`; a JSON finding needs `rule_id`, `location`, `message`, `severity` | `src/pipe/gate_parsers.py:56-61`, `:116-131` |
| Runtime dependency is `psycopg` only; dev adds pytest, mypy, ruff, pgserver, PyYAML. There is no JSON-Schema library, no node, no axe, no Playwright, no html-validate | `requirements.txt`, `requirements-dev.txt`, `rg playwright\|axe-core\|html-validate` over src/tests/fixtures |
| `waitlist_request` exists as a table and nothing in `src/` writes it | `migrations/0001_init.up.sql:59-65`; `rg waitlist_request src/` is empty |
| `create_project` already refuses a pack that is not `available` and a pair that is not certified, naming the pack and its status | `src/pipe/projects.py:38-44` |
| Author, critic and repair prompts exist as Python constants, not as versioned artifacts, and there is no A.4 intake questionnaire at all | `src/pipe/prompt.py:20`, `:59`, `:288`; no questionnaire text in the tree |
| `attempt.prompt_hash` is `NOT NULL` and holds a hash of the rendered prompt text, not of a file in the tree | `migrations/0001_init.up.sql:116`, `src/pipe/attempts.py:85-91` |
| The critic-family control already exists as a database trigger, and the stub models are in two distinct families | `migrations/0001_init.up.sql:358-385`; `fixtures/registry.json` models `stub-author-v1` / `stub-critic-v1` |
| The requirements stub PRD has 9 sections: project, stack, roles, stories, entities, nfrs, non_goals, assumptions, open_questions. It has no permissions matrix, no risk list and no feasibility decisions inside the PRD (feasibility lives in a sibling file) | `fixtures/stubs/requirements/files/prd.json`, 2,185 bytes; `fixtures/stubs/requirements/files/feasibility.json` |
| The design stub produces a sitemap only: 615 bytes, no screens, no HTML, no states, no screenshots | `fixtures/stubs/design/files/sitemap.json`; `fixtures/stubs/design/output.json` |
| The seeded-defect suite is 17 canned rows whose gate output is fixture text beginning `$ pipe-gate ...` | `fixtures/m1_defects.json`; `fixtures/stubs/scenarios.json` |
| CI has three jobs, canary, gates and fast-gates; none is path-filtered on prompts, pins, gates, packs or skeletons | `.github/workflows/ci.yml:29`, `:172`, `:367` |
| The sample-request fixture holds 23 rows, not 20; four are waitlist, and only two of those name coming-soon packs | `fixtures/sample_requests.json`; `docs/00-m0-decisions/06-sample-requests.md` |

Two facts that resolve questions v1.2 left open:

- The catalogue identifier for the critic-report component is `G1-11`, name "Critic pass", rule
  "Structured critic report; any blocker-severity item blocks" (`fixtures/catalog.json`). The
  reviewer's ruling stands unchanged and only needed this confirmation.
- Appendix C and Appendix D both exist: C is lines 3244-3459 (216 lines, 9,513 bytes, SHA-256
  `46e8d75dae6c77cf500e5ae14cac329741c29f99490d6252b2f775913f95183a`), D is lines 3460-3496
  (37 lines, 4,274 bytes, SHA-256 `a9958657c3a220dba3114c05016b967c0fe18c86b25e9e99318a7442d4eaa831`),
  each starting at its own heading and ending where the next appendix begins. Both are extracted and
  attached for the bundle as referenced material.

## 2. The one structural change every gate row depends on

A gate stops being a placeholder when three things are true together: a producer exists, the
`gate_def` row carries its command at a new version, and the live plan can launch it. The shape that
keeps the producer's own bytes inside the evidence is the M3 one: the producer is a file in the
plan's `files`, materialised read-only at `/work/...`, launched as
`/usr/bin/python3 -I -B /work/<path>`, and the plan receipt hashes every file it ships
(`src/pipe/live_gates.py:88-100`). A producer's stdout is a JSON object
`{"findings": [{rule_id, location, message, severity}]}`; empty findings with exit 0 is a pass, any
finding is a fail, and any exit code that is not a declared diagnosis code is `error`, never `fail`
(`src/pipe/gate_execution.py:34-50`).

Consequences I will carry through every gate below:

1. Each implemented gate gets a new `gate_def` version with a reason recorded in
   `fixtures/catalog.json`, because the definition is immutable.
2. Each producer is hashed in the plan, so the evidence names the exact bytes that judged the
   artifact.
3. Each refusal must name the component, the location and, where the rule is measurable, the
   measurement. A bare "failed" does not satisfy any row.
4. Each gate ships with a plant that trips it and a clean artifact that does not. Where a plant
   could trip two components, the plant is rewritten until exactly one fires.
5. M3's scope receipt cannot be regenerated on an M4 tree while it asserts that all 95 ordinary
   gates are placeholders. The M3 receipt stays valid for the source it was generated on
   (`37026ce`); on an M4 tree the receipt must count implemented and placeholder gates separately.
   That is a change to `src/pipe/pack_gates.py` and its test, and it touches an M3 artifact, so it
   is listed here for approval rather than done quietly.

## 3. G1, gate by gate

Input for all of G1 is the stage-1 artifact set: `prd.json`, `feasibility.json`, the critic report.
Every producer is stdlib Python, because there is no JSON-Schema library in the image and the
sandbox has no network.

| Gate | Computes | Refusal names | Plant that trips it (exactly one component) | Clean control |
| --- | --- | --- | --- | --- |
| G1-01 PRD schema | Validates `prd.json` against a committed schema whose stack enum is generated from the pack registry | the missing or wrong field path plus its section | a PRD with `roles` removed | the stub PRD as it stands |
| G1-02 Testable criteria | every story has at least one Given/When/Then criterion | story id, criterion index | story with a criterion reading "works correctly" | stub stories |
| G1-03 Vague-word lint | the catalogue's banned list, unquantified | term, location | an acceptance criterion containing "user-friendly" with no number | stub stories |
| G1-04 Numeric NFRs | each named NFR carries a number or a named standard | NFR key | an NFR that states a latency requirement with no number and no banned vague word, so G1-03 stays clean | stub NFRs |
| G1-05 Open questions closed | no open question survives; every assumption has an owner and a confirm-by date | question id | `open_questions` entry with an empty answer | stub assumptions |
| G1-06 Role coverage | every story's role is in the matrix, every matrix role has a story, every role has a permission per entity | role name, entity | a story naming `support` while the matrix has no `support` row and the schema is still valid | stub roles |
| G1-07 Data inventory | every entity has a PII class and a retention rule | entity name | entity with `pii_class` absent | stub entities |
| G1-08 REQ-STACK | the chosen pair is in `pack_pair` and both packs are `available` | pair and the offending pack with its status | a PRD naming `frontend-vue` + `backend-php` | `frontend-react` + `backend-node` |
| G1-09 Feasibility decisions | every flag has accept, scope out or reject | flag id | flag with no decision | stub feasibility file |
| G1-10 Standard requirements | auth, audit trail, deletion and export, error handling, notifications each present as a story or an explicit non-goal | the missing requirement | `non_goals` with deletion removed and no deletion story | stub PRD |
| G1-11 Critic pass | the critic report's structured defects; any blocker blocks, and for the contradiction case the refusal names both story ids | defect id, severity, both story ids | a critic report carrying one blocker naming S1 and S3 | a clean report with the empty-list-plus-checks-ran line |

What M4 cannot prove about G1-11, stated now rather than at review: no provider call is allowed
(entry condition 5), so the critic runs on the stub model. The gate's refusal is real code over a
real report shape, but whether a model finds a semantic contradiction is not measurable in M4. The
plant therefore proves the gate refuses a blocker and names both ids; it does not prove a model
finds one. If the reviewer wants that distinction drawn differently in the row, this is the place to
say so.

## 4. G2, gate by gate, and the one decision that blocks four of them

The design stage today has no mockups at all: the stub emits a 615-byte sitemap and nothing else. So
M4-DESIGN-SYSTEM is not a gate task first, it is a content task: a token file, a component set with
states, a screen manifest, and rendered screens for the golden project. G2 is then run over that.

| Gate | Computes | Needs a browser | Refusal names | Plant | Clean control |
| --- | --- | --- | --- | --- | --- |
| G2-01 Accessibility scan | axe-core over every mockup in every state; serious and critical block | yes | rule id, selector, impact | a screen with a control that has no accessible name | clean screens |
| G2-02 Token lint | no hard-coded colour, font size or spacing outside the tokens | no | file, line, the literal | one `#1a73e8` literal in a screen | clean screens |
| G2-03 Contrast | every text/background token pair meets WCAG AA, ratio printed next to the threshold | no | pair, measured ratio, threshold | a pair at 3.1:1 | tokens as designed |
| G2-04 Responsive | screenshots at 360, 768 and 1280 px; no horizontal overflow, no clipped text | yes | viewport, element, measured width | a fixed 420 px card | clean screens |
| G2-05 Keyboard | scripted tab-through reaches every interactive element, visible focus, no trap | yes | element, tab index, where focus got stuck | a modal that swallows Tab | clean screens |
| G2-06 Touch targets | interactive targets meet the WCAG 2.2 minimum | yes | element, measured size | a 20 px icon button | clean screens |
| G2-07 State manifest | every screen declares and renders empty, loading, error, success, forbidden where applicable | no | screen, missing state | a screen with no error state | clean screens |
| G2-08 Traceability | every requirement maps to a screen and every screen to a requirement | no | requirement id or screen id | a screen mapped to nothing | clean screens |
| G2-09 HTML hygiene | html-validate passes, no external network references, no placeholder text | no (parser only) | file, rule, line | a `<script src="https://...">` | clean screens |

Four gates, G2-01, G2-04, G2-05 and G2-06, need a real rendering engine. There is none in the image,
the sandbox has no network, and the default limits are 2 CPU-seconds, 4 wall-seconds and 128 MB,
which no browser launch fits. Three options, and this is a decision for the reviewer rather than
mine:

- **A, preferred.** Pin a toolchain (node, chromium, axe-core, html-validate) at exact versions,
  install it in the CI setup step where the network exists, make it reachable at `/usr/bin/`, and
  give the four gates their own recorded `Limits` (a browser run needs seconds and hundreds of MB,
  not 4 and 128). The producer stays a hashed Python driver; `tool_version` names the exact
  toolchain versions, so the evidence says which engine judged the screens.
- **B.** Implement static equivalents in Python and re-version the four gate definitions with rule
  text that says what they actually do. This changes the plan's own words ("axe-core",
  "Playwright screenshots"), so it needs the reviewer's explicit sign-off, and it is weaker evidence
  for overflow and keyboard traps than a rendered check.
- **C.** Build the five static gates now and report G2-01, G2-04, G2-05 and G2-06 as blocked. Then
  the clean-mockup control cannot pass, so M4-G2-RULES is not claimable and M4 stops short of its
  own DoD.

Until this is settled I can build G2-02, G2-03, G2-07, G2-08 and G2-09 and the design-system
content, and I will not write a stand-in for axe or Playwright and call it either name.

## 5. The other seven rows

- **M4-INTAKE.** A.4's questions become a versioned questionnaire artifact. The stack question is
  generated from the registry: `available` and certified pairs selectable, `coming_soon` packs
  present and `disabled`. A submission naming a disabled pack writes `waitlist_request` with the
  request text, the pack, the kind, the timestamp and the A.4 answers, and never creates a project
  or a stage row, so the "no PRD version exists" half of the row is answered from the artifact store
  rather than a log line. Two planted requests: sample rows 12 and 13, which are the only two that
  name coming-soon packs (`frontend-vue` + `backend-php`, `frontend-angular`). Row 14 names packs
  that do not exist and row 23 is an uncertified pair, so they exercise different refusals and are
  not the row's two plants.
- **M4-PRD-SCHEMA.** The schema is a committed JSON file; the stack enum is generated by a script
  from `fixtures/registry.json` and the generator is tested by regenerating and comparing bytes. The
  required list is the reviewer's nine sections, which means the stub PRD must grow a permissions
  matrix, a risk list and feasibility decisions to be a valid clean control.
- **M4-PROMPT-BINDING.** Four prompt artifacts in the tree (A.1, A.2, A.3, A.4), each with an id and
  a hash; the rendered prompt records those ids and hashes on the attempt, and the recorded hash
  must equal the file's hash, which today it does not because the hash covers rendered text. The
  critic family control already exists in the database and the stub families differ, so the A.2
  control is checkable without a provider. The clean-critic control is the empty list plus the line
  naming the checks run.
- **M4-DESIGN-SYSTEM.** Tokens with a computed contrast matrix (computation, not a table), a
  component set whose declared states are checked against the rendered component, and the golden
  project's screens. This is the largest content item in M4.
- **M4-SAMPLE-BATCH.** 23 requests exist with expected outcomes; the plan says 20. Open question 1
  below. Each request runs stage 1 through the stub author and critic, real gate producers judge
  the candidates, repairs run up to the catalogue's `max_inner_repairs` of 3, and each request gets a
  record of attempts used, final G1 output, verdict and count, plus a written analysis for every
  miss. The rate will be labelled as a mechanism measurement on stub-authored candidates, not a
  model-quality measurement, because entry condition 5 forbids a provider call.
- **M4-BUNDLE-REHEARSAL.** Bundles come from the existing renderer (`src/pipe/bundles.py`), carrying
  raw gate output first, artifact versions with hashes, three-viewport screenshots for design, and
  the asks section. First three: requirements for the golden project, design for the golden project,
  and requirements for a second request. The reviewer's verdicts and every format change are
  recorded with the date they took effect.
- **M4-REGRESSION.** A script computes the changed paths against the certified parent, classifies
  any touch of prompts, model pins, gates, packs or skeletons, and refuses acceptance unless both
  suite evidence files exist and name the same source tree hash. A CI job runs both suites on
  changes to those paths. The mechanism is proved by planting a missing suite and a stale-source
  suite and watching both be refused.

## 6. Order of work

1. Design-system content and the token/contrast computation, because G2 needs something to judge.
2. G1 producers with plants and controls, one gate at a time, each with its new `gate_def` version.
3. The five static G2 producers, then the four browser gates once section 4 is settled.
4. Intake questionnaire and waitlist capture.
5. PRD schema plus generator, and the stub PRD extended to satisfy it.
6. Prompt artifacts and attempt binding.
7. Sample batch, bundle rehearsal, regression mechanism.
8. The nine-row evidence pack for the reviewer, regenerated by a named job on one source.

## 7. Questions that need an answer before the affected work starts

1. **20 or 23.** The plan's M0 line 1186 asks for 20 sample requests; the repository holds 23 with
   expected outcomes (`docs/00-m0-decisions/06-sample-requests.md`). Which is the batch M4-SAMPLE-BATCH
   records, 23 as they exist, or a named 20-row subset? My recommendation is all 23, with the row's
   count reported as 23 and the plan's 20 noted as a floor, because dropping three would discard
   planted outcomes that already exist.
2. **The browser toolchain**, section 4, options A, B or C. Four G2 gates depend on it and the
   clean-mockup control cannot pass without it.
3. **M3's scope receipt**, section 2 item 5: implementing G1/G2 changes what `pack_gates.scope_receipt`
   can produce on an M4 tree. My recommendation is to keep the M3 receipt pinned to `37026ce` and to
   split the receipt into implemented and placeholder counts from M4 on, with a test for each.
4. **Appendix C and D** are extracted and attached as referenced material for the bundle, per v1.2's
   note. If the reviewer wants them inside the repository as M4 artifacts rather than bundle
   attachments, say so and I will commit them the way Appendix A was handled.

## 8. What this plan will not do

No push, no rerun, no certification claim without the parent's approval. No gate weakened to reach a
pass, and no plant rewritten to fit a gate. No claim of equivalence or unreachability without a
written reason a reader can check. No prompt, pin, gate, pack or skeleton change lands without both
the sample-request suite and the seeded-defect suite running on the same source.

## G1-01 evidence, as built

- Producer: `gates/g1_01_prd_schema.py`, run as `/usr/bin/python3 -I -B /work/gates/g1_01_prd_schema.py --prd /work/prd.json --schema /work/schemas/prd.schema.json`.
- Declared schema keywords, and the only ones it accepts: `$schema`, `additionalProperties`, `enum`, `items`, `minItems`, `minProperties`, `properties`, `required`, `title`, `type`. `check_schema` walks the whole schema before any instance is validated and refuses a schema containing any other keyword, naming the keyword and the declared set, so an unsupported keyword in a branch the instance never reaches cannot pass unexercised.
- Malformed input: not valid JSON is an `error`, not a `fail` and never a `pass`. The producer prints nothing to stdout, writes the parser's message with line and column to stderr, and exits 65, which is outside every declared diagnosis set.
- Clean control: `fixtures/m4/plants/clean/prd.json` is byte-identical to the stage-1 artifact `fixtures/stubs/requirements/files/prd.json`, so a green G1-01 is a statement about stage output rather than about a bespoke fixture.
- Plant: `fixtures/m4/plants/g1_01_missing_section/prd.json` is that artifact with exactly one section removed, `risks`, generated by `scripts/make_m4_plants.py`. The refusal is one finding, `rule_id` G1-01, severity blocker, location `prd.json#/risks`, message naming the missing required section.
- The plant was `roles` until G1-06 existed, and then it tripped two components: a PRD with no roles section has no role coverage either. The plant moved to `risks`, which the schema requires and no gate reads, so the row's planted negative is again exactly one component. The gate did not move: G1-06 firing on a missing roles section is the coverage rule doing its job.
- Feasibility has one home: the PRD embeds it, and `fixtures/stubs/requirements/files/feasibility.json` is generated from it by `scripts/gen_feasibility_view.py`, with a test that regeneration is byte-identical.

## G1-02 evidence, as built

- Producer: `gates/g1_02_testable_criteria.py`, run as `/usr/bin/python3 -I -B /work/gates/g1_02_testable_criteria.py --prd /work/prd.json`.
- Rule: every story must carry at least one criterion matching `given … when … then`, checked case-insensitively in that order. A story with no criteria, or with criteria none of which has that shape, fails; the refusal names the story id, the location `prd.json#/stories/<i>/criteria` and what a usable criterion needs.
- Plant: `fixtures/m4/plants/g1_02_untestable_criterion/prd.json`, derived from the control by one replacement, S1's criteria set to `["Works correctly."]`, by `scripts/make_m4_plants.py`. It trips G1-02 only: G1-01 passes on it because the section is present and well typed.
- Control: `fixtures/m4/plants/clean/prd.json`, byte-identical to the stage-1 artifact.

## Two exit numbers, and why they differ

Each capture in `docs/m4/evidence/` records the producer's own process exit code and its exact stdout.
The recorded `gate_result` is a different layer, and the two numbers are not meant to match:

| Run | Producer exit | stdout | Recorded status | Recorded exit_code | blocking_failures |
| --- | --- | --- | --- | --- | --- |
| G1-01 clean | 0 | `{\n  "findings": []\n}\n`, exactly 21 bytes | pass | 0 | none |
| G1-01 plant | 0 | 196 bytes, one finding at `prd.json#/roles` | fail | 1 | `['G1-01']` |
| G1-02 plant | 0 | 269 bytes, one finding at `prd.json#/stories/0/criteria` | fail | 1 | `['G1-02']` |
| G1-01 malformed | 65 | empty | error | 65 | none, and no finding |

The rule that connects them is `src/pipe/gate_execution.py:34-50`: findings with a clean process exit
is `fail`, and the recorded code is `native or 1`, so a producer exit of 0 becomes a recorded 1; a
process exit outside the declared diagnosis codes is `error`, never `fail`; and a clean exit with no
findings is `pass`. So the producer's exit code says whether the tool ran, and the recorded status
says what the gate decided.

## G1-03 evidence, as built

- Producer: `gates/g1_03_vague_words.py`, run as `/usr/bin/python3 -I -B /work/gates/g1_03_vague_words.py --prd /work/prd.json`.
- Rule: the catalogue's own thirteen terms, matched on word boundaries. A term is unquantified when no digit appears in the same string; the same term beside a number is left alone, because the rule is about vagueness rather than about the word. This is a lexical rule and the evidence says so rather than implying semantic judgement.
- Plant: `fixtures/m4/plants/g1_03_vague_criterion/prd.json`, derived from the control by one replacement, S2's criteria set to a Given/When/Then sentence containing `user-friendly` and no digit anywhere. It trips G1-03 only: G1-02 passes because the sentence keeps the Given/When/Then shape, G1-01 passes because the section is present and well typed, and G1-04 cannot fire because there is no number for it to judge.
- Refusal: one finding, `rule_id` G1-03, location `prd.json#/stories/1/criteria/0`, message naming the term and quoting the string. Recorded status fail, recorded exit_code 1, `blocking_failures ['G1-03']`, and `review.record_review` refuses with "blocking gates did not pass".

## G1-04 evidence, as built

- Producer: `gates/g1_04_numeric_nfrs.py`, run as `/usr/bin/python3 -I -B /work/gates/g1_04_numeric_nfrs.py --prd /work/prd.json`.
- Rule: the seven NFRs the catalogue names must each be present and carry a number or name a standard. A named standard counts even when the number is inside its name (WCAG 2.2 AA), so the check reads for digits and for a standard's name.
- Plant: `fixtures/m4/plants/g1_04_vague_nfr/prd.json`, the control with `nfrs.p95_latency_ms` set to `"responsive enough"`. It is vague but is not on G1-03's lexical list and carries no digit, so G1-04 is the only component that can fire. Refusal: one finding at `prd.json#/nfrs/p95_latency_ms`, recorded status fail, recorded exit_code 1, `blocking_failures ['G1-04']`, and `review.record_review` refuses.
- The control itself failed this gate on its first run: `nfrs.retention` read "see data inventory", which carries no number. The artifact was corrected rather than the gate, to "orders 7 years (tax), attachments 2 years, accounts life of contract", and the golden bundles were regenerated. A control that cannot pass a declared gate is a deficient artifact, not a gate to weaken.

## G1-05 evidence, as built

- Producer: `gates/g1_05_open_questions.py`, run as `/usr/bin/python3 -I -B /work/gates/g1_05_open_questions.py --prd /work/prd.json`.
- Rule: a question in `open_questions` must have a non-empty `answer`. An assumption may stand in for an answer only when it names an `owner` and a `confirm_by` date, because an assumption nobody owns and nobody has to confirm by a date is an unanswered question wearing an answer's clothes. The gate reads both fields rather than only `answer`, so it cannot be satisfied by moving the uncertainty one key to the right.
- Plant: `fixtures/m4/plants/g1_05_unresolved_question/prd.json`, the control with `open_questions` set to a single Q1 whose `answer` is the empty string. The object keeps every field the schema requires, so the file is well typed and G1-01 passes; it changes no story, criterion, NFR or vague word, so G1-02, G1-03 and G1-04 cannot fire. Refusal: one finding, `rule_id` G1-05, location `prd.json#/open_questions/0/answer`, message naming Q1, recorded status fail, recorded exit_code 1, `blocking_failures ['G1-05']`, and `review.record_review` refuses with "blocking gates did not pass".
- The control itself failed this gate on its first run, and the record is worth keeping: the control's assumption carried `"owner": "product"` and no `confirm_by`, so G1-05 refused it as an assumption nobody had to confirm by any date. The artifact was corrected, not the gate: `confirm_by` is now `2026-12-20` in `fixtures/stubs/requirements/files/prd.json`, `fixtures/stubs/requirements/files/feasibility.json` was regenerated from it by `scripts/gen_feasibility_view.py`, and the golden bundles were regenerated. A control that needed correcting is better evidence than one that never did, because it shows the gate was exercised on a real defect before it was trusted.
- The catalogue now declares five implemented requirements gates, printed from one command rather than recalled: `python3 -c "import json; c=json.load(open('fixtures/catalog.json')); ..."` returns `['G1-01', 'G1-02', 'G1-03', 'G1-04', 'G1-05']`. The earlier live tests read that set from the catalogue through `stage_gates.declared_gates('requirements')` instead of restating it, so a newly declared gate cannot be silently missing from a suite that claims to cover every declared gate.

## G1-06 evidence, as built

- Producer: `gates/g1_06_role_coverage.py`, run as `/usr/bin/python3 -I -B /work/gates/g1_06_role_coverage.py --prd /work/prd.json`.
- Rule, the definition's three clauses checked as three separate refusals: a story whose `role` is not a name in `roles`; a role in `roles` that no story mentions; and a (role, entity) pair with no `permissions` row granting at least one action. A permissions row with an empty `actions` list counts as no row, because a row that grants nothing is silence with a row's shape. Each refusal names the role, the entity or the story it is about.
- What the gate reads, stated because the row is judged against it: `roles[].name`, `stories[].role`, `entities[].name` and the `permissions` matrix. It does not cross-check `roles[].permissions` against the matrix; that is a consistency question between two sections, not a coverage one, and the row's rule is coverage.
- Plant: `fixtures/m4/plants/g1_06_unknown_role/prd.json`, the control with one story appended (S3, role `support`), by `scripts/make_m4_plants.py`. Nothing else changes: the roles section, the entities, the matrix and the other gates' inputs are the control's. Refusal: one finding, `rule_id` G1-06, location `prd.json#/stories/2/role`, message naming `support` and the roles the matrix does have, recorded status fail, recorded exit_code 1, `blocking_failures ['G1-06']`, and `review.record_review` refuses with "blocking gates did not pass".
- The control failed this gate on its first run and the artifact was corrected, not the gate: the stub PRD's `permissions` matrix carried three rows for two roles and three entities, so five of the six (role, entity) pairs were silent. The matrix is now six rows, one per pair, and the goldens were regenerated from it. The old matrix also carried an `invoice` row for an entity that is not in `entities`; the gate does not treat that as a coverage gap, and the row above says so rather than leaving it implied.
- This plant also forced a correction in another row. The G1-01 plant removed `roles`, which G1-06 also refuses, so one plant tripped two components. The G1-01 plant moved to `risks`, a section the schema requires and no gate reads, and the G1-01 evidence section records why. The gate did not move.

## G1-07 evidence, as built

- Producer: `gates/g1_07_data_inventory.py`, run as `/usr/bin/python3 -I -B /work/gates/g1_07_data_inventory.py --prd /work/prd.json`.
- The plan row said the plant would be "entity with `pii_class` absent". The artifact has no `pii_class` field: the schema's entity carries `name`, `pii` and `retention`, and `pii` is a list. The row's rule is what the definition says - every entity has a PII class and a retention rule - and the field it reads is the one the artifact actually has. An empty `pii` list is a statement (this entity holds no personal data), so the check is that the list is present and every entry is a non-empty name; a blank `retention` is the absence of a rule and fails.
- Plant: `fixtures/m4/plants/g1_07_no_retention/prd.json`, the control with `entities[0].retention` set to the empty string. The field is still a string, so G1-01 passes, and the PII list is untouched, so the only component that can fire is G1-07. Refusal: one finding, `rule_id` G1-07, location `prd.json#/entities/0/retention`, message naming `account`, recorded status fail, recorded exit_code 1, `blocking_failures ['G1-07']`, and `review.record_review` refuses.
- Removing `pii` outright was the first plant considered and it was rejected: the schema requires the field, so that plant would trip G1-01 as well, and a row whose plant trips two components proves neither.
- The control passed this gate on its first run. Nothing in the artifact had to be corrected, and the evidence says so rather than implying the gate was only ever seen failing.

## G1-08 evidence, as built

- Producer: `gates/g1_08_req_stack.py`, run as `/usr/bin/python3 -I -B /work/gates/g1_08_req_stack.py --prd /work/prd.json --registry /work/fixtures/registry.json`.
- The definition says this row applies "the same rule the intake uses", so the rule is read from the intake rather than written here: `src/pipe/projects.py:39-48` refuses a project when a pack is unknown, when its kind is not the side it is on, when its status is not `available`, and when the pair is not certified. The producer checks those four against `fixtures/registry.json`, because a gate runs in a sandbox with no database. The registry file reaches the sandbox the way the schema does for G1-01: `stage_gates.plan_for_stage` reads any `/work/<path>` argument from the repository and hashes it into the plan receipt.
- Plant: `fixtures/m4/plants/g1_08_unavailable_stack/prd.json`, the control with `stack` replaced by `frontend-vue` + `backend-php`. Both packs are in the registry as `coming_soon` and the pair is not in `pairs`, so the refusal is three findings, all `rule_id` G1-08: `prd.json#/stack/frontend`, `prd.json#/stack/backend` and `prd.json#/stack`, the last naming the uncertified pair. Recorded status fail, recorded exit_code 1, `blocking_failures ['G1-08']`, and `review.record_review` refuses.
- Three findings on one plant is the rule firing on each of its clauses, not three components: every finding carries the same `rule_id`, and the live test asserts that set equals `{'G1-08'}`.
- The control passed this gate on its first run: `frontend-react` + `backend-node` are both `available` and are the one certified pair in the registry fixture.

## G1-09 evidence, as built

- Producer: `gates/g1_09_feasibility_decisions.py`, run as `/usr/bin/python3 -I -B /work/gates/g1_09_feasibility_decisions.py --prd /work/prd.json`.
- Rule, both sides of it: a flag with a blank or missing `decision` fails, and a decision outside `accept`, `scope out` and `reject` fails. The second half is not padding: "pending" and "TBD" are what a missing decision looks like after someone fills the field to make a linter stop complaining, and a gate that only checked for a non-empty string would accept them. The comparison is on the whitespace-collapsed lower-case value, so "Scope Out" is the same decision as "scope out".
- The artifact keeps its flags in the PRD's own `feasibility` list, so this producer takes one input. The stub's `fixtures/stubs/requirements/files/feasibility.json` is a generated view of the same list (`scripts/gen_feasibility_view.py`), and it is not a second source to keep in step.
- Plant: `fixtures/m4/plants/g1_09_undecided_flag/prd.json`, the control with `feasibility[0].decision` set to the empty string. The field is present and still a string, so G1-01 passes, and no other declared gate reads `feasibility`, so G1-09 is the only component that can fire. Refusal: one finding, `rule_id` G1-09, location `prd.json#/feasibility/0/decision`, message naming flag F1 and the three allowed decisions, recorded status fail, recorded exit_code 1, `blocking_failures ['G1-09']`, and `review.record_review` refuses.
- The control passed this gate on its first run; all three flags in the stub PRD carry a decision, so nothing in the artifact had to be corrected. The evidence says so rather than implying the gate was only ever seen failing.

## G1-10 evidence, as built

- Producer: `gates/g1_10_standard_requirements.py`, run as `/usr/bin/python3 -I -B /work/gates/g1_10_standard_requirements.py --prd /work/prd.json`.
- Rule: each of auth, audit trail, deletion and export, error handling and notifications must be named in a story's text, a story's criteria, or a non-goal. The word list is in the producer's docstring rather than hidden in it: sign in / log in / authentication / authorization / password / single sign-on / session for auth, audit log / audit trail / audit / who changed for the audit trail, delete / deletion / erase / right to be forgotten and export / data portability for the paired requirement, error message / error handling / error state / validation error / typed error / a 4xx status for error handling, and notification / notify / email alert / push notification / reminder for notifications. Deletion and export is one requirement of the definition, so its two halves are checked separately and reported as one finding that names the missing half.
- This is a lexical check, and the evidence says what that costs: a well-written requirement using none of those words would be refused, and a non-goal that merely mentions a word is accepted. It proves the requirement is named somewhere a reader meets it, not that the story or non-goal is any good. That limit belongs in the row rather than being discovered at review, for the same reason G1-03 states its own.
- Plant: `fixtures/m4/plants/g1_10_no_deletion/prd.json`, the control with the one non-goal that names deletion and export dropped by `scripts/make_m4_plants.py` (a `drop` mutation, so the plant is derived from the control rather than restating it). Every other standard requirement keeps its coverage and no other declared gate reads `non_goals`, so G1-10 is the only component that can fire. Refusal: one finding, `rule_id` G1-10, location `prd.json#` (the document, because the defect is an absence rather than a bad value), message naming deletion and export, recorded status fail, recorded exit_code 1, `blocking_failures ['G1-10']`, and `review.record_review` refuses.
- The control failed this gate on its first run, and this is the fourth artifact correction in the milestone that a gate found rather than a plant. The stub PRD's three non-goals covered none of the five: no mention of auth, audit trail, deletion, export, error handling or notifications anywhere in the document. The artifact was corrected, not the gate: five non-goals were added, one per requirement, each stating the release-1 position in the product's own terms. The goldens were regenerated from it. A PRD that is silent about five standard requirements is exactly the artifact this row exists to catch, and it was the artifact the pipeline had been producing.

## G2-03 evidence, as built

- Producer: `gates/g2_03_contrast.py`, run as `/usr/bin/python3 -I -B /work/gates/g2_03_contrast.py --tokens /work/design/tokens.json --helper /work/scripts/contrast_matrix.py`. The helper is declared as a `/work/...` argument so the sandbox gets the one formula rather than a second copy of it, and `stage_gates.plan_for_stage` copies and hashes it into the plan receipt like any other repository file.
- Rule: every pair in the token file is measured with WCAG 2.2's relative-luminance formula and compared against the threshold its usage sets - 4.5:1 for body text, 3.0:1 for large text, 3.0:1 for non-text UI. A failing finding prints three numbers, the measured ratio, the threshold and the usage that set it: `secondary-on-base: text.secondary on surface.base measures 3.11:1 against a 4.50:1 threshold for body`. The row said "precomputed table"; v2 computes, and the catalogue's `version_reason` records that change.
- A clean run is not the word "pass". It prints the weakest passing pair with its ratio, so a green result is a number a reader can check: 15 pairs, weakest `muted-on-raised` at 5.25:1 against 4.50:1.
- Plant: `fixtures/m4/design/contrast_below/tokens.json`, the control tokens with `colors.text.secondary` set to `#929292`, derived by `scripts/make_m4_design_plants.py`. It is the only pair below threshold, it measures 3.11:1, and the live test asserts the finding carries both numbers.
- The live test runs the design stage through `runner.run_stage`, which means it approves the requirements stage first: the design stage refuses until its predecessor is approved, and the approval recorded there is labelled synthetic so it cannot be mistaken for a client approval. G2-03 is the only declared design gate today, so the "no other gate fired" assertion is stated as "exactly one row is not a pass, and it is G2-03" rather than as a vacuous set comparison; when the other static G2 producers land, that assertion becomes the real one.
- The control passed on its first run: every pair the component set uses meets its threshold as the tokens stand. Nothing in the artifact had to be corrected for this gate, and the evidence says so.

## G2-02 evidence, as built

- Producer: `gates/g2_02_token_lint.py`, run as `/usr/bin/python3 -I -B /work/gates/g2_02_token_lint.py --root /work/design`. `--root` names a directory, and `stage_gates.plan_for_stage` now copies a declared directory input whole, hashing each file into the plan receipt, so a gate that judges a tree of files names the directory once instead of listing every file and going stale when one is added.
- Rule: in any `.html` under the root, a colour literal (`#abc`, `#aabbcc`, `rgb(...)`, `hsl(...)`), an inline `style` attribute, or a numeric CSS property with a `px`/`rem`/`em` value in a style attribute or a `<style>` block is refused, naming the file, the line and the literal. The generated stylesheet needs no exemption clause: only `.html` is linted and the sheet is `.css`, so the exemption is structural rather than a rule someone has to remember.
- Plant: `fixtures/m4/design/token_literal/screens/orders-list.html`, the committed screen with one inserted `<style>` block carrying `#1a73e8`, derived by `scripts/make_m4_design_plants.py`. It produces exactly one finding, `orders-list.html#L10`, naming the literal, so the row's "one `#1a73e8` literal in a screen" is one defect and one finding rather than two findings from one insertion.
- Clean control: the committed screens and components carry class names only, because the stylesheet is generated from the tokens by `scripts/build_design_css.py` and its regeneration is asserted byte-identical. A pass here is a statement about how the tree is built, not about care taken at review.
- The live test approves the requirements stage first (the design stage refuses until its predecessor is approved), records that approval as synthetic in its evidence ref, and asserts that exactly one row is not a pass and it is G2-02.

## G2-07 evidence, as built

- Producer: `gates/g2_07_state_manifest.py`, run as `/usr/bin/python3 -I -B /work/gates/g2_07_state_manifest.py --screens /work/design/screens.json --root /work/design/screens`.
- Rule, in two parts. Declared equals rendered: every state a screen declares must appear in its render as `data-screen-state`, and every `data-screen-state` must be declared, so a declared state nobody rendered and a rendered state nobody declared are both findings. And the required states are required by a stated rule rather than by taste: `error` and `success` on every screen, because every screen can fail and every screen can succeed; `empty` and `loading` on a screen that renders a table, because a list surface with no empty state shows a blank page to a new account; `forbidden` on a screen whose manifest says `role_gated`, which is the screen admitting some roles cannot use it.
- The row says "where applicable", which read loosely is not checkable. The rule above is narrower and is stated in the producer's docstring, so a reader can see what "applicable" was taken to mean instead of inferring it from a green run.
- Plant: `fixtures/m4/design/screen_no_error/screens/orders-list.html`, the committed screen with its error section dropped and the manifest unchanged, derived by `scripts/make_m4_design_plants.py`. The plant ships the whole screens directory, so the only difference from the control is the named mutation. Refusal: one finding, `screens.json#/screens/0/states`, "screen orders-list declares 'error' and does not render it", recorded fail, `blocking_failures ['G2-07']`, and `review.record_review` refuses.
- Clean control: both screens declare exactly what they render, and `orders-list` carries `role_gated: true` in the manifest, which is what makes its `forbidden` state a requirement rather than an extra.

## G2-09 evidence, as built

- Producer: `gates/g2_09_html_hygiene.py`, run as `/usr/bin/python3 -I -B /work/gates/g2_09_html_hygiene.py --root /work/design/screens`.
- Rule, three checks on the files as written: no external reference (a `src`, `href`, `action`, `formaction` or `srcset` carrying a URL scheme or `//`), no placeholder text (`lorem ipsum`, `dolor sit amet`, `TODO`, `TBD`, `FIXME`, `xxx`), and balanced tags, with the line reported. The catalogue's v1 rule text named html-validate, which is not in this image; v2's `version_reason` says the producer is not a full HTML validator rather than borrowing the tool's name for a different check, and the docstring repeats it.
- Plant: `fixtures/m4/design/external_script/screens/orders-list.html`, the committed screen with one `<script src="https://cdn.example.com/widget.js">` inserted before `</main>`, derived by `scripts/make_m4_design_plants.py`. Refusal: one finding, `orders-list.html#L31`, naming the URL. This is the plant that proves the gate reads the file rather than a rendered page: the script is invisible in a screenshot and obvious in the bytes, so a gate that passed it would have to be looking at something else.
- One consequence worth recording, because it changed another row's plant. The G2-07 plant used to drop the whole `data-screen-state="error"` line, which left the section's closing tag behind: once G2-09 existed, that plant tripped two components. It now renames the attribute to `data-section="error"` instead, so the document still balances, G2-07 fires alone, and G2-09 has nothing to say about it. The plant moved rather than either gate.
- Clean control: both committed screens are self-contained, reference only `../app.css`, and carry no placeholder text, so the pass is a statement about the files in the tree.

## G2-08 evidence, as built

- Producer: `gates/g2_08_traceability.py`, run as `/usr/bin/python3 -I -B /work/gates/g2_08_traceability.py --screens /work/design/screens.json --prd /work/prd.json`.
- Rule, both directions: every screen's `requirements` list must be non-empty, every id in it must resolve to a story in the PRD, and every story id must appear in at least one screen. Either direction alone is satisfiable by doing nothing, which is why both are checked.
- The PRD reaches the gate as an artifact of the run rather than from a fixture path: the design stage does not carry the requirements stage's artifact, so the live tests and the capture cases supply `prd.json` explicitly, and the design-stage runs in the tests pass it in the artifact map. A real project would need the predecessor's approved artifact wired in the same way, and that is a wiring question for the design stage rather than for this gate.
- Plant: `fixtures/m4/design/screen_unmapped/screens.json`, the committed manifest with the create screen mapped to the list story as well, so S1 maps to no screen. One mutation, one finding, and the other direction stays satisfied: every screen still maps to a story that exists. Refusal: one finding, `screens.json#`, "story S1 maps to no screen: the design does not answer it".
- Status, stated rather than implied: the producer's clean and plant behaviour was checked by running it directly, and the captures were taken through the sandbox. The live test for this gate has **not** been run in this box, because the sandbox exhausted its user namespaces again mid-run (`bwrap: Creating new namespace failed: No space left on device`) and every sandboxed test fails for that reason rather than for its own. It is written and pushed, and CI is where it gets executed; until a green run exists, this row's dispatcher-level evidence is unproven and the pack must say so.
