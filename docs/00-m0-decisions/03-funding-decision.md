# M0.3 Funding decision for production models

Status: **DECISION NEEDED FROM THE OWNER.** Nothing is purchased or signed up.

The plan is explicit (section 0.1): the production pipeline cannot run on free
tiers, because stages 1 to 9 all touch client material. If no paid or self-hosted
model is funded, the product cannot take real clients yet. It can still be built,
tested and dry-run on synthetic projects, which is what M0 and M1 deliver.

Three ways to satisfy it, cheapest first:

| Option | Shape | What it costs to start | Trade-off |
| --- | --- | --- | --- |
| A. Paid API on no-training terms | one provider account, per-token billing | usage-based, no commitment | easiest to start; per-project cost tracks token use; needs a card and a signed no-training agreement |
| B. Self-hosted open weights | a GPU box or a rented GPU, models run locally | hardware or hourly GPU rent | no third party ever sees client data; you carry ops, uptime and model quality |
| C. Hybrid (the plan's shape) | self-hosted open weights for volume, paid API on no-training terms for T1 stages; both cleared for `confidential` | both of the above | best boundary story, most moving parts |

Option C as the plan states it (section 0.1): the hybrid is self-hosted for the
bulk of the volume and a paid no-training API for the T1 stages, and **both** are
cleared for `confidential`. It is not "confidential on self-hosted only".

Recommendation: **A to start**, with the router already able to add B later as
another provider row (going live is a change of registry entries, not a redesign).
Choose A only if the no-training / zero-retention clause is acceptable to you and
to your clients' agreements.

Owner's decision: ______________________  Date: ____________
