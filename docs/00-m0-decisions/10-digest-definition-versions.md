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

## The scope of `.github`, and the name, resolved

`.github` means the whole directory, walked recursively: workflow YAML, an action's own config,
dependabot, CODEOWNERS, issue and pull-request templates, anything else under it. The definition
includes the directory rather than a list of file names, so a file added under `.github` later is
measured without anyone remembering to add it. The exclusion rules still apply inside it, as they
do everywhere else.

The published identifier is `v2-workflows`, and it stays. Its name is narrower than its scope,
which is why each definition now carries an explicit `measures` statement, but renaming it would
change the preimage, and the preimage is inside the hash: every v2 digest already published,
including the one the settled tree recorded, would stop being reproducible under the new name.
That is precisely the silent redefinition this decision forbids, so the name is frozen with the
rest of the definition. A scope that has to change later gets a new name; it never edits this one.

## Coverage map: the tests against the seven properties

`tests/test_digest_definition.py`, 17 tests. Each property below names the tests that hold it,
and each was shown to bite by planting the defect it is meant to catch.

| property | tests |
| --- | --- |
| v1 reproduces historical hashes | `test_the_legacy_preimage_is_the_original_one` recomputes the legacy preimage from the files; `test_the_legacy_definition_is_frozen` refuses any edit to the legacy definition. The seven recorded digests themselves are reproduced from their own commits outside the tree, because a file inside the tree cannot carry the hashes it would change. |
| v1 and v2 have distinct preimages | `test_the_two_definitions_disagree_on_the_same_tree`, `test_the_new_preimage_names_the_definition` |
| changing a `.github` file changes v2 | `test_the_new_definition_moves_when_the_workflow_changes`, `test_the_new_definition_moves_for_a_workflow_that_is_not_ci_yml`, `test_every_file_under_github_is_measured_not_only_workflow_yaml` (CODEOWNERS, an action config, a template, a workflow in a subdirectory, one file at a time) |
| the same change does not change v1 | `test_the_legacy_definition_ignores_the_workflow_file`, `test_the_same_github_files_never_move_the_legacy_digest` |
| an excluded-path change moves neither | `test_neither_definition_measures_generated_state_or_caches`, `test_a_file_no_definition_includes_does_not_move_either_digest` |
| an unknown definition fails closed | `test_an_unknown_definition_is_refused_rather_than_defaulted` |
| repeated calculation is deterministic | `test_repeated_calculation_is_deterministic` (same result twice, and again after every file's mtime changes) |
| the definitions stay what they say | `test_the_new_definition_adds_exactly_one_entry`, `test_each_definition_states_the_scope_it_measures`, `test_the_digest_says_which_definition_measured_it`, `test_a_source_byte_moves_both_definitions` |
