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
| Python | 3.10 | the interpreter every gate in this milestone ran on; the move to 3.12 is planned, not done |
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

## Python: development stays on 3.10 until a dated change

Every gate in this milestone ran on Python 3.10.12, and `pyproject.toml`, ruff and mypy all
target 3.10. The environment this work was built and gated in has no 3.12 interpreter, so
pinning 3.12 would be a pin the runs contradict, and the reviewer was right to call it out
(D-34). This document therefore states 3.10 and says why.

The move to 3.12 happens when an environment with 3.12 is available and the battery has been
run on it; that change carries a date and a gate run, and this line is replaced then. The
date is the owner's to set. Until it is set, the pin is 3.10 and every gate's tool-version
line in the bundle says so.

CPython's schedule puts Python 3.10's end of life on 1 October 2026 (confirmed on
python.org, `devguide.python.org/versions/`), and today, 6 December 2026, is past that date:
the interpreter every gate ran on no longer receives security fixes. A service that holds a
boundary between confidential project data and model providers must not run on an unpatched
interpreter, so the move off 3.10 needs a date before any confidential project runs (M10),
not merely before the next milestone. Until that date is set and the battery has run on the
new interpreter, this repository stays `synthetic` and `public` only, which is what rule 5 of
the data classification policy already requires until the pilot.
