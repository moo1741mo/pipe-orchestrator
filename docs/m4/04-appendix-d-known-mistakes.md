Appendix D. Known-mistakes lists (stack-neutral; pack-specific ones are in Appendix E)

Paste the relevant list into both the author and critic prompts.

D1. Requirements

Vague NFRs; roles missing (admin, support, anonymous); no deletion or export story; integrations assumed always up; hidden compliance triggers; contradictory stories; “the user” without a role; acceptance criteria that merely restate the story; specifying technology instead of behavior; nice-to-haves slipped in without a scope decision; assuming single tenancy.

D2. Design

Happy-path-only screens; status shown by color alone; low contrast on disabled and placeholder text; invisible focus; dialogs without focus trap or focus return; clickable divs instead of buttons; inputs without labels; placeholder used as label; generic errors (“Something went wrong”); endless lists with no pagination; fixed heights that clip at 200% zoom; icon-only buttons without accessible names; autoplaying carousels; destructive actions without confirmation.

D3. Contract and schema

List endpoints without pagination; an operation marked public that shouldn’t be; one schema reused for request and response (mass assignment, data leaks); guessable IDs with no ownership check; float money; timestamps without time zone; missing tenant key; foreign keys without indexes; ON DELETE CASCADE where data must be retained; soft delete that break
s uniqueness; unbounded strings; verbs in paths; inconsistent error shapes; breaking change without a version bump; long operations modeled as synchronous; no idempotency on payments; PII in URLs or query strings; overly broad CORS; no rate limits; migrations that lock large tables.

D4. Backend (any ecosystem)

Missing object-level authorization (IDOR); authorization performed only in the UI; trusting a role or tenant ID sent by the client; string-built SQL; returning database entities directly (leaking password hashes and internal fields); swallowed exceptions and catch-alls that return success; float money; local-time storage; unbounded page size; N+1 queries; missing transactions; race conditions on double submit; retries that duplicate side effects; hallucinated packages, functions or flags; wrong-version or deprecated API usage; weak token handling (no expiry, no algorithm pinning, secret in code); weak password hashing; secrets or PII in logs; verbose error messages; permissive CORS; SSRF through user-supplied URLs; path traversal in uploads; unsafe deserialization; catastrophic regular expressions; missing timeouts on outbound calls; tests that mock the unit under test; tests that assert only the status code; tests that still pass with the code deleted; TODO stubs returning fake data; hard-coded credentials in tests; disabling lint or type rules; editing gate configuration.

D5. Frontend (any framework)

Tokens in local storage; raw HTML injection; network calls that bypass the generated client; missing loading, empty or error states; swallowed errors; fetch race conditions with no cancellation; array index used as a list key; derived state stored separately; authorization enforced only in the client; unvalidated post-login redirect; external links without safe attributes; hard-coded colors; non-semantic clickable elements; focus lost on navigation; double-submit on forms; importing whole libraries; images without dimensions; dates formatted without locale or time zone; untyped API responses; ignoring server validation errors; logging data to the console.

D6. Integration

Fixed sleeps instead of waiting on conditions; tests that only check a page loads; shared test data between tests; no cleanup; happy path only; assertions tied to copy that will change; roles skipped.

D7. QA and security

A scan pointed at an unauthenticated landing page so it passes trivially; ASVS evidence that points at unrelated code; waivers with no reason; “not applicable” used to skip items; scans that exclude directories; secrets scan of the working tree only; stale SBOM.

D8 and D9. Staging and handoff

README commands that depend on undisclosed local state; undocumented environment variables; works only on the author’s machine; assumes cached images; outdated screenshots; “see the code” in place of documentation.

