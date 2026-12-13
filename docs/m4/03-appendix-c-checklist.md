Appendix C. Per-stage checklists (evidence required for every item)

The author fills each item with evidence: a file and line, a test name, or a rule ID. The critic verifies the evidence. An item without evidence is a defect, and the gate fails if any item is blank.

C1. Requirements

C1-01 Every user role is listed with what it can and cannot do (roles matrix row).

C1-02 Every entity has an owner, a PII class, a retention rule and a deletion rule.

C1-03 Every story has at least one Given/When/Then criterion, and at least one negative case where relevant.

C1-04 Every NFR has a number: p95 latency, availability, RPO and RTO, peak concurrency, data volume, retention, accessibility standard.

C1-05 Authentication decided: sign-in method, session lifetime, password reset, MFA decision.

C1-06 Authorization stated: who can see and change what, and how tenants are isolated.

C1-07 Audit trail, data export, data deletion and notifications each decided (story or explicit non-goal).

C1-08 Every integration states what the product does when the third party is down or slow.

C1-09 Compliance triggers identified, or excluded with a reason.

C1-10 At least three explicit non-goals.

C1-11 Feasibility flags raised for scale, third-party limits, regulation and stack fit, each with a decision.

C1-12 Stack pair chosen from the offered list; consequences for the requirements noted.

C1-13 Every open question is answered or recorded as an assumption with an owner.

C1-14 Each acceptance criterion is specific enough to derive a test without asking anything further.

C2. Design

C2-01 Sitemap covers every story; a flow exists per role, including error and forbidden paths.

C2-02 Every screen renders every applicable state: empty, loading, error, success, forbidden.

C2-03 Only design tokens and library components; any custom control comes with an accessibility spec.

C2-04 Forms: visible labels, field-level error text, validation timing stated, required fields marked, no placeholder used as a label.

C2-05 Copy is final: no placeholders; error messages say what happened and what to do next.

C2-06 Focus order is defined, and focus handling for modals and page changes is specified.

C2-07 Layout rules exist for 360, 768 and 1280 px; content survives 200% zoom.

C2-08 Status is never conveyed by color alone; motion respects reduced-motion preference.

C2-09 Destructive actions have confirmation or undo.

C2-10 Long lists specify pagination, sorting and filtering behavior.

C2-11 Each screen lists its data needs (fields and source entity). This feeds the contract stage.

C3. Contract, schema, architecture

C3-01 Every operation has security, error responses, examples, and pagination if it returns a list; idempotency is defined wherever a client may retry a create or payment.

C3-02 One error format (RFC 9457) with a catalog of error codes.

C3-03 Auth model: token or sessi
on type, lifetime, refresh, revocation, scope-to-role mapping.

C3-04 Authorization matrix covers every endpoint and role with an ownership rule; object-level checks are specified.

C3-05 Request and response schemas are separate (no mass assignment); input constraints (length, format, enum) are explicit.

C3-06 Versioning and deprecation approach written down.

C3-07 Rate limits and abuse protections per endpoint class.

C3-08 Schema: tenant key on every tenant-owned table; primary and foreign keys with deliberate ON DELETE behavior; an index for every list, filter and sort the design needs; money as integer minor units or fixed-precision numeric; timestamps in UTC with time zone; uniqueness and check constraints encoding business rules.

C3-09 Deletion strategy (soft or hard) and its effect on uniqueness and reporting.

C3-10 Migrations are reversible and safe on large tables; any backfill is a separate, stated step.

C3-11 File uploads: type and size limits, storage location, malware scanning decision, signed URLs.

C3-12 Long-running operations use an asynchronous pattern with status polling or callbacks.

C3-13 PII fields are flagged in the schema and never appear in URLs or logs.

C3-14 Threat model: assets, actors, trust boundaries, STRIDE table, each threat mapped to a control that exists.

C3-15 ADRs for every non-obvious decision, each with at least two real alternatives and consequences.

C3-16 Traceability: every story maps to endpoints, and every endpoint to a story.

C4. Backend

C4-01 Authentication uses the skeleton’s mechanism; no custom cryptography.

C4-02 Every handler performs authentication, an object-level authorization check through the shared policy function, schema-based input validation, and serializes output through an explicit response type (no entity leaks).

C4-03 Multi-write operations are transactional; locking or isolation is chosen where concurrent updates matter; idempotency is implemented for the operations the contract marks.

C4-04 All errors map to problem+json; no stack traces or internal messages reach clients; failures are logged with the request ID.

C4-05 Only parameterized queries.

C4-06 Pagination enforced with a maximum page size.

C4-07 No N+1 patterns; key queries use indexes (EXPLAIN evidence).

C4-08 Secrets come from validated configuration; none in code, tests or logs.

C4-09 Logs contain no PII and carry correlation IDs.

C4-10 Every outbound call has a timeout and bounded retries with backoff.

C4-11 Money is never a float; times are UTC.

C4-12 Double-submit and race conditions considered, with a test for the main ones.

C4-13 Every acceptance criterion has a test; negative paths and authorization cases are tested; tests assert outcomes; surviving mutants in critical modules reviewed.

C4-14 Deletion and retention behavior implemented as required.

C4-15 No dependency added outside the manifest without a justification.

C4-16 Rate limiting applied per the contract.

C4-17 Code matches the approved migrations; no schema drift.

C5. Frontend

C5-01 All network access goes through the generated client; types come from the contract.

C5-02 Each data-driven screen has loading, empty, error and forbidden states, each tested.

C5-03 Forms: labels, errors associated with fields, double-submit prevented, input preserved after an error.

C5-04 Everything operable by keyboard; focus managed on navigation and in dialogs; skip link present.

C5-05 Tokens are not in local or session storage; logout clears state; route guards are treated as UX only because the server enforces access.

C5-06 No raw HTML injection; user content escaped; redirect targets validated; external links use safe attributes.

C5-07 Routes are code-split; images sized to avoid layout shift; long lists handled.

C5-08 Matches the approved mockups; only design tokens used.

C5-09 Error messages are helpful and never expose server internals.

C5-10 Every acceptance criterion has an e2e test; no console errors during
 e2e.

C5-11 Layout verified at 360, 768 and 1280 px.

C6. Integration

C6-01 Every acceptance criterion maps to an e2e test that asserts the outcome, not just that a page loaded.

C6-02 Deny paths verified end to end for each role in the authorization matrix.

C6-03 Data created in one flow is correct in the next; at least one concurrency scenario is tested.

C6-04 Error states reproduced by fault injection (backend down, 500, 403, 404).

C6-05 Clean boot with seed data; a time-zone or locale scenario is covered.

C6-06 Three consecutive runs pass with no flaky test.

C7. QA and security (ASVS Level 1; pin the ASVS version in the pack manifest and check owasp.org for the current one, because chapter numbering changed between 4.x and 5.0)

Every item needs evidence of the form file:line, test name or scan output.

C7-01 Authentication: credential storage, reset flow, lockout and rate limiting, MFA where required.

C7-02 Sessions and tokens: lifetime, rotation, revocation, secure transport and storage.

C7-03 Access control: enforced server-side on every request, deny by default, object-level checks, tenant isolation.

C7-04 Input handling: validation, output encoding, injection defenses.

C7-05 Cryptography and secrets: approved algorithms, key management, no secrets in the repository.

C7-06 Error handling and logging: no sensitive data in errors or logs; security events logged.

C7-07 Data protection: PII minimization, encryption at rest where required, retention honored.

C7-08 Transport: TLS configuration, HSTS, secure cookies.

C7-09 Business logic: abuse cases, limits, sequence enforcement.

C7-10 Files: upload validation, storage outside the web root, safe download.

C7-11 API: schema enforcement, rate limits, no excessive data exposure.

C7-12 Configuration: security headers, CORS allowlist, debug off, no default credentials.

C7-13 Supply chain: pinned dependencies, SBOM, licence review, no known high vulnerabilities.

C8. Staging and acceptance

C8-01 Every acceptance line maps to a requirement ID, states how it was verified, who verified it, and the result.

C8-02 Rollback tested and timed.

C8-03 The client’s sign-off is recorded with evidence.

C9. Handoff

C9-01 README covers purpose, prerequisites, setup, run, test, environment variables, deploy, rollback, architecture, troubleshooting.

C9-02 Runbook covers monitoring, backup and restore, secret rotation, dependency upgrades, incident steps.

C9-03 ADRs, API documentation, SBOM and licence list included.

C9-04 Known-limitations list includes carried-over Minor defects and every waiver.

