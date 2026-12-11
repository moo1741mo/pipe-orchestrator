# 02 - Provider terms: what they say about data, retention and quota

M0.2 item, completed in M2 step 4. Three providers are implemented behind the adapter
interface. This document records what each provider's own published terms say about the data
that would be sent to it, what it retains, and what it limits. Nothing here activates a
provider: the activation allowlist stays empty until the owner names one, and this table is a
draft until his review is recorded (see the review record at the end).

Read on 7 December 2026, from the public pages listed, with no API call, no account and no key.
Quotations are verbatim from those pages. Where a figure is not published in readable form, the
cell says so rather than carrying a number nobody can check.

## The three rows

| | Gemini API | Groq | OpenRouter |
| --- | --- | --- | --- |
| Terms read | https://ai.google.dev/gemini-api/terms | https://console.groq.com/docs/legal/services-agreement and https://console.groq.com/docs/your-data | https://openrouter.ai/terms |
| Date read | 2026-12-07 | 2026-12-07 | 2026-12-07 |
| Allowed data classes in M2 | synthetic, public. Free tier only, and their own instruction is not to send anything confidential or personal. | synthetic, public. The terms do not forbid more, but M0.3 keeps M2 on free capacity. | synthetic, public. Model terms vary and are not OpenRouter's to promise. |
| Training on submitted content | Free tier: yes. "Google uses the content you submit to the Services and any generated responses to provide, improve, and develop Google products and services and machine learning technologies". Paid tier: no. "Google doesn't use your prompts ... or responses to improve our products". | No. Groq "is not permitted to use Inputs or Outputs for training or fine-tuning any AI Model Services or other models, unless explicitly granted permission or instructed by Customer". | Depends on the model behind it. "Some Models may store or train on your Inputs ... Where possible, OpenRouter has opted out of model training", and OpenRouter disclaims liability for errors in the model terms. |
| Human review of content | Free tier: yes. "human reviewers may read, annotate, and process your API input and output". Paid tier: prompts and responses are logged only to detect prohibited-use violations. | Not stated as a review of content. Temporary logs may be kept for reliability and abuse monitoring, and Zero Data Retention can be enabled to stop that. | Per model terms; OpenRouter's own terms do not promise review or its absence. |
| Retention | Paid: logged "for a limited period of time, solely for detecting and preventing violations of the Prohibited Use Policy". Grounding with Google Search stores prompts, context and output for 30 days; that feature is not used here. | Inference requests are not retained by default. Batch inputs and outputs 30 days, fine-tuning data until deleted, temporary logs up to 30 days; Zero Data Retention available to all customers. Customer data deleted within 30 days of termination. | Varies by feature and model; zero data retention and prompt logging are account settings. Uploaded files are kept until deleted or the account closes. |
| Quota and limits | "Rate limits depend on a variety of factors (such as your usage tier) and can be viewed in Google AI Studio"; the published tables cover the Live API and Decisions API models, not the text models. **Unmeasured, read at step 10**: the text-model free-tier RPM, TPM and RPD are shown in AI Studio for the project, not on the public page. | Published per model: `openai/gpt-oss-120b` 30 RPM, 1K RPD, 8K TPM, 200K TPD; `openai/gpt-oss-20b` the same; `qwen/qwen3.8-27b` 30 RPM, 1K RPD, 8K TPM, 200K TPD. The page states these are the base limits and that the exact per-organization limits are on the account's limits page. | No free inference quota: prepaid credits only, minimum $5 and maximum $25,000 per transaction, refunds of unused credits within 24 hours, platform fees non-refundable, cryptocurrency never refundable. |
| Who carries the risk of the output | The service is provided as is; the customer is responsible for its use. | "Customer ... are solely responsible for all use of the Outputs"; the customer indemnifies Groq for its Customer Data. | The customer indemnifies OpenRouter; output ownership follows the model terms. |
| Ownership of what comes back | Google's terms do not assign ownership of responses; they describe use, not title. | "Outputs are Customer Data" and the customer "retains all Intellectual Property Rights in Customer Data (including in Inputs and Outputs)". | "Your ownership rights in the Output are set forth in the Model Terms for each Model you use." |

## The clauses, as they are written

Quoted from the pages above on 7 December 2026. Nothing in this section is paraphrased.

Gemini API, unpaid quota:

> "When you use Unpaid Services, including, for example, Google AI Studio and the unpaid quota
> on Gemini API, Google uses the content you submit to the Services and any generated responses
> to provide, improve, and develop Google products and services and machine learning
> technologies, including Google's enterprise features, products, and services, consistent with
> our Privacy Policy."

> "To help with quality and improve our products, human reviewers may read, annotate, and
> process your API input and output. Google takes steps to protect your privacy as part of this
> process. ... Do not submit sensitive, confidential, or personal information to the Unpaid Services."

Gemini API, paid quota:

> "When you use Paid Services, including, for example, the paid quota of the Gemini API, Google
> doesn't use your prompts (including associated system instructions, cached content, and files
> such as images, videos, or documents) or responses to improve our products, and will process
> your prompts and responses in accordance with the Data Processing Addendum for Products Where
> Google is a Data Processor."

Gemini API, price changes:

> "Google may make changes to this pricing from time to time, effective 30 days after they are
> posted unless otherwise specified".

Groq, GroqCloud Services Agreement 4.2:

> "Groq does not access, use, store, or retain Inputs or Outputs except as necessary to provide
> the Cloud Services, in accordance with the Customer's permission or instruction, comply with
> applicable law, ensure the reliable operation of the Cloud Services, or confirm Customer's
> compliance with the AUP. ... For clarity, Groq is not permitted to use Inputs or Outputs for
> training or fine-tuning any AI Model Services or other models, unless explicitly granted
> permission or instructed by Customer."

Groq, Your Data in GroqCloud:

> "By default, Groq does not retain customer data for inference requests."

> "All customers may enable Zero Data Retention (ZDR) in Data Controls settings."

Groq, Services Agreement 8.1:

> "Customer retains all Intellectual Property Rights in Customer Data (including in Inputs and
> Outputs)".

OpenRouter, User Content:

> "Some Models may store or train on your Inputs for improving their own large language models
> and may allow you to opt-out of model training, as described in their Model Terms. Where
> possible, OpenRouter has opted out of model training with the Models it uses. ... You are
> encouraged to review Model Terms yourself as needed."

OpenRouter, fees and credits:

> "Currently, OpenRouter requires users to purchase Credits to make API calls and access the
> Service, with a minimum and maximum purchase amount of $5 and $25,000 per transaction,
> respectively. Once purchased, refunds for unused Credits may be requested within twenty-four
> (24) hours from the time the transaction was processed. ... the platform fees are
> non-refundable. Cryptocurrency payments are never refundable."

## What this means, without softening it

1. The free Gemini tier is not a neutral free tier. What is sent to it becomes training data
   and may be read by a person, and Google's own instruction is not to send anything
   confidential or personal. For this project that means synthetic and public data only, which
   is already M0.3's rule; it is now also the provider's own condition rather than only ours.
2. Groq is the only one of the three whose published terms say the model is not trained on the
   inputs and that inference requests are not retained by default, with a zero-retention switch
   available.
3. OpenRouter does not publish terms for the models it routes. Activating OpenRouter means
   accepting the terms of whichever model is behind it, which can change without OpenRouter's
   consent or ours. That is a governance problem, not only a legal one.
4. The paid Gemini tier changes the training position completely. That is relevant to the paid
   key the owner has said he will buy, and it is why the paid tier is a different decision from
   the free one rather than a bigger version of it.

## The slots in use today

The pipeline runs on the local fixture slots `local-stub` and `local-stub-critic`, which open no
network connection at all: every M2 test and every stage run so far uses them. The machine's own M1
gate stage runs on a third local slot, `local-escalation-author`, the escalation author recorded
against the round 4 verdict; it opens no network connection either. The three rows
above are the vendor providers implemented behind the adapter interface in M2. None of them is
activated, and the stage pins point at the local slots until the activation decision is made.

## Review record

This table is a draft written by the build side. It is not evidence that the owner read three
sets of provider terms, and it must not be read that way later.

- The owner delegated the choice of provider to the build side, on his own channel, in a message
  on 7 December 2026 at 10:48 EET (Telegram message 72123069). The exact wording of that message
  is not reproduced here and is unverified as a verbatim record; it is not quoted, and it is not
  authorization for any provider decision.
- The terms were retrieved and read on 7 December 2026 by the main agent and by the build agent,
  from the URLs above. The reviewer reads this table as part of the M2 bundle.
- On 7 December at 12:44 EET the main agent told him, in Arabic, the points that change a
  decision: that the free Gemini tier trains on what is sent to it and its terms instruct that
  nothing confidential or personal be sent; that Groq does not train on inputs or outputs and
  does not retain them by default; that OpenRouter inherits whatever model terms sit behind it;
  and that the paid Gemini tier changes the training position, since he has said he will buy a
  key. He answered "ماشي" (Telegram message 72588415, 12:44 EET).
- What that answer is: his acknowledgement of those four points, and his agreement that this
  table stands as the record of them for M2.
- What that answer is not: it is not a review of the three providers' terms, and it does not
  choose the provider for the single activation slot. Nobody should read this document later and
  conclude that he sat and read three sets of terms, and nobody should read "ماشي" as an
  activation decision.
- No provider row carries an owner review reference yet, because the review that names a provider
  has not happened. The terms gate requires owner_review_ref and owner_reviewed_on on the current
  row before a provider can be activated, so activation stays refused for all three.
- The build side's lean, recorded as a lean and not a decision, is Groq, on the data terms above.
  It is settled with the reviewer before step 10.

## TODO (open, blocks M2)

- The owner's review of this table is not recorded. He has been told the material points and
  acknowledged them, but no provider row carries an owner review reference, and the terms gate
  refuses activation without one.
- The provider for the single activation slot is undecided: three rows, no activation. (8 December 2026: the reviewer ruled Groq for that slot on the contractual grounds above. That sentence is kept as written, and the ruling is recorded here rather than swapped in. Activation is still refused for all three: no owner review reference sits on any row, so the terms gate still refuses.)
- The Gemini free-tier text-model quota numbers are unmeasured here and are read at step 10.

## Corrections, recorded 8 December 2026

Two cells in the table above are wrong. They are corrected here rather than edited in place, so
the record shows what was believed on 7 December and what is known now. Both corrections come
from the reviewer's own check of the providers' pages on 7 December 2026, not from this build
side.

**Groq, quota and limits.** The row gives four numbers as Groq's published per-model limits (30
requests per minute, 1,000 per day, 8,000 tokens per minute, 200,000 tokens per day). Those
figures are not on Groq's rate-limits page today. That page documents Developer-plan base limits
and points to the account's own limits page for the exact per-organization limits. The four
numbers must not be repeated as fact, here or in anything derived from this table. What can be
said is that Groq publishes a base rate limit and that the authoritative figure for an account
is on that account's limits page, so any quota statement about Groq is unmeasured until it is
read from the account at step 10. The rest of that row stands.

**What a free tier of that shape affords, in these terms.** If an account's limits are the
published 8,000 tokens per minute and 200,000 tokens per day, and a call uses the whole
per-request ceiling, then the day affords 200,000 / 8,000 = 25 such calls. A milestone is more
than 25 calls: nine stages, repairs, gate reruns. So M2 is provable end to end on this tier and
not buildable at pipeline scale on it. That conclusion does not depend on the exact figures,
because any free tier whose day budget is a few dozen full-ceiling calls lands in the same place;
the numbers are conditional here for the reason the paragraph above gives. A focused stage is what
makes a stage affordable: a 1,024-token answer at low reasoning effort with 800 tokens of measured
headroom leaves 8,000 - 1,024 - 800 = 6,176 tokens of prompt, which is a workable stage, where the
same ceiling with a 4,096-token answer and 3,000 tokens of headroom leaves 904.

**OpenRouter, quota and fees.** The row says OpenRouter has no free inference quota and that
calls require purchased credits with a $5 minimum. Both are wrong. OpenRouter has free model
variants: 50 free-model requests a day without purchased credits, 1,000 a day once 10 or more
credits have been bought, and a free-models router. Its card fee is 5.5 percent with a minimum of
$0.80. Unused credits can be refunded within 24 hours and platform fees are non-refundable, as
the row already says; the minimum purchase is not $5.

Source for both: Groq's rate-limits page and OpenRouter's limits documentation and FAQ, checked
by the reviewer on 7 December 2026.

Confirmed word for word on re-check, so nothing in the table changes: Groq's prohibition on using
Inputs or Outputs for training or fine-tuning any model without the customer's permission, Groq's
statement that Customer Data including Inputs and Outputs remains the customer's, and the
availability of Zero Data Retention in Data Controls.

## The ruling that settles the activation slot, 8 December 2026

The reviewer ruled on the single M2 activation slot: Groq, on contractual grounds rather than
quota, because its terms say the model is not trained on inputs or outputs, the customer keeps
ownership, and zero retention is available. Gemini and OpenRouter are not selected. Their
adapters stay in the tree, implemented and fixture-tested, and are not activated.

What that ruling does, and does not do. It settles which provider the activation decision would
name, so the question is not reopened in later legs. It does not activate anything: the allowlist
stays empty, no credential is stored for a dormant provider, and the terms gate still refuses
activation until an owner review reference and review date sit on the current row. Free tier
only; paid capacity is not authorized. Synthetic and public data only. Zero retention
eligibility is to be verified in the real account at step 10, not assumed from these terms.
Automatic fallback between providers is prohibited, and a quota limit parks the stage with a
documented limitation rather than upgrading or switching.

## What would make this table wrong

- A provider changing its terms after 7 December 2026. The freshness window in the code is 90
  days: an activation whose terms record is older than that is refused until the terms are read
  again.
- A model whose terms differ from the provider's. This applies to OpenRouter by design, and to
  any model a provider adds later.
- The quota figures: the Gemini free-tier text-model numbers are unmeasured here and are read
  at step 10, and Groq's page says the published table is the base and the account's own limits
  page is authoritative.

## Revision, 11 December 2026: the two activated providers re-read

The table above was read on 7 December 2026, before either provider was activated. This revision
records a fresh read of the two providers the allowlist now holds, groq and openrouter, done on
11 December 2026 from their own pages. Nothing above is deleted; this is what the pages say today
and what changed since.

Read on 11 December 2026, from the public pages named, with no API call and no key.

### groq: https://console.groq.com/docs/legal/services-agreement and https://console.groq.com/docs/your-data

Training, section 4.2 of the services agreement, read today: "For clarity, Groq is not permitted to
use Inputs or Outputs for training or fine-tuning any AI Model Services or other models, unless
explicitly granted permission or instructed by Customer."

Retention, the same section: "Groq does not access, use, store, or retain Inputs or Outputs except
as necessary to provide the Cloud Services, in accordance with the Customer's permission or
instruction, comply with applicable law, ensure the reliable operation of the Cloud Services, or
confirm Customer's compliance with the AUP."

Retention in practice, from the data page read today: "By default, Groq does not retain customer
data for inference requests." The retention that does happen is "up to 30 days" for reliability and
abuse logs, 30 days for batch files, and fine-tuning data "until deleted by the customer". Zero Data
Retention is available to all customers in Data Controls: "When ZDR is enabled, Groq will not retain
customer data for system reliability and abuse monitoring." Usage metadata is always collected and
"does not contain customer inputs or outputs". Customer data is retained in GCP buckets in the
United States.

### openrouter: https://openrouter.ai/terms

Training, section 6.1, read today: "Some Models may store or train on your Inputs for improving
their own large language models and may allow you to opt-out of model training, as described in
their Model Terms. Where possible, OpenRouter has opted out of model training with the Models it
uses." The same section says OpenRouter "is not liable for errors or misrepresentations made in any
Model Terms". The per-model terms therefore govern, which is why each model row carries its own
terms.

Prompt logging, section 6.2, and this is the sentence that matters to a client: logging is opt-in,
and opting in grants OpenRouter a "worldwide, perpetual, irrevocable, non-exclusive, royalty-free,
fully paid right and license" to host, store and use the content, including licensing or selling it
"in anonymized form". **The setting must stay off for this project, in every account and every
environment.** Opting in would turn every prompt this pipeline sends into content OpenRouter may
license onward, and no technical control here can take that back once it is on.

Retention, section 6.3: "Retention periods for User Content stored under this Section 6.3 vary by
feature and are described in the applicable feature documentation." Files uploaded through the Files
API are kept "until you delete them or close your account".

### gemini: not re-read

https://ai.google.dev/gemini-api/terms returned a title and no readable body to the reader used on
11 December 2026. No date is recorded for it here and nothing in this revision is a claim about
Gemini's current terms. Gemini is implemented and nothing else in this tree: no registry row, no
activation, so no activation depends on its terms.

### What changed since the table above

- Groq's training and retention positions are unchanged in substance, and are now recorded from the
  agreement as read on 11 December rather than carried from 7 December. The data page's retention
  specifics, the 30-day limits and the Zero Data Retention control, are recorded here for the first
  time; the earlier table carried the agreement's wording only.
- OpenRouter's training position is unchanged, and the prompt-logging licence in section 6.2 is
  stated here explicitly, with the requirement that the setting stays off. The earlier table did not
  carry that sentence.
- The data classes do not change: both providers remain synthetic and public only. Free tiers are
  not cleared for confidential material, and nothing in this revision widens that.
