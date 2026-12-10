# OpenRouter, free models only: the provider the pipeline runs on now

Date: 2026-12-10. This record supersedes the provider choice in
`docs/00-m0-decisions/12-provider-choice-2026-12-09.md` for the live route. It does not change the
model pin's reasoning about stage roles; it changes which provider serves them.

## What he decided, in his own words

Two messages from him on 10 December 2026, quoted as he sent them:

> طب انت معاك الاكونت سجل ب open router وشوف كل ال ai الفري اللي نقدر نشغل المشروع

(16:37 EET: sign in to OpenRouter and look at every free model we can run the project on.)

> انا عاوز اخلص المشروه كامل 100 في الميه مع chatgpt ب senior عشان نقدر نجرب بقا ونرفع المشروع

(16:44 EET: he wants the project finished completely, with a senior reviewer, so it can be tried
and shipped.)

The instruction is to run the project on OpenRouter's free models. Neither message mentions a paid
model, and he has refused spending before, so this record reads as free only, no card, no credits.

## What that binds

- **Free endpoints only.** Every model row this provider carries ends in `:free`, and the fallback
  list is `:free` too. A fallback array containing one paid id is billed when the free one is rate
  limited, which is the one way this choice could spend his money by accident.
- **No purchase, no credits, no upgrade.** The workspace spending limit is set to zero as a hard
  ceiling, and a run that needs paid capacity stops rather than buying it.
- **The free list is read from the provider, not remembered.** On 2026-12-10 the live model list at
  `https://openrouter.ai/api/v1/models` returned 11 models whose id ends `:free`, all of them with
  a context of at least 100,000 tokens and a prompt and completion price of 0. The pinned stage
  model is `meta/muse-ember-1.1:free` (1,048,576 tokens of context), which is the model two live
  calls already ran on at zero cost.
- **The account's own ceiling is 50 free requests a day and 20 a minute**, and failed attempts
  count toward the daily 50. A nine-stage run at worst case is 45 requests, so the day holds one
  run at worst case and no second one. A run that runs out stops and continues the next day; the
  pipeline is not narrowed to fit the quota.

## What this record is not

It is not a certification, an allowlist change beyond the one entry it names, or a claim that the
free tier is fit for confidential material. Some free endpoints retain prompts; the project's own
data classes stay synthetic and public, and nothing confidential goes through this route.
