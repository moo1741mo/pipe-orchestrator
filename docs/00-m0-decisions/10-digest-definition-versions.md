# D-50: the source-tree digest definition is versioned, and the current version measures .github

Recorded 2026-12-08. This is the M2 review's requirement, relayed to the build agent, not the
build agent's own choice.

## The gap the review named

The source-tree digest measured a fixed allowlist that did not include `.github`. The workflow
file decides which checks execute, in what order, and whether a failure blocks later jobs, so a
defect in it can undermine the whole hosted gate process, and no digest moved when it changed.
Linting the workflow does not close the gap: a valid workflow can still be edited after it was
validated.

## The rule

The definition is versioned. A definition that has appeared in evidence is frozen: new coverage
gets a new name and never an edit to an old one. Two definitions exist.

`v1-legacy` is what every digest recorded before this change measured:

- files under `src`, `tests`, `migrations`, `fixtures`, `scripts`, `docs`, plus `Makefile`,
  `pyproject.toml`, `requirements.txt`, `requirements-dev.txt`, `README.md`
- minus any path containing `__pycache__`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`,
  `var`, `.git`, `pipe_orchestrator.egg-info` or `htmlcov`
- minus file names starting `M1-review-bundle`, `m1_gate-r`, `m1_gate.part`, `coverage.xml`,
  `.coverage`
- hash preimage: the sorted list of `[path, sha256]` pairs, nothing else

`v2-workflows` is `v1-legacy` plus `.github`, with the same exclusions, and it is the definition
every new digest is computed with. Its preimage is `{"definition": "v2-workflows", "files":
<the same sorted list>}`, so a v2 digest carries the definition that produced it and cannot be
read as a v1 digest of the same files.

## What this means for recorded hashes

- A hash recorded before this change is a `v1-legacy` hash. It stays valid for the scope it
  measured and says nothing about `.github`. It is not redefined, re-derived or replaced.
- A run recorded before the definition was versioned measured the tree the only way there was,
  which is `v1-legacy`; its record is read that way rather than being rewritten.
- A v1 hash and a v2 hash of the same tree are different values, so they cannot be confused,
  and evidence that mixes them is refused rather than compared.
- An unknown definition name is an error. Nothing falls back to a default, so a digest is
  always the measurement of a named rule.

## Where the definition travels

`source_tree()` returns the definition it used, next to the hash. The bundle's
`source_tree.json`, the battery run record, the gates evidence payload and the checklist's own
statement all carry it, so a digest is never separated from the rule that measured it.

## Evidence

The reproduction of every recorded digest under `v1-legacy`, and the tests that hold both ends
of the change, are recorded outside the source tree, in the leg's evidence. This file states
the rule; it deliberately carries no run identifiers or hashes, because a file inside the tree
would change the tree it describes.
