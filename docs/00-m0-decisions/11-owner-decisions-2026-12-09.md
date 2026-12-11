# Owner decision: the Groq provider is activated for M2 step 10, 9 December 2026

This is the owner's decision, recorded in his name from his own message. It is not the build
agent's choice and not the reviewer's.

## The evidence

- Channel: Telegram, the owner's own line, chat 924723372.
- The question he answered, sent 2026-12-09 at 12:09:06 EET, verbatim:

  > اللي واقف بيا: تشغيل أول بروفايدر مجاني محتاج جلسة على حسابك على Groq. تحب أدخل عليه وأشغّله؟

  ("What is blocking me: running the first free provider needs a session on your Groq account.
  Do you want me to go in and run it?")
- His answer, Telegram message 83753739, sent 2026-12-09 at 12:10:15 EET, verbatim:

  > ايوه كمل بقا مع ChatGPT للاخر متفضلش مستني

  ("Yes, go ahead then, with ChatGPT to the end, don't keep waiting.")

The question named Groq and asked whether to go into his account and run it. His answer is the go
for that question, given without a condition attached to the provider.

## The decision as recorded

Groq, and only Groq, is activated as the provider for M2 step 10, on these terms:

1. One dedicated API key for this project, named `pipe-orchestrator`, created in his own Groq
   account (`moo1741mo@gmail.com`, organization "Personal", project "Default Project") on
   2026-12-09 at 12:11 EET, with no expiration. The account is on the Free plan, marked "Current
   Plan" at $0; there is no card on it, no paid plan and no credit purchase.
2. The key's value lives in the owner's vault, as the login `Groq API key (pipe-orchestrator)`
   (username `pipe-orchestrator`). It is referenced here by name only. It is not in this
   repository, not in this record and not in any file the pipeline tracks.
3. Data classes: `synthetic` and `public` only. No real client data goes through a free tier.
4. Zero Data Retention: **Inference APIs ZDR** is enabled in the organization's Data Controls as
   of 2026-12-09 at 12:14 EET, which stops inputs and outputs being stored for reliability and
   compliance. **Global ZDR** is left disabled on purpose, so that it stays inference-only and
   the platform features that need storage are not silently switched off.
5. Free-tier limits, read from the account's own Limits page on 2026-12-09 at 12:12 EET and
   measured against the API on the same day, for `openai/gpt-oss-120b` and `openai/gpt-oss-20b`
   and `qwen/qwen3.8-27b`: 30 requests per minute, 1,000 requests per day, 8,000 tokens per
   minute, 200,000 tokens per day. The tokens-per-minute figure is also a hard ceiling on a
   single request: a 12,095-token request was refused with HTTP 413, while a 7,519-token request
   succeeded. A milestone therefore cannot be sent in one prompt on this tier.
6. Provider terms: `docs/00-m0-decisions/02-provider-terms.md`, read 8 December 2026, which is
   inside the 90-day freshness window, and which carries the Zero Data Retention sentence quoted
   from Groq's own page.

## Provider terms, verified from the live pages on 2026-12-09

Read in this session rather than carried over from an earlier record. Each quote is verbatim, with
the page it came from and the date it was read.

Groq Services Agreement, `https://console.groq.com/docs/legal/services-agreement`, page header
"Last Modified: June 22, 2026", section 4.2 "Inputs and Outputs":

> For clarity, Groq is not permitted to use Inputs or Outputs for training or fine-tuning any AI
> Model Services or other models, unless explicitly granted permission or instructed by Customer.

> Groq does not access, use, store, or retain Inputs or Outputs except as necessary to provide the
> Cloud Services, in accordance with the Customer's permission or instruction, comply with
> applicable law, ensure the reliable operation of the Cloud Services, or confirm Customer's
> compliance with the AUP. Eligible Customers may enable Groq's zero data retention setting in the
> Console to prevent access by Groq to Inputs and Outputs for the purposes of ensuring reliable
> operation of the Cloud Services or compliance with the AUP.

So the training commitment is contractual, and it lifts only if the owner grants permission or
instructs it. That is stronger than a policy sentence saying the provider does not train on
customer data.

Retention, from the account's Data Controls page, `https://console.groq.com/settings/data-controls`,
read 2026-12-09:

> Starting October 15, 2025, Groq may store inputs and outputs for up to 30 days, strictly for
> purposes of maintaining system reliability and compliance. Enable to opt out of storing input and
> output data.

The same page, read the same day, shows **Global ZDR** disabled and **Inference APIs ZDR** enabled.
Inference input and output are therefore opted out of the 30-day reliability storage, and the
platform surfaces that need storage stay switched on.

### Standing condition on future work

ZDR is on for inference only. If the pipeline ever sends client text through a surface that is not
an inference call, such as batch, files or the playground, that surface sits outside the opt-out and
stores input and output for up to 30 days. Before any such surface touches client text, re-read
`https://console.groq.com/settings/data-controls` and either enable **Global ZDR** or record why the
surface is not used. This is a condition on future work, not a fact about today.

### Per-model terms

Section 4.1 makes the AI Model Terms control over this agreement for each model.
`https://console.groq.com/settings/model-terms`, read 2026-12-09, lists two models requiring
acceptance, both Canopy Labs audio models. Neither `openai/gpt-oss-120b` nor `qwen/qwen3.8-27b` is
listed, so no per-model acceptance gates this path.

## The live key, and the two that are dead

The live key is pipe-orchestrator-3, ending ESeu, created 2026-12-09, in the organization "Personal" under "Default Project". Its value lives in the owner's vault, as the login Groq API key (pipe-orchestrator). During activation a second copy existed in the build agent's own sandbox at var/secrets/groq_api_key.env, which src/pipe/secrets.py reads as a local fallback when GROQ_API_KEY is not set in the environment; that copy is throwaway and the tree itself carries no credential. The value is not in this repository and not in this record.

Of the two places the value has existed, the vault is the durable one and the sandbox file is not. A sandbox's var/secrets dies with the sandbox, and the Groq console displays a key's value once, at creation, and never again, so the vault login is the only place the live value can be read from. Reading it back is a deliberate step rather than an automatic one: the vault never returns a stored secret to anyone, including the owner, so a fresh environment obtains the key with the vault's write-file action, which copies the value into a private file (mode 0600) at a path the vault chooses inside that sandbox, for example /home/sandbox/.vault/<item>/password. That path is not one the pipeline reads: src/pipe/secrets.py takes GROQ_API_KEY from the environment first and otherwise reads var/secrets/groq_api_key.env. The deploy step is therefore to export that file's value as GROQ_API_KEY, or to write it into var/secrets/groq_api_key.env (mode 0600) before the run. The owner approves sandbox use for that login the first time a real run needs it, and not before. After that approval, re-materialising the key in a new environment is a deploy step.

Two earlier keys existed and are revoked, so a reader who meets them in an old transcript is
looking at dead credentials: `pipe-orchestrator`, ending `ajbX`, created earlier the same day and
revoked at 14:40 EET after its value had appeared in a stored transcript, and `pipe-orchestrator-2`,
ending `rTyo`, created and revoked inside the same rotation for the same reason. The account's keys
page at 14:40 EET listed only the owner's own key `GHJFJK`, which is untouched, and the live
`pipe-orchestrator-3`.

## What this decision does not do

- It does not activate a second provider. Gemini and OpenRouter stay dormant; the router selects
  only from this allowlist and never falls back.
- It does not approve any paid tier, any credit purchase, or any card being added.
- It does not permit real client data on this tier, whatever the limits turn out to be.

## What the first calls actually returned

The numbers below are the evidence of the first live calls through the pipeline's own execution
path, read from the raw response bytes by the build agent at 15:20 on 2026-12-09. The raw bytes
lived in the activation sandbox and were not carried into this tree, so what follows is what they
showed rather than a file a reader can open here.

- 2026-12-09T13:20:01Z, model `openai/gpt-oss-120b`, `max_completion_tokens` exactly 1500, a
  stage-shaped prompt: `finish_reason` stop, 974 characters of content, `completion_tokens` 359 of
  which 155 were reasoning.
- 2026-12-09T13:31:22Z, model `qwen/qwen3.8-27b`, through the adapter's own `prepare` and `parse`:
  200, valid schema JSON, `prompt_tokens` 97 and `completion_tokens` 153, no reasoning key in the
  message object and no `completion_tokens_details` in usage.

Raw provider captures are to be committed under `docs/evidence` in the next unit, so that a
number like the ones above can be checked against bytes in the tree rather than against a report.
