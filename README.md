# pipe-orchestrator

A staged agent pipeline for a SaaS where a client types a request and the machine
produces the code. Nine stages, a gate battery on every stage, review bundles in a
fixed eight-part format, a client approval point, and a repair loop that is bounded
on both loops.

This repository is **M0, M1 and M2** of the build plan in `docs/reference/`. The
default path is stub replay: unless a provider is activated in the tree's own allowlist,
the stages replay recorded outputs from `fixtures/stubs/` and open no connection. M2 adds
the other path - three implemented provider adapters, a transport that opens a real HTTP
call when the allowlist activates a provider, and a secrets reader that takes the key from
the environment rather than from the tree. No key is in the tree, and no bundle here was
built from a live call. Everything else, the orchestrator, the state machine, the data
model, the bundle format, the review protocol and the repair loop, is real and tested
against a real Postgres.

## Layout

```
migrations/    0001_init.up.sql, 0001_init.down.sql  (schema + 7 invariant triggers)
src/pipe/      the package; see docs/00-m0-decisions/04-repo-and-versions.md
tests/         invariants, state machine, bundles, paper run, golden bundles, mutation
fixtures/      registry.json, catalog.json (9 stages, 95 gates, 95 checklist items), stubs
docs/          six M0 documents, the build plan, the bundle format, the M1 bundles
```

## Run it

`make test` runs pytest. Lint and the typecheck are their own targets, `make lint` and
`make typecheck`, and the gate battery runs both.

```bash
make install                       # pip install -e . plus dev tools
python3 -m pipe.cli db up          # needs a Postgres; tests use pgserver instead
python3 -m pipe.cli registry seed
python3 -m pipe.cli project create --name demo --class synthetic \
    --fe frontend-react --be backend-node
python3 -m pipe.cli paper-run --name demo     # all nine stages, writes bundles
python3 -m pipe.cli bundle show --project demo --stage requirements
make test                          # pytest + ruff + mypy
make mutation                      # automated mutation over state, invalidation, runner
python3 scripts/m1_bundle.py       # rebuild the M1 gate bundle with the real writer
```

If you have no Postgres, `PIPE_DSN` can point at any database you own, or run the
tests, which start a throwaway cluster with `pgserver` themselves.

## What M1 covers, and what it does not

Done: the nine-stage state machine with both loops and every guard, the data model
with seven database-level invariants, artifact versioning and downstream
invalidation, the eight-section review bundle with a stable hash, gate results and
waivers, the review and approval records, the repair brief, protected-path and
test-skip checks, the CLI, and a full nine-stage dry run that resumes correctly
after a killed process.

Not done: the feasibility intake chat (M3), the generated project's own packs, and the
web UI. Live provider calls exist as a path M2 builds and proves by refusal rather than as
a default: the allowlist, the data class, the terms review, the quota reservation and the
egress check all have to admit a call before a transport is built.
