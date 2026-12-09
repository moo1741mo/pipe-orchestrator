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

## What this decision does not do

- It does not activate a second provider. Gemini and OpenRouter stay dormant; the router selects
  only from this allowlist and never falls back.
- It does not approve any paid tier, any credit purchase, or any card being added.
- It does not permit real client data on this tier, whatever the limits turn out to be.

## Where the evidence of the first call lives

The first live call through the pipeline's own execution path is recorded, with the request that
was sent, the provider's answer, its reported usage and the quota windows afterwards, in
`var/m2step10/activation-evidence.json`. That file is evidence, not source, and stays untracked so
that the measured tree and the commit that activates the provider are the same tree.
