# M2 step 10: provider recommendation

Written 9 December 2026, 15:00 EET, by the provider-pick task agent, for the pipe-orchestrator record.
Status: recommendation only. Nothing created, no account opened, no key generated or stored.

Pick: **Groq**, as the single activated provider, with Gemini and OpenRouter dormant.
Model arm recommended for the benchmark: **qwen3.8-27b with reasoning off**, with gpt-oss-120b as the second arm where the daily cap allows.

---

## 1. The three candidates, as the record has them

| Provider | Where it sits in the record |
| --- | --- |
| Groq | ruled for the single activation slot, on contractual grounds |
| Gemini | not selected |
| OpenRouter | not selected |

Sources for the set: the terms table in `docs/00-m0-decisions/02-provider-terms.md` ("three rows, no activation"), and the step 8 closure line recording the reviewer's ruling: "Groq for the single activation slot on contractual grounds, Gemini and OpenRouter not selected". Both were read from the pipeline agent's transcript of the record, because the plan file and the closure record are not in this agent's workspace.

Note on what changed on 9 December: Groq is live end to end on the pipeline, gpt-oss-120b on the free tier, Zero Data Retention recorded, a dedicated key rotated and stored. So the question is no longer which provider can be made to work, it is whether this one carries the milestone, and on what constraints.

---

## 2. Recommendation and reasoning

Groq is the only one of the three where a free tier and a no-training promise exist together.

- Gemini's free tier fails the no-training requirement in Google's own words: unpaid quota is used to improve its products, human reviewers may read prompts and responses, and there is no opt-out short of attaching a billing account.
- OpenRouter does not train on inputs itself, but forwards them to upstream model providers whose policies differ, so no-training depends on an account setting that narrows the free pool, and the free pool is capped at 50 requests a day.
- Groq forbids training on Inputs or Outputs by contract, costs nothing, needs no card, and the account already exists on the free plan.

Weak points, stated plainly: the free tier's token-per-day cap is the binding constraint, so the benchmark must be sized to it; the catalog is open-weight models only, with gpt-oss-120b as the production model and qwen3.8-27b as a preview model that Groq says may be discontinued at short notice; and Arabic quality is unproven on this pipeline.

---

## 3. Terms, verified from the providers' own pages

All pages read 8 December 2026 unless marked.

### Groq

| Question | What the page says | Source |
| --- | --- | --- |
| Training on inputs/outputs | "Groq is not permitted to use Inputs or Outputs for training or fine-tuning any AI Model Services or other models, unless explicitly granted permission or instructed by Customer" (Services Agreement section 4.2, last modified 22 June 2026) | https://console.groq.com/docs/legal/services-agreement |
| Retention | Inference requests are not retained by default. Inputs and outputs may be logged for up to 30 days to troubleshoot reliability or investigate abuse. All customers may enable Zero Data Retention in Data Controls, which stops that logging and disables batch and fine-tuning. | https://console.groq.com/docs/your-data |
| How to disable retention | Data Controls, Zero Data Retention, organization-wide or per feature. Already enabled and recorded on this account. | https://console.groq.com/docs/your-data |
| Free plan limits | 30 RPM, 1,000 RPD, 8,000 TPM, 200,000 TPD per model for gpt-oss-120b, gpt-oss-20b and qwen3.8-27b | https://console.groq.com/docs/rate-limits |
| What the free plan excludes | Higher token limits, chat support, Flex service tier, batch processing, spend limits, audit logs | https://console.groq.com/settings/billing/plans |
| Card required | No. Free plan is $0, and the account was opened without a payment method | https://console.groq.com/settings/billing/plans |
| Data location | All customer data is retained in Google Cloud Platform buckets in the United States | https://console.groq.com/docs/your-data |
| Reasoning controls | gpt-oss supports reasoning_effort low, medium, high. Qwen 3.8 27B additionally supports none (no reasoning tokens) and default (returns no reasoning tokens on Groq). Default max_completion_tokens is 1024, which the docs warn "may be too low for complex reasoning". | https://console.groq.com/docs/reasoning (read 9 December 2026) |

### Gemini

| Question | What the page says | Source |
| --- | --- | --- |
| Training on inputs/outputs | Unpaid Services: Google "uses the content you submit to the Services and any generated responses to provide, improve, and develop Google products and services and machine learning technologies", and "human reviewers may read, annotate, and process your API input and output". Paid Services: prompts and responses are not used to improve products. (Effective 23 March 2026) | https://ai.google.dev/gemini-api/terms |
| Retention | Paid: logged "for a limited period of time, solely for detecting and preventing violations of the Prohibited Use Policy". Unpaid: no stated period. Tuning content is retained with the tuned model. | https://ai.google.dev/gemini-api/terms |
| How to disable training | Only by moving to a paid Service, which needs an active billing account. There is no opt-out on unpaid quota. | https://ai.google.dev/gemini-api/terms |
| Free tier limits | Per model. The pricing page marks each model's free tier and states whether content is used to improve products; several current models are not available on the free tier at all (Gemini 4 Carbon, Argon, Neon, Omni Flash). | https://ai.google.dev/gemini-api/docs/pricing and https://ai.google.dev/gemini-api/docs/rate-limits |
| What the free tier excludes | Grounding with Google Search and Google Maps, paid-only models, and any protection from training use | https://ai.google.dev/gemini-api/docs/pricing |
| Card required | Not for the free tier, but billing is what buys the no-training terms | https://ai.google.dev/gemini-api/terms |
| Data location | No region pinning on the Gemini API; paid data "may be stored transiently or cached in any country in which Google or its agents maintain facilities". Egypt is a supported region for the API. | https://ai.google.dev/gemini-api/terms and https://ai.google.dev/gemini-api/docs/available-regions |

### OpenRouter

| Question | What the page says | Source |
| --- | --- | --- |
| Training on inputs/outputs | "OpenRouter does not use your Inputs or Outputs for model training." Upstream model providers may, depending on their own terms. | https://openrouter.ai/privacy (last updated 2 December 2026) |
| How to disable training | Account settings set whether routing to providers that may train is allowed, with separate settings for paid and free models. Opting out means OpenRouter will not route to providers that train. Data policy filtering and Zero Data Retention routing are also available per request or in settings. | https://openrouter.ai/docs/features/privacy-and-logging |
| Retention | Provider-dependent; ZDR routing available; OpenRouter keeps ad and analytics records up to 24 months, and uploaded Files until deleted. | https://openrouter.ai/privacy |
| Free tier limits | Free models: 50 requests a day, or 1,000 a day once at least 10 credits have been purchased. Free models are described as "usually not suitable for production use". | https://openrouter.ai/docs/faq |
| Card required | Not for free models. A card is needed to buy credits, which carry a 5.5% fee with a $0.80 minimum. | https://openrouter.ai/docs/faq |
| Data location | No region control; requests go to whichever provider serves the model. | https://openrouter.ai/privacy |

---

## 4. Quota arithmetic

Printed free-tier caps, per model, at the organization level: 30 RPM, 1,000 RPD, 8,000 TPM, 200,000 TPD.

The measured behaviour needs care, because a first reading of it was wrong. A truncated call's reasoning is censored at the budget, so it is a floor and not a measure of need. But the model does not spend every budget it is given: gpt-oss-120b at max_completion_tokens exactly 1500, on a stage-shaped prompt, returned finish_reason stop with 974 characters of content and 359 completion tokens of which 155 were reasoning, finishing with two thirds of the budget unspent (captured 2026-12-09T13:20:01Z). Reasoning fills the budget only when the budget is too small to finish thinking: at 200 and 240 it hit the wall, at 1500 it stopped on its own.

So the cost rule is that a completed call costs prompt tokens plus its measured completion tokens, and max_completion_tokens is the worst case for a call that gets cut, not the cost of every call. The table below uses the worst case throughout, which makes it a floor on the number of calls a day rather than an estimate.

| Prompt tokens | max_completion_tokens | Cost per call | Calls per day at 200,000 TPD |
| --- | --- | --- | --- |
| 1,000 | 4,096 | ~5,100 | ~39 |
| 1,000 | 1,024 | ~2,024 | ~98 |
| 4,000 (pipeline bundle) | 1,500 | ~5,500 | ~36 |
| 1,000 | 300 answer, reasoning off (qwen) | ~1,300 | ~150 |

Every row in this table is the worst case, so the calls-per-day column is a floor: the fewest calls the daily token quota allows, not the number to expect from a call that finishes on its own.

Reading of the table: requests per day is never the binding limit, tokens per day is. 200,000 tokens is 25 minutes of saturated generation. A 30 to 40 case benchmark per model per day fits; a 100 case sweep does not fit in one day on gpt-oss-120b at a 4K budget.

Empty answers with a small budget are a floor problem, not a model failure. Set a floor of about 1,500 to 2,000 on gpt-oss, and check finish_reason, because a length stop means reasoning consumed the budget before the answer began.

The cheap arm is qwen3.8-27b with reasoning off (reasoning_effort none, or default which returns no reasoning tokens on Groq). Same cap, roughly 150 calls a day instead of 40. For a quota-capped bake-off that is the difference between a 40 case set and a 150 case set.

---

## 5. Arabic evidence

Measured evidence is indirect and dates from the model's release:

- gpt-oss-120b averages about 74.5% across the nine ArabicMMLU subsets, against about 58% for gpt-oss-20b, and 87.4% on ILMAAM, in a zero-shot multiple-choice evaluation published 18 August 2025: https://huggingface.co/blog/Omartificial-Intelligence-Space/gpt-oss-eval-on-ilmaam-benchamrks
- Community reports on the model's own discussion page describe weak Arabic and Persian generation next to Gemma and Aya, dated 5 August 2025: https://huggingface.co/openai/gpt-oss-120b/discussions/19

Interpretation: Arabic knowledge looks adequate; Arabic writing is the risk. The product needs Egyptian Arabic generation and Arabic requirements comprehension, so this must be measured, not assumed. The measurement fits in a few dozen calls: one small Arabic set through gpt-oss-120b and through qwen3.8-27b with reasoning off, scored on the same rubric.

If both Groq models fail that set, Groq fails, and the replacement is a paid path: Gemini's paid tier, where prompts are not used to improve products, or OpenRouter routed to a non-training provider with credits purchased. Both need a card and both spend the owner's money, so that decision is his.

---

## 6. Two record corrections

1. The record says Groq's four quota figures are not on its rate-limits page. That is no longer true: the page prints 30 RPM, 1,000 RPD, 8,000 TPM and 200,000 TPD today (read 8 December 2026). It also calls them the Developer plan's base limits, while the models page prints 250K TPM and 1K RPM for the same models on the Developer plan (https://console.groq.com/docs/models). The two pages disagree, so treat the smaller figures as the floor to plan against and the account's own Limits page as authoritative.
2. The reasoning controls that make the cheap arm possible are documented at https://console.groq.com/docs/reasoning (read 9 December 2026), not in the terms table. The record should cite them where it states per-call cost.

---

## 7. Provider decision versus model decision

The provider decision and the model choice are separate rows, and the difference matters for the record.

- **Provider activation** is the owner's. It is what his one-line yes creates: one provider activated, the other two dormant, recorded in the activation record with his dated message.
- **Model choice** sits inside that decision. The M2 step 1 schema already separates provider, provider terms, model, stage pin and attempt. A model change is a stage pin change on an activated provider, recorded as its own row, and each attempt already records the serving model immutably (step 9). It needs no second owner message, and it is authorised by the activation plus the provider's terms record.

Two conditions keep a model swap from looking like a provider change later:

1. The model row carries its own terms or licence reference, checked on the console's Model Terms page, since an open-weight model can carry its own terms separate from the provider's services agreement.
2. The pin names the fallback. qwen3.8-27b is a preview model that Groq says may be discontinued at short notice, so the pin states gpt-oss-120b as the production fallback, and the record states that a move between the two is a model change, not a provider change.

A move to Gemini or OpenRouter is a provider change, needs its own activation record, and needs his words again.

---

## 8. The question asked of the owner

"أثبّت Groq كمزوّد واحد للخطوة ١٠، وأول تجربة على مشروع وهمي، وGemini وOpenRouter يفضلوا مقفولين؟ أيوه ولا لأ."

His earlier yes (message 77523207, received 10:06:33am on 8 December 2026, answering the ask in message 77489706) covered opening the Groq account and accepting the agreement only. This line is what names the provider for the activation slot. If the first live synthetic call is to be carried by the same answer, the sentence must say so; otherwise it stays the naming answer and the live call is brought separately.
