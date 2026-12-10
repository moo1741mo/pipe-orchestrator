# Known unknowns, and a defect class worth naming

Two entries from the round-24 follow-up work. Both are here because the alternative was a
quiet closure, and a quiet closure is how a green tree stops meaning anything.

## The canary hang: did not reproduce, cause unproven, closed as unexplained

The handoff carried a report that the M2 step 7 canary stalled when the dial worker's transport
construction list was added to its result dictionary. I could not reproduce it at either tip.

- At a9dccce (branch round-24-dormant-transport) with the change in place, the whole canary file
  runs green in 46s and the worker exits cleanly.
- At 06188d8 (branch round-24) with the same change applied to that tip's worker, scenario 2 runs
  green in 23s.

The change is identical in both: capture `len(transport_mod.CONSTRUCTIONS)` before
`execution.run`, and write the slice into the result dict before the result file is written. The
worker's transport list holds `(provider_key, bound)` pairs, which are JSON-safe, so nothing in
the shape explains a stall.

What I did not prove: why it stalled where it was reported. The most likely cause is the
environment rather than the code, since that run's sandbox killed detached children and a killed
worker looks exactly like a hang from the test's side. That is a guess and it is labelled as one.

Status: closed as **unexplained**, not fixed. If it reappears, the first read is whether the
worker process was killed rather than waiting, which the run directory's `worker.stdout` and the
trace both answer.

## Defect class: the boundary held by making the provider unusable

The gemini adapter declared no endpoint. `execution` binds the transport from
`getattr(adapter, "endpoint", None)`, so a gemini transport was refused as unbound and the adapter
could never dial a single call. Every boundary test passed: no unbound call was ever made, no
credential was ever sent to the wrong host, nothing leaked. The provider was simply dead.

That is the same family as a test that passes for the wrong reason, and it is worth naming
because it is invisible to a suite that only asks "did the boundary hold". The question a boundary
test has to ask is "did the allowed path still work", and it has to be asked on the shipped
adapters rather than on a fixture.

The fix declares the host, and the tests hold both halves: each shipped adapter declares the
literal endpoint and credential variable the test carries, and a shipped adapter's endpoint
produces a bound transport rather than an unbound refusal. Removing the endpoint attribute fails
both, which is the pre-fix state exactly.

## Defect found and fixed: the UI's own control inside the answer container

**What happened.** The browser worker read an architecture answer that was complete and valid, and
the parse failed on it. The answer container's `innerText` ends with a control the UI appends of
its own, "Do you like this personality?", so `json.loads` on the whole block raised
`Extra data: line 759`.

**Why it mattered.** A driver that treats a failed parse as "no answer" would have retried a stage
that had already succeeded, spent a second call, and left two answers behind for one stage. Worse
if it had written the block out as the answer: the bundle would have carried a complete JSON
object followed by English, and the corruption would have shown up later as a malformed artifact
rather than as a parse error at the point of the mistake.

**The mechanism.** The answer's text is not the container's text. The worker now cuts the first
balanced JSON object out of the block, counting braces and skipping braces inside strings, and
validates that object before calling the stage answered. The page text is kept beside it either
way, so what the UI actually said survives the fix.
