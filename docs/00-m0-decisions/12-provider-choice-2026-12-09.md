# The step 10 provider: Groq, with Gemini and OpenRouter dormant

Date: 2026-12-09. This record replaces the provider entry that was bound to
`docs/00-m0-decisions/11-owner-decisions-2026-12-09.md`, which carries his go-ahead for continuing
on ChatGPT and did not name which provider the build would use.

## What he decided, and what he left to us

Asked which provider step 10 should name, he handed the choice over rather than picking a name
(phone message 84589146, 2026-12-09 15:06):

> اختار الافضل مع ChatGPT

Pick the best with ChatGPT. It is the same shape as his earlier instruction that the choosing is
ours and the authorising is his: he authorised the work and delegated the comparison.

## The pick

**Groq is the provider for step 10.** Gemini and OpenRouter stay dormant: no account, no key, no
allowlist entry, no call.

The grounds are terms, not preference. The comparison, with its sources and the date each was read,
is `docs/00-m0-decisions/provider-terms-recommendation-m2-step10-2026-12-09-e74da3a3.md`. This
record cites that file and does not restate it, so the terms are read in one place and the reading
cannot drift apart from the decision.

Who decided what, so a later reader does not have to guess: the choice among the three was made by
the assistant, on that comparison, under his delegation at 84589146. The authorisation to build and
run on a free provider was his, given earlier and separately.

## What this does not authorise

- No spend. No card, no paid tier, no credit purchase, no Dev Tier upgrade. The captured refusal
  bodies carry an upgrade offer and nothing in this decision follows it.
- No second provider. Moving to Gemini or OpenRouter is a provider change, needs its own record and
  needs his words again.
- No live call from this record, no allowlist change for the dormant two, and no account opened on
  either of them.

## How the activation is bound

`fixtures/provider_activation.json` holds one entry, for `groq`, bound to this record by its sha256
and to the sentence above by exact text. `src/pipe/activation.py` proves the binding against the
commit that introduced the entry, and reports any later edit of the entry as drift.
