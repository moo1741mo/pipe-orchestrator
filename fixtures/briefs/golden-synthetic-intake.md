# SYNTHETIC SAMPLE INTAKE BRIEF (test fixture, not a real client product)

Label: synthetic. Fictional organisation "Acme Ltd". No real client data, names or
credentials. Its only purpose is to exercise the pipeline end to end.

## A. Product direction (the scope the stages must build to)
- A multi-tenant web app for small organisations to keep a shared member and records list.
- Roles: Anonymous Visitor, End User, Tenant Admin, Support Agent, Platform Administrator.
- Screens already exercised in earlier runs: sign-in, password reset, tenant home, profile,
  members, records, export, deletion, support access, platform config, audit log, forbidden.
- Stack pair: frontend-react + backend-node.
- Core flows: sign in, manage members (Tenant Admin), create/edit/delete/search records,
  export own data, request deletion, support access by ticket, platform configuration.
- Non-goals: native mobile, offline, payments, health data, push/SMS.

## B. Test fixture assumptions (fixture-only; they set no product policy)
- Email + password sign-in, MFA optional.
- Launch size 500 concurrent sessions, 100k users, 10 GB.
- Hosting, region and legal posture are placeholders and out of scope for the test.
- Email is the only notification channel; the provider is a stub.
- English-only UI.

## C. Not decided here
Real product domain, real launch numbers, hosting, legal review. A real client would
supply these; the test does not.
