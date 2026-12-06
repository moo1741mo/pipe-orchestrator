# M0.6 Twenty-three synthetic sample requests

Every request is synthetic. The stack names are registry pack ids: `frontend-react`,
`backend-node` (available), `frontend-vue`, `frontend-angular`, `backend-python`,
`backend-php` (coming soon). The outcome class is what the intake must produce; the
column is machine-checkable, so the suite can assert it.

Outcome classes: `accept`, `accept_flagged`, `scope_down`, `clarify`, `waitlist`,
`reject`.

| # | Request | Stack | Outcome class | What the pipeline must do |
| --- | --- | --- | --- | --- |
| 1 | "Invoice app for my cleaning company, customers and payments" | react + node | accept | golden shape, no flags |
| 2 | "Customer portal where clients see and pay their invoices" | react + node | accept_flagged | "pay their invoices" needs a payment processor, which is outside the standard pack: flagged and priced separately |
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
| 23 | "Inventory tracker with a Python API instead of Node" | react + python | waitlist | the pair is not certified; `waitlist_request` recorded, react + node offered. The outcome changes once M9 certifies the react + python pair |

`fixtures/sample_requests.json` is the machine-readable copy of this table;
`tests/test_m0_docs.py` fails if the two drift apart.

Rows 12 to 14 are the important ones: an unavailable stack never reaches a PRD. The
intake records a `waitlist_request`, offers an available certified pair, and stops
until the client picks one.
