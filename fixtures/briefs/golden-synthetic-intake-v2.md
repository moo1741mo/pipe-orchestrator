# SYNTHETIC SAMPLE INTAKE BRIEF v2 (test fixture, not a real client product)

Label: synthetic. Fictional organisation "Acme Ltd". No real client data, names or credentials. Its
only purpose is to exercise the pipeline end to end. Every number and rule below is a test
requirement and sets no real policy. This version adds the permission matrix and the tenant
isolation criteria. Stack pair: frontend-react + backend-node. Screens: sign-in, password reset,
tenant home, profile, members, records, export, deletion, support access, platform config, audit
log, forbidden.

## 1. Product in one paragraph
A multi-tenant web app where small organisations ("tenants") keep a shared list of members and
records. React front end, Node back end. Fictional organisation: Acme Ltd. No real data.

## 2. Roles
Anonymous Visitor, End User, Tenant Admin, Support Agent, Platform Administrator.

## 3. Permission matrix (test requirement; deny by default)
Scope: T = own tenant only, P = platform-wide, - = denied.

| Action | Visitor | End User | Tenant Admin | Support Agent | Platform Admin |
|---|---|---|---|---|---|
| Sign in, reset password | yes | yes | yes | yes | yes |
| View own profile | - | T | T | - | - |
| List, view members | - | T (names only) | T (full) | metadata, with ticket | P (metadata) |
| Invite, edit, remove members | - | - | T | - | - |
| Create, edit, delete records | - | T (own records) | T (all tenant records) | - | - |
| Search records | - | T | T | - | - |
| Export data | - | own data | tenant data | - | - |
| Request deletion of own data | - | own | own | - | - |
| Read audit log | - | - | T | - | P |
| Support access to a tenant | - | - | - | ticket required | grants it |
| Change platform configuration | - | - | - | - | P |

## 4. Tenant isolation, acceptance criteria (test requirements)
Every tenant-scoped record carries a tenant id taken from the signed-in session, never from the
request. Each line below is a testable pass or fail.
- ISO-1 Read: an End User or Tenant Admin of tenant A requesting any member or record of tenant B
  gets "not found", and the response carries no data and no sign that B's record exists.
- ISO-2 Write: the same user trying to create, edit or delete anything in tenant B is refused and
  nothing changes in B.
- ISO-3 List and search: results contain tenant A data only, including when the search text matches
  tenant B records.
- ISO-4 Id tampering: sending tenant B's tenant id in the request body or URL does not change which
  tenant is used.
- ISO-5 Export: an export contains only the requesting scope's data (own data for an End User, tenant
  data for a Tenant Admin).
- ISO-6 Audit: every refused cross-tenant attempt is written to the audit log of the attempting
  user's own tenant.
- ISO-7 Role limits inside a tenant: an End User cannot manage members and gets "forbidden".
- ISO-8 Anonymous: any authenticated call without a session returns "unauthorised" and no data.

## 5. Other acceptance criteria
- Sign-in works with correct credentials and fails with wrong ones; the failure message does not say
  which part was wrong.
- A Tenant Admin can invite, edit and remove members; adding an existing email creates no duplicate.
- Support access needs a ticket reference, ends on its own, and is recorded in the audit log.
- A deletion request is recorded and visible in the audit log.
- Platform configuration changes are recorded with before and after values.

## 6. Usability targets (test requirements)
SUS 80 or better; 90% of tasks completed; at most 120 seconds per task; error rate at most 5%;
WCAG 2.2 AA. All must hold in one test round.

## 7. Fixture-only values (set no real policy)
- Sign-in: email and password; MFA optional.
- Session and lockout numbers, retention periods and deletion timing: fixture values to be chosen by
  the test and recorded in the contract. They are placeholders and carry no policy.
- Size for tests: 500 concurrent sessions, 100,000 users, 10 GB.
- Email: a stub only. English only.

## 8. Out of scope
Native mobile, offline use, payments, health data, push and SMS, real hosting, region and legal
review, real client data.
