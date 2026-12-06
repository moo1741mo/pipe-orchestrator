# Breach runbook (rule 10 of the data classification policy)

Status: **draft, awaiting the owner's signature.** Referenced by
`01-data-classification.md` rule 10.

A breach here means confidential content reached something that is not cleared for
it: a free-tier provider, a hosted tool on a free plan, a public paste, or a
channel outside the one the owner named.

1. **Stop.** Disable the provider row with the owner command, stop the pipeline,
   and do not re-run the stage. A re-run sends the content again:

   ```
   pipe policy set-provider-status <provider id> disabled --owner "<your name>" --reason "breach: <what was sent, to where>"
   ```

   That is the same command the owner uses for any other policy change: it
   records who asked and why, and leaves an audit event. Nothing else switches a
   provider off, and editing the row by hand leaves no record of the decision.

   After a disable, the seed refuses to re-certify the provider and bundle builds
   fail against it until the fixture is changed to match, which is deliberate: the
   pipeline does not quietly go back to a provider that was switched off during an
   incident. Re-enabling it is a separate owner decision with its own reason.
2. **Contain.** Revoke the key or token that was used, remove the paste, and turn
   off any integration that could send more.
3. **Record.** Write the incident down before anything else: project, class, what
   was sent, to whom, when, which attempt and which artifact versions. The
   `event_log` rows and the bundle's source tree identify the exact content.
4. **Tell the owner.** The owner decides what the client is told and whether the
   provider's own incident process applies. Nothing is deleted to tidy up: the
   evidence is the record.
5. **Repair the rule.** Add the missing check to the provider row, the router, or
   the canary test, and record it as a defect against this pipeline with a test
   that fails before the fix.
