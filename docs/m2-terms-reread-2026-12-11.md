# Provider terms, read on 11 December 2026

Working note, not yet the record. `docs/00-m0-decisions/02-provider-terms.md` is the record the
terms gate reads (`src/pipe/terms.py`), and the `provider_terms` rows are bound to it by
`record_path`, `record_commit` and `record_sha256`. This note holds what the providers' own pages
said today, so the next change can write the rows from a read that happened rather than from a
memory of one. It does not replace that record and nothing reads it.

Read on 11 December 2026, from the providers' own pages.

## Groq: https://console.groq.com/docs/your-data

Read 2026-12-11. Page title: "Your Data in GroqCloud".

- Retention, inference: "By default, Groq does not retain customer data for inference requests."
- The two exceptions the page names: features that require retention to function (batch jobs,
  fine-tuning, LoRAs), and platform reliability, "e.g., to troubleshoot system failures or
  investigate abuse".
- The retention that does happen: "These logs are retained for up to 30 days, unless legally
  required to retain longer." Batch input and output files: "retained for 30 days unless deleted
  earlier by the customer." Fine-tuning weights and datasets: "retained until deleted by the
  customer."
- The control: "All customers may enable Zero Data Retention (ZDR) in Data Controls settings. When
  ZDR is enabled, Groq will not retain customer data for system reliability and abuse monitoring."
- Usage metadata is always collected and "does not contain customer inputs or outputs".
- Data location: GCP buckets in the United States.

Training is not stated on that page. The training position used in the existing record comes from
Groq's services agreement, https://console.groq.com/docs/legal/services-agreement, and that page was
not re-read today. Until it is, the training clause for groq stays as record 02 has it and this note
does not restate it as read today.

## OpenRouter: https://openrouter.ai/terms

Read 2026-12-11. Terms of Service.

- Training, section 6.1: "Some Models may store or train on your Inputs for improving their own
  large language models and may allow you to opt-out of model training, as described in their Model
  Terms. Where possible, OpenRouter has opted out of model training with the Models it uses." The
  same section says OpenRouter "is not liable for errors or misrepresentations made in any Model
  Terms" and that the reader is "encouraged to review Model Terms yourself as needed".
- Prompt logging, section 6.2: logging is opt-in, and opting in grants a "worldwide, perpetual,
  irrevocable, non-exclusive, royalty-free, fully paid right and license" to host, store and use
  User Content, including licensing or selling it "in anonymized form". It is not enabled by
  default and must not be enabled for this project.
- Retention, section 6.3: "Retention periods for User Content stored under this Section 6.3 vary by
  feature and are described in the applicable feature documentation." Uploaded files through the
  Files API "until you delete them or close your account".
- The per-model position is the one that governs training, and it lives in each model's own terms,
  not in OpenRouter's. So a data-class decision for an OpenRouter model is a decision about that
  model, which is why the model rows carry their own terms (migration 0026, R9-13).

## Gemini: not read today

https://ai.google.dev/gemini-api/terms was requested and the page returned a title but no readable
body to this tool. No date is recorded for it and nothing is claimed about it. Gemini is implemented
and nothing else in this tree: no registry row, no activation, so no activation depends on its
terms.

## What this leaves

The two activated providers' rows in `provider_terms` are still bound to record 02 as it stands. The
next change writes the rows from this read, which means a dated revision of record 02 and re-binding
`record_commit` and `record_sha256` on the rows that name it, and re-reading the Groq services
agreement so the training clause is recorded from today rather than carried forward. That is a
change to a record the activation gate reads, so it is its own commit with its own tests, not a
paragraph appended to this note.
