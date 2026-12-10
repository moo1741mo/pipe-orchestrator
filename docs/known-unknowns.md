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

## The subprocess gate now names one non-git spawn, and asserts its shape

**What changed.** `scripts/inspect_call_paths.py` used to hold the invariant "the only subprocess in
`src/` is local git", with the allowed set `{activation.py, selfbundle.py}`. The browser adapter
(`src/pipe/adapters/browser.py`) runs a worker, so the set now also holds that one module.

**Why it is a loosening and why it is still narrow.** This is a widened invariant, not a bug fix,
and widening a gate quietly is how gates stop meaning anything. So the widening carries a second
clause that is computed from the syntax tree of that one file: exactly one subprocess call site, a
literal list argv, no `shell=` (or `shell=False`), `argv[0]` is `sys.executable`, and the worker
command is read from `PIPE_BROWSER_WORKER` through `os.environ` rather than written into the
source. Three plants were watched failing against it: `shell=True`, a hardcoded interpreter, and a
hardcoded command path.

**What the shape clause cannot tell you.** It cannot tell you what the worker program does once it
runs. The gate's job is that the pipeline has exactly one spawn site and cannot turn it into a
shell string or point it at a fixed program it did not read from the environment; it is not a
statement that the worker is safe. What the worker does is governed by its own declared identity
(`var/followup/tooling_identity.py`) and by the fact that it drives a page rather than a host.

**The remaining question, stated rather than hidden.** A subprocess is a way around the transport
boundary: the transport is the thing that dials a host and therefore demands an activation and a
quota reservation, and a spawned worker is not. The browser worker cannot spend money, because
there is no API key and no metered call; that is not the same as free, and "The browser route is not
free" below says what it does spend. If a future worker could spend money, the gate would need the
reservation to cover it, and this note is the pointer to that decision.

## The browser route is not free, and the exemption says so

`execution.run_browser` takes no quota reservation and builds no transport, and it used to say why
in a way that was too narrow: "nothing here can spend, so there is nothing to reserve." That
sentence is true of money and false about the cost. What the route spends is:

- the owner's plan allowance on a consumer chat account with hard message caps. Nine stages is nine
  messages, and a capped account is a route that stops working in the middle of a run. That count is
  a hand-run dev driver's, not a pipeline run's: with the reachability limit described in the next
  section, the pipeline cannot reach the browser at all, so no pipeline run spends a message today;
- the account's standing. Automating a web interface can get an account flagged, rate-limited or
  closed, and that is a cost no reservation, counter or budget can hold, because nothing in this
  codebase can see it coming;
- the channel. This is the same account the live review thread lives on, so a run's messages, a rate
  limit or a flag all land on the channel the review depends on. That is why the route waits for
  D-33 and D-27 to close before anyone spends a message on it.

The reservation is absent because there is no metered API to reserve against, not because the call
is free. A comment that licenses a bypass has to describe the whole cost, or the next person reads
it as free and spends an allowance nobody counted. The data-class rule (synthetic or public only)
stands for the same reason: the account is a consumer account, and client material never goes
through it.

What the worker actually does when a rate limit or a challenge appears: there is no detector and no
retry path. It looks for the UI's own label, the `ChatGPT said:` marker in front of an answer, and
when that marker never appears it returns `complete: false` with the page text it could read. The stage then fails loudly with that
text attached, and the run stops there. So the outcome is the one that is wanted, and the mechanism
is not a guard that recognises a challenge: it is the absence of any way to retry through one.
Retrying by hand, switching profiles, waiting a limit out and trying again, or treating it as a
transient failure are the same mistake: they spend the thing that is actually scarce.

## The browser route cannot be the pipeline's live transport, and that is structural

The pipeline and the browser live in two execution contexts that cannot see each other. The
pipeline needs Postgres, psycopg and the artifact store; the browser answers only to the tools CLI,
which refuses every call from the pipeline's side, including `tools --help`. There is no exec
bridge: a process the pipeline spawns gets the same refusal, which is what happened when a real
stage was served through `execution.run_browser` and the worker came back with "tools: not available
in the workspace box".

This is not a task someone can pick up later and not a deployment setting. Moving the pipeline to
where the browser CLI lives would need Postgres and psycopg there, which that side does not have and
is not meant to have; moving the browser to the pipeline's side is not possible at all, because the
browser is a leased server-side session reachable only through that CLI. The adapter, its tests and
the `browser` transport value are still correct for a deployment where both exist in one process
space; in this environment they prove the record shape and nothing else.

So the route's proof stops at: the page answers the pipeline's own prompt with a complete, balanced
JSON object that parses and matches the stage schema (39,734 characters for the requirements stage,
one message, about 100 seconds), while the pipeline's record of it cannot be produced here. Anything
that claims a browser-served stage in a review bundle from this environment would be claiming a call
the pipeline did not make.
