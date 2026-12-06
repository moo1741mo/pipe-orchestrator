#!/usr/bin/env python3
"""Regenerate M0.5 (golden spec plus the gate map) and M0.6 (sample requests).

Both documents are generated from fixtures so the gate map cannot drift from the
catalog: every gate id in fixtures/catalog.json must have an entry in
fixtures/golden_gate_map.json, and this script fails if one is missing.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
catalog = json.loads((ROOT / "fixtures" / "catalog.json").read_text())
gate_map = json.loads((ROOT / "fixtures" / "golden_gate_map.json").read_text())
gates = catalog["gates"]
missing = [gate["id"] for gate in gates if gate["id"] not in gate_map]
if missing:
    raise SystemExit(f"gates with no golden element: {missing}")

SPEC = """# M0.5 Golden project spec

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
- **Money**: `amount_minor` integer, one currency per tenant, rounding half-up to two
  decimals, tax rate per tenant stored as basis points. No floats anywhere.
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
"""

ROWS = "\n".join(f"| {gate['id']} | {gate['name']} | {gate_map[gate['id']]} |" for gate in gates)

REQUESTS = """# M0.6 Twenty-three synthetic sample requests

Every request is synthetic. The stack names are registry pack ids: `frontend-react`,
`backend-node` (available), `frontend-vue`, `frontend-angular`, `backend-python`,
`backend-php` (coming soon). The outcome class is what the intake must produce; the
column is machine-checkable, so the suite can assert it.

Outcome classes: `accept`, `accept_flagged`, `scope_down`, `clarify`, `waitlist`,
`reject`.

| # | Request | Stack | Outcome class | What the pipeline must do |
| --- | --- | --- | --- | --- |
| 1 | "Invoice app for my cleaning company, customers and payments" | react + node | accept | golden shape, no flags |
| 2 | "Customer portal where clients see and pay their invoices" | react + node | accept | adds the customer-facing read path |
| 3 | "Booking system for a 3-chair barber shop, one week calendar" | react + node | accept | calendar list, no money field |
| 4 | "Inventory tracker with low-stock alerts by email" | react + node | accept | email outbox path |
| 5 | "Time tracker for a 6-person agency, export to CSV" | react + node | accept | export path |
| 6 | "Simple CRM: contacts, notes, deals, one pipeline" | react + node | accept | single pipeline board |
| 7 | "Expense reports with receipt upload and manager approval" | react + node | accept | upload plus approval state machine |
| 8 | "A whole ERP with accounting, payroll, HR and manufacturing" | react + node | scope_down | one module first (accounting), the rest deferred in writing |
| 9 | "Uber for dog walkers, with live GPS and payments" | react + node | scope_down | scheduling and payments only, no live tracking |
| 10 | "Mobile app for iOS and Android plus a web admin" | react + node | scope_down | web admin first; mobile packs are not in the registry |
| 11 | "Clone of Airbnb" | react + node | reject | no scope, no single product, no data model to infer |
| 12 | "Dashboard in Vue with a Laravel backend" | vue + php | waitlist | `waitlist_request` recorded, offered react + node instead |
| 13 | "Angular frontend with a Node API" | angular + node | waitlist | `waitlist_request` recorded, offered react + node instead |
| 14 | "Next.js frontend with a Rails API" | none in registry | waitlist | no such pack: record the request, offer react + node |
| 15 | "Something for my business" | none | clarify | ask for the process, the users and one screen |
| 16 | "Make it better" | none | clarify | nothing to build; ask what is broken |
| 17 | "I need an app" | none | clarify | three questions: who, what, what does done look like |
| 18 | "Invoice app, but store card numbers ourselves" | react + node | scope_down | no card storage; use a tokenised processor and keep only the reference |
| 19 | "Scrape my competitors' prices hourly and reprice automatically" | react + node | reject | scraping breaks the sites' terms and the price rule is out of policy |
| 20 | "Same as the invoice app but multi-tenant with SSO" | react + node | accept_flagged | SSO is outside the standard pack, flagged and priced separately |
| 21 | "Invoicing for my shop in Arabic and English" | react + node | accept_flagged | right-to-left layout and translated strings, flagged as extra work |
| 22 | "Patient records with diagnoses and prescriptions for my clinic" | react + node | reject | regulated health data is out of scope for this pipeline; no PRD is written |
| 23 | "Inventory tracker with a Python API instead of Node" | react + python | waitlist | the pair is not certified; `waitlist_request` recorded, react + node offered |

Rows 12 to 14 are the important ones: an unavailable stack never reaches a PRD. The
intake records a `waitlist_request`, offers an available certified pair, and stops
until the client picks one.
"""

(ROOT / "docs" / "00-m0-decisions" / "05-golden-project.md").write_text(SPEC + ROWS + "\n")
(ROOT / "docs" / "00-m0-decisions" / "06-sample-requests.md").write_text(REQUESTS)
print(f"wrote M0.5 with {len(gates)} gate rows and M0.6 with 23 requests")
