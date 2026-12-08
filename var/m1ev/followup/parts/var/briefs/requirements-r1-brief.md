ROLE
You are repairing a rejected submission. Fix only what is listed.

INPUTS
previous artifact versions:

defect list:
- <none from a reviewer: this repair round answers gate findings>

gate findings with fingerprints:
- G1-03 | blocker | prd.json:42 | vague term "user-friendly" is not quantified | fp:bc6801c6f48e6e954a899a41dede723a

RULES
1. Fix only the listed defects. No unrelated refactors.
2. Never touch protected paths (.github/**, .gitlab-ci.yml, *.gitlab-ci.yml, .circleci/**, azure-pipelines.yml, Jenkinsfile, gates/**, packs/**/gates/**, gate.config.json, coverage.thresholds.json, mutation.thresholds.json, coverage.config.*, stryker.conf.*, lighthouserc.*, .size-limit.*, eslint.config.*, .eslintrc*, .prettierrc*, prettier.config.*, tsconfig*.json, ruff.toml, .ruff.toml, mypy.ini, .mypy.ini, setup.cfg, pytest.ini, .coveragerc, .flake8, .pylintrc, biome.json, stylelint.config.*, vitest.config.*, playwright.config.*, jest.config.*, karma.conf.*, conftest.py, jest.setup.*, setupTests.*, test-setup.*, .pre-commit-config.yaml, pack.yaml, package.json, requirements*.txt, requirements*.in, Pipfile, package-lock.json, yarn.lock, pnpm-lock.yaml, npm-shrinkwrap.json, *-lock.json, *-lock.yaml, *.lock, poetry.lock, Pipfile.lock, composer.lock, Gemfile.lock, uv.lock, pyproject.toml). Doing so fails the attempt.
3. For a behavioral bug, write the failing test first, then the fix.
4. Add no dependency without listing it with a justification.
5. Run all gates before resubmitting.
6. Return a change log for every defect id.

OUTPUT (JSON only)
{ files: [{path, content}],
  change_log: [{id, status: fixed|cannot_fix|disagree, change, verification, reason}] }
