# M0.4 Repo layout and pinned versions

## Layout (plan section 1)

```
pipe-orchestrator/
  migrations/            SQL migrations, up and down (0001 schema, 0002 invariants,
                         0003 hardening, 0004 the M1 round-4 review)
  src/pipe/              the orchestrator package
  tests/                 unit, integration, golden-bundle, mutation tests
  fixtures/              registry, gate catalog, recorded stub outputs
  scripts/               catalog extraction, fixture generation, golden updates
  docs/00-m0-decisions/  the six M0 deliverables
  docs/reference/        the build plan this was built from
  var/                   local runtime state (not in the archive)
```

## Pinned versions

| Thing | Pin | Why |
| --- | --- | --- |
| Python | 3.12 | current stable; 3.10 reached end of life in October 2026, so it is not a pin |
| Postgres | 16.x (current minor) | bundled by `pgserver` for tests (16.2 in this image); production tracks the current 16 minor, not a frozen patch |
| Node.js | 22 LTS | current LTS and the version the React pack manifest requires (`node: 22.x`); Node 20 reached end of life in April 2026 |
| Docker | optional | only for running Postgres locally; tests use `pgserver` instead |
| psycopg | 3.3.9 | driver |
| pytest / pytest-cov | 9.2.0 / 7.1.0 | test runner |
| mypy | 2.4.1, strict | type gate |
| ruff | 0.17.6, line length 120 | lint gate |

The plan says "five documents" but lists six deliverables (policy, provider table,
funding decision, repo layout, golden spec, sample requests); this repo ships one
file per deliverable, six, plus the breach runbook rule 10 points to.

Frontend and backend pack pins (TypeScript strict options, ESLint configs, the
no-restricted-imports rule for `fetch`) live in the pack manifest inside
`fixtures/registry.json`, which is where the gates read them from.
