# M0.2 Provider terms table

Status: **draft.** No provider account exists yet, so no terms have been read and
no provider is enabled. Every row below is a placeholder to be filled by hand
from the provider's live terms page before that provider is switched on.

The rule from section 3.4: free tiers are `[synthetic, public]` only; a provider
may see `confidential` only under a paid no-training / zero-retention agreement or
when self-hosted.

| Provider id | Kind | allowed_data_classes | terms_url | terms_checked_on | status |
| --- | --- | --- | --- | --- | --- |
| `gemini_free` | free tier | synthetic, public | TODO | TODO | not enabled |
| `groq_free` | free tier | synthetic, public | TODO | TODO | not enabled |
| `openrouter_free` | free tier | synthetic, public | TODO | TODO | not enabled |
| `paid_primary` | paid API, no-training terms | synthetic, public, confidential | TODO | TODO | not enabled |
| `selfhosted` | local weights | synthetic, public, confidential | n/a | TODO | not enabled |

`registry.json` in this repo seeds the local stub slots the pipeline actually uses:
provider `local-stub` with model `stub-author-v1`, provider `local-stub-critic` with
model `stub-critic-v1`, and provider `local-escalation-author` with model
`escalation-author-r4` (the M1 escalation author). Each row is marked
`"fixture": true` and carries a note saying no terms were read and no certification
run happened. They make no network calls; they replay recorded outputs from
`fixtures/stubs/`.

TODO (open, blocks M2): every `terms_url` and `terms_checked_on` above is still
`TODO`. Nothing in this table was read from a live page, and the stub providers in
`registry.json` are fixture rows, not cleared providers. Before any provider is
switched on: read its live terms, record the URL and the date, set
`allowed_data_classes`, and write the one-paragraph summary of the no-training and
retention clause into this file. Not needed until M2 enables a provider.
