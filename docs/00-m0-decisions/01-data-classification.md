# M0.1 Data classification policy

Status: **draft, awaiting the owner's signature.** Plan section 3.4.

Three classes. A project's class is set at creation and never changes; to change
class you create a new project. The database enforces this with a trigger, and
the router refuses any model whose provider is not cleared for the class.

| Class | What it is | May run on | Never runs on |
| --- | --- | --- | --- |
| `synthetic` | Invented sample projects, fixtures, the golden project | free tiers, paid, self-hosted | nothing forbidden |
| `public` | Material that is already public and stays public (open-source docs, published specs) | free tiers, paid, self-hosted | nothing forbidden |
| `confidential` | Real client requirements, designs, schemas, contracts, code | a paid model under no-training / zero-retention terms, or a self-hosted model | any free tier, any hosted tool on a free plan (CI, error tracking) |

Rules that come with the table:

1. **Redaction is not a loophole.** Requirements, schema and contract reveal the
   client's business even with names removed, so redacted client content stays
   `confidential`.
2. **Free tiers get `[synthetic, public]` only.** That is set by hand on the
   provider row after reading the provider's current terms, with the URL and the
   date recorded in `terms_checked_on`.
3. **Boundary canary.** A `confidential` project with only free providers enabled
   must end in `waiting_capacity` with zero outbound calls, verified at the
   network layer, not only in logs. It runs in CI on every router release.
4. **Defense in depth.** Confidential work runs in a separate process pool whose
   egress allowlist contains only the hosts of providers cleared for
   `confidential`. A routing bug then fails closed at the network.
5. **Until the pilot (M10), every project in the system is `synthetic` or
   `public`.** The `confidential` class exists in the schema and is exercised
   only by the canary test.

6. **Derived artifacts inherit the class.** Gate output, coverage and mutation
   reports, repair briefs, review bundles and prompts quote requirements, code and
   test output, so they are `confidential` whenever their project is. Summarising a
   confidential artifact does not lower its class, and a bundle keeps its class when
   it is copied off the machine.
7. **Synthetic means invented.** Synthetic content is written for the test, never
   copied, renamed or sampled from a real client project. A real project with the
   names removed is `confidential` under rule 1, so it cannot be re-labelled
   `synthetic` to reach a free tier.
8. **Where a review bundle may be pasted.** A bundle of a `confidential` project is
   pasted only into the private channel the owner named for it (the owner's own chat
   with this pipeline, or the owner's private workspace). Never into a public gist,
   a shared document, a ticket, a chat with a third party, or a tool on a free plan.
   `synthetic` and `public` bundles may be pasted wherever the owner asks.
9. **Who may change a class, and re-checking terms.** `allowed_data_classes` on a
   provider row is edited by the owner only, by hand, after reading the provider's
   live terms page, and the date is recorded in `terms_checked_on`. Terms are
   re-read when the provider announces a change and at least every 90 days; a
   provider past that date is treated as not cleared until it is re-read. That
   re-check is manual until GG-09 (M2), because the system does not enforce it:
   nothing here refuses a provider whose `terms_checked_on` has gone stale, so the
   owner is the one who keeps the date honest. In release 1, "owner only" means
   "recorded as the owner's decision", not access control: the owner string on a
   `pipe policy` command is a free-text field, and nothing stops another caller
   from writing it (plan 2.2 ships no operator permissions).
10. **Breach runbook.** If confidential content reaches a provider that is not
   cleared for it: stop the pipeline, follow `docs/00-m0-decisions/07-breach-runbook.md`,
   and record the incident before any further run.

Signature: ______________________  Date: ____________

## Rule 8: the private channel

Rule 8 refers to the private channel the owner named. This decision is signed on that
naming (M1 review, M0.1):

    Private channel for confidential work: the owner's private Telegram chat with this pipeline, and his own private workspace for confidential files, never a public place.

The choice was delegated to the build side by the owner and is recorded, with its provenance,
in `docs/00-m0-decisions/09-owner-decisions-2026-12-07.md`. Nothing else in this document
depends on it.
