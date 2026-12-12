# M2 execution plan: router, adapters, registry

Revision 9, 11 December 2026. Revision 9 records the owner's ruling on the activation allowlist.
The sentence "one entry in M2" was the stale artifact, not the allowlist: both recorded activations
stand, groq on record 11 and openrouter on record 14, and section 3 now states the rule, quotes the
message behind record 14 and says which provider the stage pins select. The two summary rows that
said "three built, one activated" say what is true instead. Nothing else changes.

Revision 8, 7 December 2026. Revision 8 records what the step 6 review ruled on: the P2 summarisation order is the ladder the code runs (R8-1), transport failures are classified at the routed-call boundary and nowhere else (R8-2), and the retry path and the repair budget are stated as the review required them (R8-3). Revision 7 is left exactly as delivered, because the bundle the reviewer hashed quotes its sha256 and that hash must keep naming the bytes it named. Nothing else changes.

Revision 7, 7 December 2026. Revision 7 records the reviewer's ruling on what a failed attempt means for a stage (R7-1) and one product decision on where provider credentials come from (R7-2). It changes no code, adds no migration, and leaves the accepted state machine exactly as it is.

Revision 6, 7 December 2026. Revision 6 records two divergences found in the step 6 review between the failure taxonomy this plan carries and the contract the reviewer holds, so the plan itself carries them rather than the code quietly following a contract the plan does not state: R6-1 adds capacity_unknown as a kind of its own, and R6-2 widens the repair budget from inside the attempt to the stage revision. Both come from the step 6 review. Nothing else changes.

Revision 5, 7 December 2026. Revision 5 adds the explicit split between step 5 and step 11 for the
routing decision, at the owner's direction, and changes nothing else: step 5 wires the decision into
the routed-call path and proves a refusal happens before any provider call; step 11 renders the
decision into the gate bundle, bound to the attempt and inside the bundle's integrity hash.
Revision 4 was 7 December 2026. Revision 3 resolved two of the three outstanding requirements and
needed two additions to the failure taxonomy; this revision makes those two additions, adds the
one implementation condition attached to the accepted activation provenance, and reworks nothing
else. Revision 2 had been the revision that folded in every change required against revision 1. Revision 2 had already
folded in every change required against revision 1, recorded the three-adapter interpretation and
recorded the free-quota measurement policy. Approval of the plan is not pre-approval of the
resulting code: each step's code is reviewed on its own evidence.

## 0. The required changes, and where each one now lives

| Required change | Where it is answered |
| --- | --- |
| 1. Explicit provider activation state; implemented, configured and activated kept distinct; tests that a dormant provider cannot be selected and that a provider with missing or stale terms cannot be activated; a non-null terms date is not sufficient | Section 3, and step 1 |
| 2. All three adapters kept; tests that the router depends only on the interface, that disabling one adapter does not break unrelated routing, that dormant adapters cannot open network calls, that no provider code leaks into orchestration, and that malformed or usage-less responses are handled safely | Section 3, and step 2 |
| 3. A stage cannot run unless its pinned model belongs to the activated provider and meets the capability and data-class restrictions; no automatic provider selection | Step 3 |
| 4. Terms table per provider with URL, date actually reviewed, allowed data classes, training and retention conditions, and quota and usage restrictions; only the selected provider may proceed to activation | Step 4 |
| 5. The token reconciliation tolerance is 5 percent on output tokens and 10 percent on input estimates, judged separately, with a hard failure for any call where the provider reports no usage at all. Both numbers are recorded in quota_tolerance with source proposal and the date the choice was made (2026-12-11), and each is replaced only by a measured value that names the run it came from. Estimated and reported tokens are kept separate; tests for under-reporting, over-reporting, an unjudged direction and missing usage | Step 5 |
| 6. Quota exhaustion across a day boundary preserves attempt identity, completed tasks, artifact integrity, retry state and the original tier and data class, and resumption duplicates no completed work | Step 6 |
| 7. Zero outbound connection attempts proven at the network layer; logs are not sufficient | Step 7 |
| 8. Explicit P0/P1 preservation tests when the total context exceeds budget; fail safely rather than truncate protected content | Step 8 |
| 9. A dormant provider cannot become an implicit fallback; every deviation is recorded in the attempt and the bundle | Step 9 |
| R5-1. Step 5 wires assert_runnable and record_decision into the real routed-call path, persists the decision against the exact attempt, and proves a refusal happens before transport construction or any provider call; step 11 renders that decision into the gate bundle, binds it to the attempt and includes it in the bundle's integrity hash | Steps 5 and 11 |
| R6-1. capacity_unknown is a failure kind of its own: a quota refusal with no known reset is held with no automatic retry, is never classified as an ambiguous timeout, and is distinct from the five plan rows. Found in the step 6 review, which asked for the distinction the plan did not carry | Section 4.1, step 6 |
| R6-2. The repair budget is two automatic repairs for the same stage revision, across its attempts and restarts, with the count persisted so a transport retry does not reset it and a new stage revision may. The plan previously bounded the two repairs inside the attempt; the step 6 review widened it | Section 4.1, step 6 |
| R7-1. A failed execution is evidence about an attempt, not a terminal decision about the stage. The author attempt fails with its error classification and the stage stays subject to its existing recovery, repair and escalation transitions; these failures do not independently move a stage to failed, and no failed edge is added to the state machine to fit imprecise wording. Exhaustion must not leave a stage stuck in repairing: the escalation decides the next legal state, and a round-four failure in the accepted outer loop ends in human_takeover rather than an invented fifth round. From the step 6 review | Section 4.1, step 6 |
| R7-2. Provider credentials are per client. A real client brings their own paid provider key, so the key source is per client and the activation gate verifies authorization against that client's credential rather than against one owner key. The owner-level decision that a provider may be used at all is a separate question from a client's authorization of their own key, quota accounting must not let one client's usage park another client's work, and the activation file may only ever name a reference to a credential and never hold one. From the owner, through the review, as a design constraint on the provider layer; not built in step 6 | Section 3.4, steps 3, 4, 5 and 11 |
| R8-1. The reduction ladder is drop P3, then summarise P2 within its budget, then drop P2, then refuse with ContextOverflow. This is a deliberate clarification recorded after the step 6 review, not an accidental deviation: the plan's earlier wording put summarising after dropping P2, an order in which the summarisation rung could never fire. P0 and P1 are never dropped, truncated or summarised; P2 summarisation has a defined budget; the record identifies what was kept, removed and summarised; the pack hash is taken over the actual serialized adapter input, so a full and a reduced input hash differently; and protected content that cannot fit is refused rather than damaged. The summarisation rung is tested through the ladder, not by calling a helper on its own | Section 4.1, steps 6 and 8 |
| R8-2. Transport failures are classified at the routed-call boundary and applied there exactly once. routed_call owns the attempt, the stage, the provider, the authorization decision, the transport and the result, so it is where a transport exception becomes a failures.Answer and is applied. Five constraints: only known transport and response failures are classified, so an unexpected programming error is never turned into a retryable provider failure; the original exception and its HTTP status are preserved in what is recorded; the answer is applied exactly once and the runner does not apply it again; the step 5 guarantees hold, so classification cannot route around internal authorization, decision recording or refusal before transport construction; and ambiguity is preserved, so a timeout is not turned into a retry by being caught there. The reviewer authorized modifying routed_call.py, and the step 5 transport-boundary regression tests run on the final tree | Steps 5, 6 and 11 |
| R8-3. The retry path is: an initial failure with retries remaining schedules a retry without parking the stage; a retry failure with retries remaining schedules the next one; the third retry exhausted moves the stage to waiting_provider. No provider switching, no retry before next_attempt_at, and the initial call plus three retries is four calls. The persisted retry count survives process termination between scheduling and resumption. The repair budget stays two automatic repairs per stage revision, persisted across attempts and restarts, and a transport retry never refreshes it | Section 4.1, step 6 |
| R9-1. An unrecognised 4xx is a failure kind of its own. A client error that is not 429 is recorded on the attempt with its status and the stage parks in waiting_provider with no automatic retry, instead of raising FailureRefused, which ends the run rather than recording a disposition. It is not ambiguous, because a refused request did not run, and it is not capacity, because there is no reset to wait for. Found while wiring a provider, where a 400 or a 422 took the stage down. Superseded by R9-3 on the 9 December review: one parked disposition for every 4xx was too coarse, because the 403 this project actually hit was a banned browser signature and not a credential | Section 4.1, step 6 |
| R9-2. A reasoning model's thinking is spent out of the completion budget the caller asks for, so the caller's wanted answer size is not the number to ask the provider for. For the gpt-oss family the request asks for the caller's budget plus the reasoning headroom, which is added to the answer the caller wanted rather than capping it; a model that does not reason is asked for exactly what the caller wanted, and the model choice is unchanged. Found while wiring a provider, where a 1024-token request came back truncated. The headroom started as a 3000-token assumption and is now the measured p95 of what calls reported, per model and per effort (R9-11) | Section 4.1, step 6 |
| R9-3. A 4xx is four different things and each gets its own policy. 413: shrink the request to the ceiling the provider measured and retry once, never blind, and never shrink twice. 429: honour Retry-After as the time the window reopens, and hold the reservation in both the minute and the day window. 401 and the 403 that carries Cloudflare code 1010: client identity, no retry, and the recorded reason names the header or credential at fault, because a banned browser signature is not a credential problem and mapping it to auth sends the next engineer to the vault for a key that is fine. Any other 4xx: recorded loudly with its status, no retry, and no fallback to another model, because the router never falls back. Named by the 9 December review of the provider work | Section 4.1, step 6 |
| R9-6. Requests are counted in their own windows. A provider's 429 names two resources: the per-minute request ceiling in the body's own sentence, and the day's request budget in x-ratelimit-limit-requests. Both are recorded against the provider and model, and a reservation holds one request in each window, so the refusal happens locally instead of costing a call to be told the same thing. A learned ceiling below what has already been counted is stored as what has been counted, which leaves the window at its limit without breaking the invariant that used plus reserved never exceeds it. The header is never read as the per-minute ceiling: it carries the day's 1000 while the body's ceiling is 30 | Section 4.1, step 6 |
| R9-7. The retry decision is a recorded value, not a sentence. Each answer carries a retry policy of scheduled or held, written on the stage and on the attempt, and the gate that admits a retry reads that column instead of searching the reason for a phrase, so a 401, a 403 with 1010, a 413 that named no ceiling and an unknown 4xx are all held without sharing any wording. A 413 that named a ceiling also gets its consumer: the next attempt is packed to what the ceiling leaves after the answer and the reasoning headroom, 6643 tokens of prompt room against a tokens-per-minute window of 8000 with a 1024-token answer at the measured headroom of 333 (this row first said 6876, which was the allowance before the retry's corrected ask was counted in the completion; 8000 - (1024 + 333) = 6643 is the current number). The 8000 is not a per-request payload cap: the refusal the provider returns is rate_limit_exceeded of type tokens, naming a tokens-per-minute window of 8000 against 10888 and 12103 requested, with retry-after 22 and x-ratelimit-limit-tokens 8000 in the headers. It behaves like a ceiling because a single request larger than the window can never pass, but the remedy for a refusal is to wait the retry-after and to key the measured window by model and by tier (the body says service_tier on_demand), not to shrink the prompt: a prompt shrunk to fit a window that refills in 22 seconds is a slower route to the same call. The window is per minute and refills; a reader who takes 8000 for a per-request cap would build a prompt that passes admission and then waits 22 seconds on every call. What is built in round 25, from that capture: a 413 whose body names a tokens-per-minute window is classified as capacity with error_class token_window_exhausted, not as a request size. The reason states the window and its budget, the size of the request that was refused, the service tier the budget belongs to, how long the window lasts (the retry-after it named, and the moment it reopens), and the remedy. A request at or under the budget was refused because the window was already spent, so it is sent again unchanged when the window reopens, with nothing shrunk. A request larger than the whole budget comes down to it as well, because no wait can make it fit; 10888 against 8000 is that case, and it is the one the capture records. The measurement is stored in provider_window, keyed by provider, model, service tier and window kind, with the budget, the request that was refused, the wait and the attempt that measured it, so the same model on another tier is a different window and neither stands in for the other. It is a control and not a record: the newest unexpired window for this provider, model and tier is what a truncation correction is admitted against, with the 413's per-request ceiling as the fallback, so a stage that has never been refused is not held for a number that is already in the table. The row has a lifetime and a way to be superseded. A window older than 30 days is not used to decide a wait, because a months-old number describes a limit that may no longer exist. A call the provider accepts whose tokens exceed the stored budget proves the budget is at least that large, so the row is superseded with basis accepted_call and the measurement date reset, at no cost and with no probe. A refusal for a request at or under the stored budget is the minute being spent by other traffic on the same account, not the budget having moved: the number stays and the contention is counted. The attempt keeps the wait it honoured and what came of it: pending while the retry is scheduled, accepted when the retry comes back with an answer, refused_again when the same window refuses it after the wait, which then holds with the measurement rather than waiting a third time on a guess. The shrink path is now only for a 413 that names a per-request number, which is a genuine payload refusal, and the reduced pack is recorded with its own hash What round 25 adds under the same row, on the owner's instruction of 2026-12-09 15:00: the completion a reasoning model is asked for has a floor of 1500 tokens, the bottom of the 1500-2000 practical floor the provider documents for gpt-oss, because below it the model spends the budget thinking and the answer never arrives whatever a headroom sample says. The floor is a source literal with a test that holds it. It was documentation when it was written and it is now measured: the capture in fixtures/adapters/groq-live-captures.json (completion_at_the_floor) asked for exactly 1500 on a stage-shaped prompt and the model finished on its own at 359 completion tokens with 155 of them reasoning, two thirds of the budget unspent, so 1500 is enough for this shape and the caveat that nobody had seen it work is retired. It expires when completed calls at a lower ask exist, and the lower ask then becomes the floor, measured rather than read. The cost of a call that completes is its prompt plus the completion tokens it actually spent, which the same capture puts at 359 against an ask of 1500; max_completion_tokens is the worst case for a call that gets cut, not the price of every call, and the free-tier arithmetic is read that way. The formula is prompt room = request budget - completion ask, where the ask is max(answer + headroom, 1500) for a model that reasons and the answer alone for one that does not. The worked example, held to the constants by a test: 8000 - 1500 = 6500 tokens of prompt for a 1024-token answer on a model that reasons, and 8000 - 1024 = 6976 for one that does not. It applies through budget.output_budget, so the prompt allowance and the admission test are computed from the floored ask and cannot leave it out: a 1024-token answer on gpt-oss now asks for 1500, which leaves 6500 tokens of prompt against a window of 8000 rather than the 6643 this row carried before the floor. A model that does not reason is never floored, and a completion cut with no reasoning count is corrected only when the model is declared not to reason: the branch is decided by the declared capability, never by the absence of the number, so a reasoning model that omits the count still holds and a non-reasoning model is never held. That branch is reachable on provider bytes: the qwen capture (non_reasoning_stop) returns 200 with usage present and completion_tokens_details absent entirely, and a message object of role and content only, no reasoning key at all, which is the shape the branch reads. Two claims, kept apart: the response shape is proved on provider bytes, the branch logic is proved on a constructed body, and neither stands in for the other. Censoring is a property of a truncated call and only of one: the 1500 capture shows the model reasons 155 and stops when the budget is large enough, so the lower-bound wording belongs to a cut call's count and to nothing else. The basis string for the non-reasoning case says the model does not reason and that this is not a sample of zero reasoning. | Section 4.1, step 6 |
| R9-8. A completion the provider says it stopped writing is its own class, not a malformed answer. The adapters read finish_reason, and length or MAX_TOKENS raises TruncatedCompletion before the body is parsed, so a cut answer is never evidence about the model's output format. It is not repaired, because a repair call is cut at the same budget, and the only thing that helps is a larger ask, which is measured rather than doubled (R9-11). This row first said the cut was held rather than repaired or retried; R9-12 supersedes that in one respect and gives a cut completion one computed retry when the corrected ask fits. The same cut body with a finished finish_reason is still a malformed answer with its repair, so the class comes from what the provider said, not from the text failing to parse | Section 4.1, step 6 |
| R9-9. A context window is a cap, not a target. The author and repair calls used to ask the provider for the window-derived maximum as their completion budget, which on a 32000-token window is a 24000-token completion request for a stage that writes one document, and which makes any provider ceiling below the window impossible to satisfy. The answer budget is now declared per stage in stage_def.answer_tokens and the window only limits the prompt; the request asks for the declared answer plus the reasoning headroom. Each stage declares its own value, 2048 for the authoring stages and 1024 for the checklist stages, as a first estimate to be replaced by measured completion tokens per stage, not a derived number. Free tier consequence, stated rather than solved: an 8000-token per-request ceiling covers prompt and completion together, so a stage can only produce modest output per call on that tier and whatever does not fit has to be produced across calls or wait for a paid tier; the prompt allowance is ceiling minus answer minus headroom, so at the measured headroom of 333 a 2048-token answer leaves 8000 - 2048 - 333 = 5619 tokens of prompt and a 1024-token answer leaves 6643; a test fails if any stage declares an answer that cannot fit such a ceiling | Section 4.1, step 6 |
| R9-10. How hard a reasoning model thinks is a stage decision, like which model it uses. gpt-oss models accept reasoning_effort low, medium and high with medium as the default, so every call thought at medium; the thinking is paid for out of the same completion budget as the answer, which makes the effort the cheapest prompt room there is. stage_def.reasoning_effort declares it per stage, the four checklist stages think low and the five authoring stages keep medium explicitly, and the value reaches the wire only when the family accepts it: a value outside the family's list is refused before the call, because the provider answers that with a 400 | Section 4.1, step 6 |
| R9-11. The reasoning headroom is measured, and it is measured per stage shape first, then per model and effort as the fallback. Every call reads completion_tokens_details.reasoning_tokens, the attempt stores what the provider reported beside the headroom the call was asked for and the effort the stage declared and the call sent, and the headroom is the p95 of the stage's own calls at that model and that effort, and a stage with no calls of its own borrows the figure for its model at its effort, with the basis string saying which of the two answered; stage calls only, author and repair. The sample is six real calls on gpt-oss-120b: 54, 84, 96, 100, 117 and 333 reasoning tokens, so the p95 is 333 and the fixture holds all six. The top of the sample came from adding constraints rather than length, a twenty-field extraction with every field required spent 333 thinking over a 532-token answer, and a stage that holds a schema, a conflict and a budget at once sits above 333: 333 is the nearest hard shape measured and is not a ceiling for nine stages. Below twenty samples the number is the observed maximum and the record says so rather than calling it a percentile. An underestimate is affordable because a completion cut at the budget raises TruncatedCompletion, and R9-12 turns that cut into one retry sized from what the call reported, so a short headroom fails visibly instead of silently truncating an answer. This sentence said that escalation was not built yet; it is built. Next: measure reasoning per stage on the golden project's own prompts, and let a stage's own sample or a stage_def value seeded from the reviewed catalog replace this percentile for that stage | Section 4.1, step 6 |
| R9-12. A completion cut at the budget earns one bounded retry, and the retry's size comes from what the cut call reported. The adapters parse usage before they raise, so TruncatedCompletion carries the usage of the call that was cut, and the cut attempt records its reasoning tokens even though its body never parsed: a measurement dropped because the parse failed would leave the sample made only of calls that happened to fit. The retry asks for the wanted answer (the stage's asked completion budget minus the headroom it applied) plus the observed reasoning plus a 128-token margin, which is a source literal held by a test for the same reason the headroom is one. It is admitted only when that ask plus the recorded prompt fits under the model's context ceiling; otherwise the stage holds and the reason carries the arithmetic (answer plus observed reasoning plus margin equals the corrected ask, beside an N-token prompt, against the ceiling). One retry only: a second truncation at the corrected ask is held, a truncation with no reasoning count is held because no corrected ask can be computed, and the retry is its own attempt row with retry_of naming the attempt it answers, so a 25-a-day count sees two calls. Nothing here retries any other class | Section 4.1, step 6  On gpt-oss-120b the answer is always the last thing written: every probe spent its whole completion budget thinking, 198 of 200 and 238 of 240 on a prompt with nothing to think about, and the response came back with an empty content string and finish_reason length. A truncated response on this model therefore never carries a partial artifact, so nothing is salvaged from it and the retry is the only route to a result; the max() in the correction protects models that write before they finish thinking, and is not evidence that this one ever produces a partial answer. Because the thinking grows to fill whatever budget it is given, a cut call's reasoning count is censored at the ask and is a lower bound on what the call needed, which is why the stage's own measured headroom is the primary number and the cut call only sets a floor under it. |
| R9-13. A model change is a pin change, not a provider change, and both halves of that claim are read rather than stored. A stage pin names the decision record that made it and the basis in words, and the database refuses a pin that changes its model or its fallback without restating both, because a pin that keeps the old basis describes a decision nobody made. The pin's fallback is checked on every read: a fallback with no registry row, a disabled one, or one on another provider is refused, and the refusal says what would make it acceptable, since a fallback on another provider is the provider change it is not. The model row carries its own terms, because a provider's services agreement is not the model's terms: the clause as it was read, the page it was read from and the date, and a pin refuses terms that are missing, unreadable, or older than the same 30-day bound the minute window uses, so a stale reading is unverified rather than current. The reading is recorded with `pipe policy set-model-terms`, which writes an audit event, so the refusal names a command that exists. Next: the Groq model rows and their pins land with the activation, pointing at record 12 and at 13-model-pin | Section 4.1, step 10 |
| R9-14. A constrained decode that fails validation is a refusal, not a malformed answer. Groq answers a schema-constrained call whose output fails validation with 400 and its own code json_validate_failed, and the body is not a completion at all: no usage, no choices, no id, and the model's raw text in failed_generation. The capture is the bytes that arrived, kept byte for byte in fixtures/adapters/groq-live-captures.json, and the class is held with the provider's code in the reason and no retry or repair, because the same call fails validation again. A body with no usage block is not priced at all, never at zero, since a zero that means unknown inflates every per-token figure downstream. Gap this row states rather than hides: the raw body survives in the error message only while it is shorter than the message's 400-character cut, so keeping it as evidence in its own right is the next piece, not a claim here | Section 4.1, step 10 |
| R9-4. A failed call records which phase it failed in. A connection that was refused or never established is marked connect and gets the bounded retry with jitter, because nothing was sent and a retry cannot spend a second time. A call that was sent and whose answer did not arrive is marked read and stays ambiguous, reconciled rather than retried, because it may have run. The phase is set by the one function that dials, not guessed by the classifier | Section 4.1, step 6 |
| 11. The bundle carries activation evidence, dormant-isolation evidence, terms-review evidence, quota-wall parking and resumption evidence, and explicit unmeasured or incomplete results | Step 11 |
| Three built, two activated | Section 3 |
| Free-quota measurement basis | Section 5 |
| R3-1. Activation provenance: the exact evidence that counts as the owner's decision, how the activation setting is changed, how the decision is linked to the change; no test that only proves a record exists | Section 3.4, step 1 |
| R3-2. Step 6: separate handling for capacity failures with a known reset, transient failures with bounded retry, ambiguous timeouts, malformed output and context overflow, with chaos tests that assert the distinctions | Step 6 |
| R3-3. Section 8: step 10 is the only step that makes live provider API calls; step 4 may retrieve and review terms but not activate or test by API, and step 4 preserves M0.1's owner review of the terms | Step 4, section 8 |
| R4-1. The activation hash gate must read the record from the relevant committed tree, not from a file in the working directory | Section 3.4, step 1 |
| R4-2. Ambiguous timeout where reconciliation is impossible or inconclusive: keep the attempt ambiguous, no further call for that task, never publish partial output, preserve the attempt and its evidence, and require a defined resolution path before resumption | Section 4.1, step 6 |
| R4-3. Context-reduction provenance: record what was removed, what was summarised, the resulting pack identity, and whether the run proceeded reduced or failed with context_overflow | Section 4.1, steps 6 and 8 |

## 1. What M2 is, in the plan's own words

Delivers: adapters for Gemini, Groq and OpenRouter, the model registry and stage pins, quota
accounting, circuit breakers, the context packer, the deviation flag, the waiting_capacity
parking behavior, and the confidential worker pool with its egress allowlist. Runs on synthetic
input only.

Definition of done: every chaos test in plan 3.3 passes; the boundary canary passes with zero
outbound calls verified at the network layer; context packer tests show P0 and P1 are never
truncated; token estimates reconcile with provider-reported usage within a recorded tolerance;
the model bake-off assigns T1, T2 and T3 from measured gate pass rates with the date and model
IDs recorded; capacity measurement records tokens per stage as the first cost model.

Gates: chaos suite, canary, adapter fixture tests, egress allowlist test, and the same
code-quality gates as M1.

## 2. The conditions this plan sits inside, and where each one bites

| Condition | Where it bites |
| --- | --- |
| Provider code stays behind a single adapter | Step 2: one interface; a test imports the router with the adapter package emptied and requires it to import cleanly, and a test fails if any provider name appears in orchestration code. |
| Three built, two activated, each on its own owner decision; no further provider without a new one | Section 3 and step 2: all three adapters exist and are fixture-tested; groq and openrouter are activated, each bound to its own record; Gemini is implemented and nothing else; storing credentials for the dormant provider, calling it live, including it in the bake-off, or activating a provider without its own record is refused by the activation allowlist. |
| The exception expires at the end of M2 | Section 7: M0.2 is signed on documented terms or replaced by a new decision before M2 closes; the exception does not carry into M3. |
| No provider activation or integration until that provider's current terms are read and documented | Steps 1 and 4 gate activation. A provider cannot be activated without a terms record whose date is inside the freshness window and whose content matches the current terms. |
| No confidential data to an uncleared provider or to any free-tier service | Steps 3 and 7: free tiers carry [synthetic, public] only, a stage pin is checked against the data class before the call, and the canary proves a confidential project parks with zero outbound attempts. |
| M2 authorizes neither confidential pilot operation nor any waiver of M10 | Section 7. |

## 3. The activation model: implemented, configured, activated

Three distinct states, stored distinctly and never inferred from one another.

- Implemented: an adapter module exists in the tree and passes its fixture tests. Implementation
  alone makes a provider usable for nothing.
- Configured: a registry row exists with the provider's terms record, capability flags, allowed
  data classes and quota limits. A registry row alone also makes a provider usable for nothing.
- Activated: the provider is named in the activation allowlist, a single explicit setting. Only an
  activated provider may be selected by the router, and the allowlist holds every activation the
  owner has authorized and none he has not. In M2 there are two: groq, on record 11
  (`docs/00-m0-decisions/11-owner-decisions-2026-12-09.md`, 2026-12-09), and openrouter, on record
  14 (`docs/00-m0-decisions/14-openrouter-free-2026-12-10.md`, 2026-12-10).

  Record 14 supersedes record 12's pick, so OpenRouter is the route the pipeline runs on, and it
  says in its own words that it is "not an allowlist change beyond the one entry it names": the
  earlier activation stands. The owner's message behind it, quoted in record 14:

  > طب انت معاك الاكونت سجل ب open router وشوف كل ال ai الفري اللي نقدر نشغل المشروع

  (16:37 EET, 10 December 2026.) On 11 December 2026 the owner was asked which reading was his and
  answered that the choice was delegated (relayed to this task as: اختار الافضل مع ChatGPT), and
  the ruling recorded here follows that answer.

  The stage pins name which provider serves which stage; in M2 every pin names an OpenRouter free
  model, so groq's models are activated and unpinned. No code path selects between activated
  providers: the pin is the selector, and changing a pin is a code change with a record.

Rules the code must enforce, each with its own test:

1. The router selects only from the activation allowlist. A provider that is implemented and
   configured but not activated cannot be selected by any code path.
2. Activation requires a terms record that is present and fresh: the date actually reviewed is
   inside the freshness window (90 days, the policy the reviewer named) and the record carries the
   URL, the allowed data classes, the training and retention conditions and the quota and usage
   restrictions. A non-null date is not sufficient: a stale date refuses activation, and a terms
   change recorded against the provider also refuses activation until it is re-read.
3. Activation requires the owner decision that covers the provider. Activating a second provider
   is a code change plus a recorded owner decision, and neither alone is enough.
4. A dormant adapter cannot open a network call: its transport is not constructed unless the
   provider is activated, and a test asserts that a dormant adapter attempting a call raises
   rather than dials. Credentials for dormant providers are not stored at all in M2.
5. No implicit fallback: the router never moves a call to a provider outside the allowlist, and
   never treats a dormant provider as a candidate when the activated one is exhausted. When
   capacity is exhausted the stage parks; it does not switch providers.
6. No automatic provider selection: the pin names a model, the model names its provider, and the
   provider must be the activated one. There is no scoring, ranking or "best available" path.
7. Disabling an adapter leaves unrelated routing intact: a test disables one adapter and asserts
   that the other stages' pins and the allowlist are unaffected and that nothing else fails to
   import.

### 3.4 Activation provenance: what counts as the owner's decision

The code cannot verify who sent a message or who typed a commit, and this plan does not pretend
otherwise. What follows is what the mechanism does prove, and what it leaves to the owner's own
channel.

What counts as the owner decision. The owner's own message on his channel, quoted verbatim, with
the date it was sent, recorded in a numbered document under docs/00-m0-decisions/. That is the
same standard M0.1 and the four M0 decisions were held to. Nothing else counts: not the build
side's summary of a conversation, not a row in a table, not an entry in a registry, and not a
statement that the owner "has been told".

How the activation setting is changed. The activation allowlist is a committed file,
fixtures/provider_activation.json, holding one entry per activation the owner has authorized; in M2
that is two, groq and openrouter, each bound to its own record. An entry carries: the provider
key, the activation date, the path of the decision record, the sha256 of that record at the time
of the commit, and the quoted decision line itself. The only way to activate a provider is a
commit that adds or updates the record and the entry together. There is no runtime command, no
environment variable and no console edit that activates a provider; the code reads the allowlist
from the committed file and refuses to start if it is malformed.

How the decision is linked to the change. The entry names the record and pins its sha256. A gate
reads the referenced record out of the committed tree at the activation commit - `git show
<commit>:<path>`, never a file in the working directory - recomputes its hash and fails when it
differs, so editing the record after the fact breaks the link loudly instead of quietly widening
an activation. A record that exists only in the worktree, or only in a branch that is not the one
being activated, does not count: the test asserts the committed-tree read, not a filesystem read. The runtime
repeats the check at startup and refuses to route when the entry is invalid, when the record is
missing, or when the quoted line is absent from the record. The bundle carries the entry, the
record and the gate's hash-check result as activation evidence.

What this proves and what it does not. It proves that an activation is bound to one specific
committed record, that either side changing breaks the binding, that no activation can happen
without the record appearing in the same commit, and that the bundle shows the owner's words next
to the setting they authorised. It does not prove the owner's identity, and it is not access
control: the authority comes from his message on his channel, which the code never sees. The
mechanism is a binding and a tripwire, and the plan says so rather than dressing a row-exists
check as authorisation.

The tests follow that. No test asserts merely that a row or a file entry exists. They assert the
binding (a record whose hash no longer matches the entry fails), the refusals (an entry with no
record, an entry whose quoted line is not in the record, an entry whose record is not committed),
and the visibility (the bundle's activation evidence contains the entry, the record and the check
result).

**Credentials are per client (R7-2).** The key source is per client: a real client brings their own paid provider key, and the free router used on the build side is for the owner's own testing only. Two questions stay distinct, and this plan has to say which one gates a call. The owner-level question is whether a provider may be used at all, answered by the owner's decision record as section 3.4 describes. The client question is whether this client has authorized their own credential for this work, answered by the client's own authorization. A call is gated by both: the owner-level permission says the provider may be used, and the client's authorization says this credential may be used for this client's work. Neither substitutes for the other, and today's code checks only the first, so a client key would be refused for lack of the owner's record while the owner's record would be read as cover for someone else's key.

Three consequences the current design does not carry, recorded here rather than discovered later. Activation is keyed by provider alone today, in the allowlist entry, in the Activation type and in the routed-call resolver, so it must become a fact about a (client, provider) pair. Quota state is keyed by (provider, model, window) with one counter and one circuit breaker, so two clients on one provider would share both and one client's usage would park another client's stage; that must gain a client dimension before any client key is used. And the activation file may only ever name a reference to a credential, never hold one: it is a committed file, and a secret in git is not an activation record.

One property this does not change: a client id is a lookup key, not an authorization. authorization_for(client, provider) therefore keeps step 5's property that no production callable accepts a caller-supplied authorization and can reach transport construction.

## 4. Steps, each with what it produces and how it is checked

Every step ends with a commit, the M1 code-quality gates unchanged, and a one-line checkpoint.
No check is accepted until it has been seen to fail before the fix and pass after it.

1. Registry schema, migrations and the activation allowlist. Tables for provider, provider terms,
   model, stage pin, quota counter and attempt-level model record; allowed_data_classes and the
   terms fields on the provider terms row; an explicit activation setting with a single entry.
   Checked by: migrations up/down/up; the immutability triggers; a test that a dormant provider
   cannot be selected; a test that a provider with a missing, stale or terms-changed record cannot
   be activated; a test that activation without the owner's record in the same commit is refused;
   a test that editing the record after the commit breaks the hash binding and the router refuses
   to start; a test that an entry whose quoted decision line is not in the record is refused. The
   mechanism and its limits are section 3.4.

2. Adapter interface and the three adapters. One interface for schema-constrained output, system
   prompts and usage reporting; Gemini, Groq and OpenRouter behind it. Checked by: fixture tests
   against recorded request and response pairs, including a malformed JSON response, a response
   with no usage block, and a response that reports impossible usage; a test that the router
   imports and routes with the adapter package emptied; a test that no provider name appears in
   orchestration modules; a test that disabling one adapter does not disturb unrelated routing;
   a test that a dormant adapter cannot open a network call. No live network in the suite.

3. Registry seed and stage pins. Tiers T1, T2, T3 pinned per stage with capability flags, and the
   date and model IDs recorded when a pin is made. Checked by: a test that a pin without a date is
   refused; a test that a stage refuses to run when its pinned model's provider is not the
   activated provider; a test that a pin whose model cannot meet the project's data class or the
   stage's capability requirement refuses to run; a test that no code path selects a provider
   automatically.

4. Provider terms table, the M0.2 item completed in M2, written to
   docs/00-m0-decisions/02-provider-terms.md. One entry per provider with: the terms URL, the date
   actually reviewed, the allowed data classes, the training and retention conditions, and the
   quota and usage restrictions. The build side drafts this table by retrieving and reading the
   providers' published terms; it does not call a provider API, does not activate anything and
   does not test an adapter against a live provider. The table is a draft until the owner has
   reviewed it, and that review is a separate recorded act, in the same form as section 3.4: his
   own message, quoted, with its date. M0.1's requirement is preserved exactly here, because a
   builder writing a terms table is not, by itself, evidence that the owner reviewed those terms,
   and activation refuses until the owner's review record exists. Only the selected provider
   proceeds to activation. Checked by: the activation tests from step 1 and section 3.4; a test
   that a provider with a drafted but unreviewed terms table cannot be activated; a test that the
   terms URL in the table resolves to the terms text the table describes at review time; and a
   review of the document itself.

5. Quota accounting. A pre-call estimate and the provider-reported usage are stored in separate
   columns and never merged; counters per provider and model per minute and per day; the T1
   reservation for synthetic and public work. Reconciliation is a comparison of the two stored
   numbers. Missing usage is recorded as unavailable and is never counted as a successful
   reconciliation, and a stage whose usage is unavailable is reported as such. The tolerance is two
   numbers with two provenances, one row per direction: 10 percent on input estimates and 5 percent
   on output tokens, both proposals until a measurement replaces them, and each replaced only by a
   measured value naming its run. A call that reports no usage is a hard failure, not a soft note.
   Step 5 also wires the routing decision into the path that actually routes a call (revision 5).
   ``assert_runnable`` and ``record_decision`` are called from the routed-call path, not from tests
   that call them directly; the decision row is persisted against the exact attempt it decided; and
   the tests prove a refusal happens before the transport is constructed and before any provider
   call is made. Nothing in step 5 activates a provider or makes a live call.
   written into the registry with the run it came from. Checked by: unit tests on the counters;
   reconciliation tests for exact, under-reported, over-reported and missing usage; a test that a
   missing-usage attempt cannot be counted as reconciled.

6. Failure handling: five kinds of failure, five different answers. The seven chaos faults from
   plan 3.3 are not equivalent, and the code must not treat them as one. The taxonomy is section
   4.1, and it is what step 6 implements.

   The manual resolution, where reconciliation cannot settle an ambiguous attempt, is a record on
the attempt: who decided, when, and which of three outcomes - the call is treated as not having
happened, the ambiguous attempt is closed as ambiguous and the task is retried as a new attempt;
the call is treated as having succeeded and its quarantined output is adopted only after passing
the normal gates; or the task is abandoned and the stage fails with the reason. No code path
retries an ambiguous attempt without that record, and an unsupported reconciliation mechanism is
never treated as permission to retry.

The stage-level waiting states are added by migration and covered by the same invariant tests as
   the existing state machine; an attempt's error kind is stored on the attempt, so the bundle can
   show which of the five answers a failure got. Checked by: the seven chaos tests from plan 3.3,
   each asserting its own row of the table above rather than a shared "it parked"; a
   quota-exhaustion test that crosses a day boundary and asserts the attempt keeps its identity,
   completed tasks are not redone, finished artifacts stay structurally valid, the retry state is
   preserved and the original tier and data class are unchanged; a test that a park never
   downgrades tier or data class; and a test that an ambiguous timeout is never retried before it
   is reconciled.

7. Boundary canary and egress allowlist. A confidential project with only free providers enabled
   must end in waiting_capacity with zero outbound connection attempts, proven at the network
   layer: the worker runs behind an egress allowlist and the test asserts the connection was never
   attempted. A log line saying so is not evidence and is not accepted. Checked by: the canary in
   CI on every router change, plus a negative control that a permitted call does register.

8. Context packer. P0 and P1 are never truncated, with a documented budget per tier. When the
   total context exceeds the budget the packer fails safely: it refuses the call and reports which
   protected content could not fit, rather than truncating protected content. Checked by: packer
   tests at the budget boundary and over it, asserting P0 and P1 content is preserved byte for
   byte and that an over-budget pack with protected content refuses instead of proceeding; and a
   test that each reduction step writes a record of what it removed or summarised and the pack
   hash that resulted, that the hash differs from the full-context pack, and that the record
   reaches the bundle header so a reduced run cannot be read as a full-context run.

9. Deviation flag. Any call served by a model other than the pinned primary sets the flag on the
   stored attempt and is listed in the bundle header. A dormant provider is never the serving
   provider, because it is never a candidate. Checked by: a test that forces a fallback inside the
   activated provider and reads the flag from the attempt row and the rendered bundle; a test that
   a fallback attempt naming a dormant provider is impossible by construction.

10. Live bake-off and capacity measurement. Runs the golden project's tasks across candidate
    models of the one activated provider, assigns T1, T2 and T3 from measured gate pass rates, and
    records tokens per stage. Checked by: the recorded table in the registry with its date, and
    the cost model written from the measurements under section 5. Cannot start before step 4.

11. M2 gate bundle. The same route as M1, produced by the bundle writer, carrying the routing
   decision for each stage rendered into the bundle, bound to the attempt it decided and included in
   the bundle's integrity hash, with refusals visible in it rather than only in a database row; and: the chaos
    results, the canary result, the adapter fixture results, the egress allowlist result, the
    activation evidence (the allowlist, the terms record, the freshness check), the
    dormant-isolation evidence, the terms-review evidence with dates, the quota-wall parking and
    resumption evidence, the bake-off table, the capacity numbers, and an explicit list of
    anything unmeasured or incomplete with the reason. The code-quality gates from M1 are
    unchanged and appear with their own exit codes.

### 4.1 The failure answers (step 6)

Nine answers, one per kind: the five rows this plan started with, capacity_unknown from R6-1, and the three client-failure classes R9-3 named.

| Fault | Handling | Where it ends | What the test asserts |
| --- | --- | --- | --- |
| Rate limit, daily quota exhaustion (a resets_at is known) | Park. No retry before the reset. | waiting_capacity, retry scheduled for the earliest resets_at | the stage parks, the retry is scheduled at the reset, the tier and data class are unchanged, no call is made before the reset |
| Quota refusal with no known reset (capacity_unknown, added by R6-1 in the step 6 review) | Hold. No automatic retry, and never classified as an ambiguous timeout. | waiting_capacity with the reason capacity_unknown and no retry scheduled | the stage holds, no call is made, the reason is recorded as capacity_unknown rather than an ambiguous timeout, and the tier and data class are unchanged |
| 5xx burst, full provider outage (no known reset) | Bounded retry inside the attempt with exponential backoff and jitter: the initial call plus three retries is four calls, then the attempt fails as provider_unavailable | waiting_provider, a state distinct from waiting_capacity, with a growing retry interval and the reason recorded | the failure is not parked as capacity, the call count equals the bound and not more, the reason and the bound are recorded, the stage retries later |
| Timeout, where the remote call may have succeeded | No blind retry. Reconcile first: the recorded request id or idempotency key is used to ask the provider what happened, where the provider supports it. Where the provider supports no such lookup, or answers inconclusively, the attempt stays ambiguous | ambiguous: the attempt is recorded as ambiguous and its partial output quarantined, never published as a completed artifact; the stage does not advance until reconciliation settles it, and where no reliable reconciliation exists it waits for a defined manual resolution | exactly one recorded outcome per attempt, no duplicate artifact version, no second call issued for the same task before reconciliation, resumption reconciles before dialling; and for the unsupported or inconclusive case, a test that no further call is made, no artifact version is published from the quarantined output, the attempt and its evidence survive, and the stage stays put until the recorded manual resolution |
| Malformed JSON or output that fails its schema | Repair path: re-prompt with the parse or schema error, bounded to two automatic repairs for the same stage revision across its attempts and restarts (R6-2 in the step 6 review; the count is persisted, a transport retry does not reset it and a new stage revision may), then the attempt fails as output_invalid | the inner repair loop, then the stage's repair; when the budget is exhausted the attempt fails as output_invalid and the stage follows its existing escalation, not a terminal failed (R7-1) | the repair count is bounded and recorded, the stage never parks, no artifact version is written from unparsable output, and the attempt carries its classification |
| Context overflow | Context reduction ladder: drop P3, then P2, then summarise P2 within its budget, and never truncate P0 or P1. If it still does not fit, fail. A reduced pack is a materially different input, so every reduction is recorded | the attempt fails as context_overflow and the stage stays recoverable, or proceeds with a reduced pack that provably kept P0 and P1 and carries its reduction record; with reduction exhausted the attempt fails and the stage follows its existing escalation, never a terminal failed (R7-1) | P0 and P1 are byte-identical after reduction, no park, an explicit failure rather than a silent truncation, and for every reduced run a record on the attempt and in the bundle of which content was removed, which was summarised, the resulting context-pack hash, and whether the run proceeded reduced or failed; a test that a reduced run cannot be mistaken for a full-context run because the two carry different pack hashes and different reduction records |
| Request too large (413, with a ceiling in the body) | Shrink the request to the measured ceiling and retry once. Never blind, and never a second shrink | the retry is scheduled for now, not after a jittered wait, and shrink_to carries the ceiling | the retry is due immediately, the attempt's retry count is 1, the stage names the ceiling in its reason, and a second 413 does not shrink again |
| Request too large with no ceiling named (413) | No shrink, because there is no number to shrink to. Recorded and parked | waiting_provider with request_too_large recorded and no retry | nothing is retried on a guess and no fallback model is used |
| Credential refused (401) | No retry, because the same request will be refused the same way. The reason names the Authorization header | waiting_provider with client_identity_401 and no retry | the reason names the credential, no retry is scheduled, and no other model is tried |
| Browser signature refused (403 carrying Cloudflare code 1010) | Client identity, not auth. No retry, and the reason names the User-Agent header as the banned thing | waiting_provider with client_identity_cloudflare_1010 and no retry | the class is client identity, the reason says the User-Agent is banned and that this is not a credential problem, and a plain 403 without the code is not promoted to the same class |
| Any other 4xx | Recorded loudly with its status, no retry, and no fallback to another model | waiting_provider, with client_error_<status> on the attempt and no retry scheduled | the stage parks rather than failing, the attempt carries client_error_<status>, nothing calls the provider again automatically, and 429, 5xx, 413 and the client-identity statuses still get their own answers |
| A call that never reached the provider (connection refused, or a connect timeout) | Bounded retry with jitter, because nothing was sent and a retry cannot spend a second time | the attempt keeps a retry scheduled until the bound is spent | the phase is connect, the answer is a bounded retry, and a call that was sent and timed out stays ambiguous instead |

**What a failure means for a stage (R7-1).** A failed execution is evidence about an attempt, not a terminal decision about the stage. Every row above fails an attempt and records why on that attempt: its error classification, the reason, its identity and its repair-budget consumption. None of them moves a stage to failed on its own. The stage stays subject to the transitions it already has, and where a budget is exhausted the existing escalation policy decides the next legal state, so no stage is left stuck in repairing with nothing recorded. In the accepted outer loop a round-four failure ends in human_takeover; there is no fifth round. This is why no edge into failed was added: the state machine reaches failed only from in_review, and it stays that way.

## 5. The free-quota measurement basis

The bake-off and the capacity measurement run on free tiers, on the golden synthetic project,
inside free daily quotas. Buying capacity to make the benchmark easier would violate the project
constraints, so it is not an option and is not proposed.

- A run may cross several free-quota days. It parks at the wall, resumes after the reset, and
  accumulates without double counting: the tests in step 6 are what make that safe.
- Every stage reports one of three outcomes: measured, partially measured (with the fraction
  stated), or unmeasurable (with the reason). A partially measured stage is never presented as
  measured.
- The cost model keeps three columns: measured, estimated from the measurements, and unknown.
  Nothing is interpolated into a measured column, and no result is invented to fill a missing
  entry. An unmeasurable stage stays unmeasurable and goes into the bundle as a finding.

## 6. Where the free-tier and terms constraints bite

- Step 10 cannot start until step 4 records that provider's terms, the date they were read, the
  data classes allowed and the retention conditions. There is no trial call and no "just to test
  the adapter" call: adapters are proven against recorded fixtures.
- Free tiers are recorded as [synthetic, public] only, so the bake-off and the capacity numbers
  come from the golden synthetic project.
- With no paid model, the bake-off lives inside free daily quotas, so the numbers accumulate
  across days as section 5 describes.

## 7. What M2 does not do

- It operates no confidential project. No client data above public enters the pipeline in M2.
- It waives nothing in M10. The production-model re-run stays in M10.
- It activates one provider only, stores no credentials for the other two, and signs no provider
  terms table on the owner's behalf.
- It does not carry the M0.2 exception past its own end. Before M2 closes, M0.2 is signed on
  documented terms or replaced by a new owner decision, and that is recorded in the bundle.

## 8. Order and checkpoints

Steps 1 to 3, then 4, then 5 to 9, then 10, then 11. Steps 5 to 9 are independent of each other
once 1 to 3 are in, and each is a checkpoint with its own evidence. Step 10 is the only step that makes live
provider API calls, and it comes last so nothing before it depends on a provider being reachable.
Step 4 does reach the outside world, but only to retrieve and read the providers' published terms:
it makes no provider API call, activates nothing and tests no adapter against a live provider.

No implementation begins until this revision is available for review.

## 9. How a green is claimed

Two different runs produce two different kinds of answer, and the difference is not one of degree.

A **touched-file run** executes the tests a change went near. It is a development aid: it says the
change did what it was meant to do without breaking its neighbours, and it says nothing about the
suite. Twice on round 25 a touched-file run passed while the suite failed on a contract the change
had reached from a distance: a signature fixed by a ruling, and a checklist figure that follows the
migration inventory.

A **green** is the whole suite, and the whole suite is four contiguous chunks over one tree, because
a single command is capped at 120 seconds and the suite needs more. The chunks are recorded with
their counts, their wall times, their junit files and the tree they ran on, and the record says in
its own words that it is four invocations over one tree.

So a report of a green names which run produced it. "Green on the touched files" is a statement
about the change; only the full-suite record is a statement about the tree, and a batch is cut from
a tip whose full-suite green names that tip's tree.

## Incident: the suite reached a live provider, 9 December 2026

During a battery run on a tree whose stage pins named the activated provider, a gate's test ran
`runner.run_stage` and the router built a real Groq adapter. One request left the machine and Groq
answered `HTTP 401 invalid_api_key`. It did not have a stale key; it had no credential at all.
`var/secrets` was absent and no `GROQ_API_KEY` was set, and `openai_shape.prepare` sets the
authorization header only when a credential exists, so the request went out unauthenticated and
Groq rejected it as such. No secret travelled and no tokens were spent.

Two changes stop it recurring, and neither is a promise to be careful:

1. Tests seed `tests/fixtures/registry_local.json`, a copy of the registry whose stage pins are the
   local slots, through `registry.DEFAULT_REGISTRY_PATH` set in `tests/conftest.py`. The shipped
   fixture keeps the Groq pins, so production seeding is unchanged and a test database can never
   hold a live pin by inheritance. A test that is about a pin moves it on top of that baseline.
2. `LiveTransport` refuses to exist unless the process set `PIPE_ALLOW_LIVE_PROVIDER=1`. A live
   call is opt-in by construction rather than by configuration, so no code path reaches a provider
   by accident, including one that never opens a socket.

The pipeline reads its credential from the environment or `var/secrets/<name>.env`; the tree
carries neither, and a live run supplies it at deploy time.
