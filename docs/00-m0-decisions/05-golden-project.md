# M0.5 Golden project spec

The golden synthetic project is **Nimbus Invoicing**, a small multi-tenant invoicing
product. It exists to exercise every gate in Appendix B, so it carries one of each
thing the gate battery checks. Nothing here is a client: the project is synthetic.

## Product

- **Entities**: `Tenant`, `Customer`, `Invoice`, `InvoiceLine`, `Payment`, `Attachment`,
  `AuditEvent`. Every row carries `tenant_id`.
- **Roles and permissions** (this is what makes deny paths testable):
  | Action | owner | staff | accountant |
  | --- | --- | --- | --- |
  | create/edit invoice | yes | yes | no |
  | issue invoice | yes | yes | no |
  | void invoice | yes | no | no |
  | capture payment | yes | yes | no |
  | refund payment | yes | **no** (403) | no |
  | read invoices, export CSV | yes | yes | yes |
  | manage users and tax rates | yes | no | no |
- **Forbidden states**: `paid -> draft`, `void -> issued`, `refunded -> captured`.
  Every transition writes an `AuditEvent`.
- **Money**: `amount_minor` integer, one currency per tenant, tax rate per tenant
  stored as basis points, rounding half-up to the currency's own exponent: 2 for
  USD/EUR, 0 for JPY, 3 for KWD. "Two decimals" is a USD habit, not a rule, so the
  exponent comes from the currency table. No floats anywhere.
- **PII**: customer name, email, phone, billing address; stored on `Customer`, never in
  logs, never in the URL.
- **Retention and deletion**: invoices kept 7 years; uploads deleted 30 days after the
  payment is deleted; a delete request anonymises the customer and keeps the invoice.
- **File upload**: one PDF or PNG per payment, 5 MB maximum, type checked by content.
- **Idempotent create**: `POST /payments` requires `Idempotency-Key`; a retry with the
  same key returns the first result, and `UNIQUE (tenant_id, idempotency_key)` holds.
- **Concurrency**: two creates of the same invoice number at once; numbering is
  gapless per tenant via `SELECT ... FOR UPDATE` on `tenant.invoice_counter`.
  A double-submitted payment form produces one payment.
- **Third-party failure**: the email provider is down; the notification goes to an
  outbox table and retries, and the invoice is still issued.
- **Numeric NFRs**: invoice list p95 300 ms at 25 rows per page, 99.5% monthly
  availability, RPO 15 minutes, RTO 1 hour, 200 peak concurrent users, WCAG 2.2 AA.
- **List screen**: invoices, 25 per page, stable order `(issued_on DESC, id DESC)`,
  cursor pagination.
- **Migrations**: `0001` creates the tables, `0002` adds the index concurrently; both
  round-trip down and up.
- **Contract**: OpenAPI 3.1 with request and response examples for every operation,
  including the error envelope.
- **Ops**: Dockerfile (non-root), compose file, `/health` and `/ready`, backup and
  restore script, SBOM.

## Gate map

Every gate id in Appendix B, and the element of the golden project that exercises it.
`fixtures/golden_gate_map.json` is the machine-readable copy; the test
`tests/test_golden_map.py` fails if a gate loses its element.

| gate | name | golden element |
| --- | --- | --- |
| G1-01 | PRD schema | PRD validates against the pack's prd schema, including the new retention and PII fields |
| G1-02 | Testable criteria | every story has a testable criterion: 'staff cannot refund' -> 403 test, 'invoice list 25/page' -> pagination test |
| G1-03 | Vague-word lint | the PRD contains no vague words ('fast', 'user-friendly'); the NFR table supplies the numbers instead |
| G1-04 | Numeric NFRs | NFR table: p95 300 ms list, 99.5% monthly availability, RPO 15 min, RTO 1 h, 200 peak users, WCAG 2.2 AA |
| G1-05 | Open questions closed | the two open questions (tax rounding, retention length) are closed with an owner and a confirm-by date |
| G1-06 | Role coverage | role matrix: owner, staff and accountant each with a permission per entity; every story names one role |
| G1-07 | Data inventory | data inventory: customer email/phone/address (PII), invoice amounts, upload bytes, audit rows, with retention per class |
| G1-08 | REQ-STACK | stack request is React + Node, both available packs, so REQ-STACK records no waitlist |
| G1-09 | Feasibility decisions | feasibility decisions: invoice numbering is in scope, multi-currency is scoped down to one currency per tenant |
| G1-10 | Standard requirements | standard requirements present: auth, authz, audit log, soft delete, upload limits (PDF/PNG, 5 MB, one per payment) |
| G1-11 | Critic pass | critic pass on the PRD, with the rounding rule quoted from the requirement: half-up to the currency's own exponent, which is 2 for the golden project's single currency |
| G2-01 | Accessibility scan | axe scan over the invoice list and invoice detail screens |
| G2-02 | Token lint | design tokens only: no raw hex in the component library; the money colour comes from the token set |
| G2-03 | Contrast | contrast of the paid/overdue status chips at 4.5:1 |
| G2-04 | Responsive | list and detail layouts at 360, 768 and 1280 px |
| G2-05 | Keyboard | keyboard path: create invoice, add line, save, all reachable without a mouse |
| G2-06 | Touch targets | touch targets for the row actions at 44 px |
| G2-07 | State manifest | state manifest: empty list, loading, error, forbidden (accountant on create), success |
| G2-08 | Traceability | every screen traced to a story id, and every story to a screen |
| G2-09 | HTML hygiene | no div-as-button, labels bound to inputs, one h1 per page |
| G3-01 | Spec validity | OpenAPI 3.1 document validates, including the Idempotency-Key header on POST /payments |
| G3-02 | Spectral ruleset | Spectral ruleset passes: operation ids, error envelope, no free-form objects |
| G3-03 | Breaking changes | no breaking change against the previous contract version |
| G3-04 | Migrations round trip | migrations 0001 and 0002 round-trip: up, down, up, with the tenant counter table |
| G3-05 | Migration safety | the index migration is online-safe: CREATE INDEX CONCURRENTLY, no table rewrite |
| G3-06 | Schema lint | schema lint: every table has a tenant_id, money columns are integer minor units, no float |
| G3-07 | Coverage | contract coverage: every operation has a request and response example |
| G3-08 | Authorization matrix | authorization matrix: invoice read/write, payment refund, export, each per role |
| G3-09 | Threat model | threat model: IDOR on invoice id, tenant escape via missing tenant_id filter, upload path traversal |
| G3-10 | ADR completeness | ADRs for the numbering scheme and the soft-delete/retention rule |
| G3-11 | Examples valid | all contract examples validate against the schema |
| G4-01 | Lint and complexity | eslint + complexity budget on the invoice service and the payment handler |
| G4-02 | Strict typing | strict TypeScript with noUncheckedIndexedAccess; no any in the money path |
| G4-03 | Tests | unit and integration tests for invoice create, payment capture, refund refusal for staff |
| G4-04 | Coverage | coverage thresholds per path: auth, authz and money at the pack's floor |
| G4-05 | Mutation testing | mutation run on the money and authz modules |
| G4-06 | Contract drift | generated client matches the contract: drift check clean |
| G4-07 | Contract fuzzing | contract fuzzing over the invoice create body |
| G4-08 | Authorization tests | authorization tests: staff refund -> 403, accountant create -> 403, cross-tenant read -> 404 |
| G4-09 | SAST | SAST clean on the backend |
| G4-10 | Secrets | no secrets in the tree; the SMTP password comes from the environment |
| G4-11 | Vulnerable dependencies | no vulnerable dependencies at the pack's severity floor |
| G4-12 | Dependency integrity | lockfile integrity: every dependency resolved and pinned |
| G4-13 | Query budget | query budget on the invoice list: 3 queries for 25 rows, no N+1 on line items |
| G4-14 | Performance smoke | performance smoke: list p95 under the NFR number on the seeded data set |
| G4-15 | Log hygiene | log hygiene: no PII (email, address) in logs; invoice id only |
| G4-16 | Error format | error envelope: code, message, request id, no stack traces |
| G4-17 | Schema consistency | schema consistency: the ORM model, the migration and the contract agree on field names and nullability |
| G4-18 | Test quality | test quality: no skipped tests, no assertions on implementation details |
| G4-19 | Protected paths | no agent diff touches a protected path: gate config, CI, lint config, thresholds, lockfiles |
| G5-01 | Types and lint | frontend type check and lint clean under the pack's strict config |
| G5-02 | Tests | component tests for the invoice list, the payment form and the forbidden state |
| G5-03 | Accessibility | accessibility scan of the built pages |
| G5-04 | Layout fidelity | layout matches the design at the three breakpoints |
| G5-05 | Web performance | Lighthouse performance budget on the list page |
| G5-06 | Bundle size | bundle size under the pack's limit for the first route |
| G5-07 | Generated client only | the frontend uses only the generated client, no hand-written fetch |
| G5-08 | Frontend SAST | frontend SAST clean; no dangerouslySetInnerHTML |
| G5-09 | State coverage | state coverage: empty, loading, error, forbidden, success all rendered in tests |
| G5-10 | Acceptance e2e | acceptance e2e: owner creates and issues an invoice, staff cannot refund |
| G5-11 | Contract drift | contract drift check clean on the client |
| G5-12 | Secrets, dependencies, licences | no secrets in the frontend bundle; licence check passes |
| G5-13 | Protected paths | no agent diff touches a protected frontend path |
| G6-01 | Clean boot | clean boot: docker compose up, migrations run, health endpoint green |
| G6-02 | Acceptance suite | acceptance suite passes against the composed stack |
| G6-03 | Traceability | traceability: every story id appears in at least one passing e2e test |
| G6-04 | Role paths | role paths: owner, staff, accountant each walked end to end |
| G6-05 | Negative paths | negative paths: cross-tenant read 404, staff refund 403, oversized upload 413 |
| G6-06 | Contract in situ | contract works in situ: the generated client talks to the running server |
| G6-07 | Flake check | flake check: the suite run three times, no intermittent failure |
| G7-01 | Dynamic scan | dynamic scan (ZAP baseline) against the running stack |
| G7-02 | ASVS Level 1 | ASVS Level 1 checklist with evidence per item |
| G7-03 | Evidence review | evidence review: each scan result has a stored artifact and a verdict |
| G7-04 | Container scan | container scan of the app image |
| G7-05 | IaC and Dockerfile scan | Dockerfile and compose scan: no root user, no latest tag |
| G7-06 | SBOM and licences | SBOM generated and licences checked |
| G7-07 | Backup and restore | backup and restore: dump, restore into a fresh database, row counts match |
| G7-08 | Migration at scale | migration at scale: the index migration on a seeded 100k-invoice table |
| G7-09 | Load sanity | load sanity at the NFR's 200 peak users |
| G7-10 | Full mutation run | full mutation run across the money and authz modules |
| G7-11 | Headers and TLS | security headers and TLS config on the deployed stack |
| G7-12 | Full-history scans | full-history secret scan of the repository |
| G7-13 | Log hygiene on e2e | log hygiene on the e2e run: no PII in any line |
| G8-01 | Reproducible deploy | reproducible deploy: same image digest deployed twice, same result |
| G8-02 | Health | health and readiness endpoints answer after deploy |
| G8-03 | Rollback | rollback: previous image deploys and serves, migration down path checked |
| G8-04 | Config hygiene | config hygiene: no secret in the image or the compose file, env validated at boot |
| G8-05 | Acceptance checklist | acceptance checklist signed line by line against the PRD |
| G8-06 | Client acceptance | client acceptance record: who accepted, when, against which bundle hash |
| G9-01 | Fresh clone | fresh clone of the delivered repo builds with no manual step |
| G9-02 | Command check | documented commands run: install, migrate, test, run |
| G9-03 | Environment parity | environment parity: the pinned Node, Postgres and Python versions in the README match the image |
| G9-04 | Deliverables present | deliverables present: code, migrations, contract, README, runbook, SBOM |
| G9-05 | Known limitations | known limitations listed: one currency per tenant, no multi-currency, email outbox is single-node |
| G9-06 | Clean history | clean history: no secret, no large binary, no protected-path edit in the log |
