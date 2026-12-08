ROLE
You are repairing a rejected submission. Fix only what is listed.

INPUTS
previous artifact versions:
- requirements/prd.json v2 (98f6cb4c1692)
- requirements/feasibility.json v2 (fbdad85c9a14)
- requirements/agent_output.json v2 (6558189333b6)

--- previous content: requirements/prd.json v2 ---
{
  "project": "golden-synthetic",
  "roles": [
    {
      "name": "owner",
      "permissions": [
        "order:create",
        "order:read",
        "order:cancel",
        "invoice:read"
      ]
    },
    {
      "name": "operator",
      "permissions": [
        "order:read",
        "order:update_status"
      ]
    }
  ],
  "entities": [
    {
      "name": "account",
      "tenant_key": true,
      "pii": [
        "billing_email"
      ],
      "retention": "life of contract"
    },
    {
      "name": "order",
      "tenant_key": true,
      "pii": [],
      "retention": "7 years (tax)"
    },
    {
      "name": "attachment",
      "tenant_key": true,
      "pii": [],
      "retention": "2 years"
    }
  ],
  "stories": [
    {
      "id": "S1",
      "role": "owner",
      "story": "As an owner I can create an order with a total in minor units and attach one file.",
      "criteria": [
        "Given a valid order payload, when the owner submits it, then the order is stored with status draft.",
        "Given a total of 0, when the owner submits it, then the request is rejected with 422."
      ]
    },
    {
      "id": "S2",
      "role": "operator",
      "story": "As an operator I can list my tenant's orders one page at a time.",
      "criteria": [
        "Given 60 orders, when the operator requests page 1 with page_size 20, then 20 rows and a next cursor are returned.",
        "Given an order from another tenant, when the operator requests it, then the response is 404."
      ]
    }
  ],
  "nfrs": {
    "p95_latency_ms": 300,
    "availability": "99.5% monthly",
    "rpo_minutes": 15,
    "rto_minutes": 60,
    "peak_concurrent_users": 50,
    "retention": "see data inventory",
    "accessibility": "WCAG 2.2 AA"
  },
  "non_goals": [
    "No mobile application in release 1.",
    "No payment processing; totals are recorded, not charged.",
    "No multi-currency in release 1."
  ],
  "open_questions": [],
  "assumptions": [
    {
      "text": "Orders are never hard-deleted before the tax retention period.",
      "owner": "client"
    }
  ],
  "stack": {
    "frontend": "frontend-react",
    "backend": "backend-node"
  }
}
--- end requirements/prd.json v2 ---

--- previous content: requirements/feasibility.json v2 ---
{
  "flags": [
    {
      "id": "F1",
      "topic": "file upload",
      "flag": "10 MB uploads need object storage and a scanning decision",
      "decision": "accept",
      "note": "single bucket, size limit enforced at the edge"
    },
    {
      "id": "F2",
      "topic": "reporting",
      "flag": "cross-tenant reporting was requested in the intake call",
      "decision": "scope out",
      "note": "not in the confirmed requirements"
    },
    {
      "id": "F3",
      "topic": "stack",
      "flag": "the client asked for a coming_soon mobile pack",
      "decision": "reject",
      "note": "recorded as a waitlist request; web pair offered"
    }
  ]
}
--- end requirements/feasibility.json v2 ---

--- previous content: requirements/agent_output.json v2 ---
{
  "asks": [],
  "assumptions": [],
  "change_log": [
    {
      "change": "stub: artifact regenerated for the repair round",
      "id": "bc6801c6f48e6e954a899a41dede723a",
      "status": "fixed",
      "verification": "gates re-run on the new version"
    }
  ],
  "checklist": [
    {
      "evidence": "requirements/prd.json#L1",
      "id": "C1-01",
      "reason": "",
      "status": "done"
    },
    {
      "evidence": "requirements/prd.json#L1",
      "id": "C1-02",
      "reason": "",
      "status": "done"
    },
    {
      "evidence": "requirements/prd.json#L1",
      "id": "C1-03",
      "reason": "",
      "status": "done"
    },
    {
      "evidence": "requirements/prd.json#L1",
      "id": "C1-04",
      "reason": "",
      "status": "done"
    },
    {
      "evidence": "requirements/prd.json#L1",
      "id": "C1-05",
      "reason": "",
      "status": "done"
    },
    {
      "evidence": "requirements/prd.json#L1",
      "id": "C1-06",
      "reason": "",
      "status": "done"
    },
    {
      "evidence": "requirements/prd.json#L1",
      "id": "C1-07",
      "reason": "",
      "status": "done"
    },
    {
      "evidence": "requirements/prd.json#L1",
      "id": "C1-08",
      "reason": "",
      "status": "done"
    },
    {
      "evidence": "requirements/prd.json#L1",
      "id": "C1-09",
      "reason": "",
      "status": "done"
    },
    {
      "evidence": "requirements/prd.json#L1",
      "id": "C1-10",
      "reason": "",
      "status": "done"
    },
    {
      "evidence": "requirements/prd.json#L1",
      "id": "C1-11",
      "reason": "",
      "status": "done"
    },
    {
      "evidence": "requirements/prd.json#L1",
      "id": "C1-12",
      "reason": "",
      "status": "done"
    },
    {
      "evidence": "requirements/prd.json#L1",
      "id": "C1-13",
      "reason": "",
      "status": "done"
    },
    {
      "evidence": "requirements/prd.json#L1",
      "id": "C1-14",
      "reason": "",
      "status": "done"
    }
  ],
  "contract_issues": [],
  "files": [
    "prd.json",
    "feasibility.json"
  ]
}
--- end requirements/agent_output.json v2 ---

defect list:
- D7 | major | requirements/prd.json | no deletion story | required fix: add one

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
