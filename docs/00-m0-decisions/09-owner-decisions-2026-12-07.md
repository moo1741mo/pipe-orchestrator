# Owner decisions at the M0 gate, 7 December 2026

These are the owner's decisions, recorded in his name from his own message. They are not the
build agent's choices and not the reviewer's.

## The evidence

- Channel: Telegram, the owner's own line.
- His message: "ماشي" ("okay, go ahead"), sent 2026-12-07 at 10:20:33 EET.
- What it answers: the four-point recommendation list sent to him at 10:15 EET that same
  morning, which closed with "If you agree to all four, say 'ماشي' and I will record them and
  send them to ChatGPT for the final Gate E verdict."
- The list as sent, in the original Arabic, then in English:

1. "وقّعها زي ما هي، مفيش فيها حاجة ضد مصلحتك."
   Sign it as it is; there is nothing in it against your interest.
2. "وقّعها بتاريخ انتقال واضح. أقترح أول مارس 2027 نبقى على نسخة مدعومة أمنيا."
   Sign it with a clear transition date. I suggest the first of March 2027 for being on a
   security-supported version.
3. "نستنى. لسه مفيش عميل حقيقي، ومصاريف الموديل تبدأ لما يبقى فيه شغل حقيقي يستاهل."
   Wait. There is no real client yet, and model costs should start when there is real work
   that warrants them.
4. "أجّلها لمراجعة M2، بشرط مفيش مزود يتفعّل قبل ما الشروط تتقرا. وده محتاج استثناء رسمي من
   شرط إن كل M0 يتوقّع قبل M2، وأنا هرسجله استثناء مش توقيع."
   Defer it to the M2 review, on condition that no provider is enabled before the terms are
   read. That needs a formal exception to the condition that all M0 items be signed before
   M2, and I will record it as an exception, not as a signature.

His single word agrees to all four, as the list asked.

## The decisions as recorded

M0.1, data classification policy: approved and signed as written, on the corrected text as it
stands at commit 38219ca293be2d603903eac74df857b7cbc7edbc, docs/00-m0-decisions/01-data-classification.md.

M0.4, repository layout and version pins: approved and signed, on the corrected text at the
same commit, docs/00-m0-decisions/04-repo-and-versions.md, with a dated transition position:
on a supported Python version by 1 March 2027.

M0.3, funding route: no paid model and no local-model commitment now. Stay on free tiers until
real client work needs more, then decide with real usage in hand.

M0.2, provider terms table: deferred to the M2 review, with no provider enabled and no
provider integration used until the actual terms have been read and written. The owner
authorizes a formal exception to the plan gate that requires all M0 items to be signed before
M2. It is recorded as an exception, not as a signature, and it does not sign the terms table.

## The private channel for confidential work, and how it was chosen

M0.1 is signed only once the private channel that confidential bundles may be pasted into is
named. The provenance of that naming, written the way it happened rather than as if the owner
had chosen the words himself:

- The build side asked him to name the channel.
- He replied "اختار دايما الافضل" ("always choose the best"), Telegram message 72123069,
  2026-12-07 at 10:48 EET, which delegates the choice to the build side rather than naming a
  channel himself.
- On that delegation the build side named the owner's private Telegram chat with this
  pipeline, with confidential files kept in his own private workspace and never a public
  place, and wrote that into `docs/00-m0-decisions/01-data-classification.md`, Rule 8.
- He was then shown that exact line and this section as written, and replied "yes",
  Telegram message 72176448, 2026-12-07 at 11:02 EET. So the wording is his as well as the
  choice of who would write it.

So the owner authorized the choice and the channel was named for him. That is what the
signature rests on, and this record does not say that he picked the channel himself.

## What this record does and does not say

It says the owner approved these four points and that his approval is his own message above.
It does not claim he read the two policy documents line by line; he approved them as they
stand, on the recommendation that they contain nothing against his interest.
It does not extend to anything else. It authorizes no spending, no paid model, no local model
commitment, no provider activation, and no change to the plan beyond the M0.2 exception above.
