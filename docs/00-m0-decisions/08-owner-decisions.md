# Owner decisions recorded so far

This page records decisions the owner actually made, and the ones still waiting for him.
It does not record the build agent's intentions, and a decision here is not a signature on
anything else.

## Recorded

**Human takeover of the m1_gate stage, 2026-12-06.** The owner authorised a level-2 human
takeover and the remaining M1 work: closing D-02, D-22, D-32, D-36, D-37, D-38, D-45 and the
minor D-20, D-24 and D-26, then one battery on one committed tree and an independent closure
review. The record is in the state machine as `stage.human_takeover` (event log id 21), actor
`owner:Muhammed Mustafa`, with the stage moving from escalated at level 1 to human_takeover at
level 2. It is an auditable attestation of the owner's decision. It is not proof of who typed
the command: `--by` is a free string and release 1 has no operator permissions.

## Waiting for the owner

**M0.1, the data classification policy.** The text is corrected, including the sentence that
the 90-day re-check is manual until GG-09 at M2 and that "owner only" means recorded as the
owner's decision in release 1, not access control. It needs his signature.

**M0.3, the funding decision.** This is his decision and does not depend on the code. Until it
is made, no provider may see confidential data and production models stay unfunded.

**M0.4, repo and versions.** The document now states the Python 3.10 position, its end-of-life
date and the dated move that has to exist before any confidential project. It needs his
signature.

**M0.2, the provider terms table.** Every term in it is still a placeholder, and the reviewer's
position is that it should not be signed now but at M2, once the terms have been read from the
live pages. This page records that as the reviewer's direction, not as the owner's decision:
the plan asks for the M0 sign-offs before M2, so deferring M0.2 is the owner's call, and until
he makes it the deferral is a stated gap rather than an approved change.
