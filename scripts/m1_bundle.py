#!/usr/bin/env python3
"""Build the M1 gate bundle with the real bundle writer.

Evidence comes from scripts/m1_gates.py, so what the bundle shows is each gate's own
output. Documents are the files the reviewer asked to read in full; everything else
that changed since round 3 is in one unified diff, so the reviewer can see the change
without reading the whole tree again.

    python3 scripts/m1_gates.py --out var/m1ev/evidence.json
    python3 scripts/m1_bundle.py --evidence var/m1ev/evidence.json --outdir var/bundles
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pipe import db, migrate, registry, selfbundle  # noqa: E402
from pipe.store import ArtifactStore  # noqa: E402

# Files the round-3 verdict asked to see in full, plus the ones a reviewer needs to
# check the answers: the evidence runner, the two writers, the schema, the invariant
# tests and the catalog.
FULL_TEXT = {
    "scripts-m1_gates.py": "scripts/m1_gates.py",
    "code-runner.py": "src/pipe/runner.py",
    "code-bundles.py": "src/pipe/bundles.py",
    "migration-0001-init.up.sql": "migrations/0001_init.up.sql",
    "migration-0001-init.down.sql": "migrations/0001_init.down.sql",
    "tests-test_db_and_invariants.py": "tests/test_db_and_invariants.py",
    "fixtures-catalog.json": "fixtures/catalog.json",
    "fixtures-changelog.json": "fixtures/m1_changelog.json",
    "fixtures-checklist.json": "fixtures/m1_checklist.json",
    "fixtures-asks.json": "fixtures/m1_asks.json",
    "fixtures-registry.json": "fixtures/registry.json",
    "fixtures-m1_gate_set.json": "fixtures/m1_gate_set.json",
    "fixtures-golden_gate_map.json": "fixtures/golden_gate_map.json",
    "fixtures-sample_requests.json": "fixtures/sample_requests.json",
    "code-protected.py": "src/pipe/protected.py",
    "code-selfbundle.py": "src/pipe/selfbundle.py",
    "code-gates.py": "src/pipe/gates.py",
    "code-state.py": "src/pipe/state.py",
    "code-review.py": "src/pipe/review.py",
    "code-migrate.py": "src/pipe/migrate.py",
    "code-registry.py": "src/pipe/registry.py",
    "code-projects.py": "src/pipe/projects.py",
    "migration-0002-invariants.up.sql": "migrations/0002_invariants.up.sql",
    "migration-0004-review_round4.up.sql": "migrations/0004_review_round4.up.sql",
    "migration-0004-review_round4.down.sql": "migrations/0004_review_round4.down.sql",
    "scripts-verify_claims.py": "scripts/verify_claims.py",
    "scripts-check_threshold.py": "scripts/check_threshold.py",
    "scripts-m1_bundle.py": "scripts/m1_bundle.py",
    "tests-test_claims_gate.py": "tests/test_claims_gate.py",
    "tests-test_kill_matrix.py": "tests/test_kill_matrix.py",
    "tests-test_protected.py": "tests/test_protected.py",
    "tests-test_rounds.py": "tests/test_rounds.py",
    "tests-test_gate_set.py": "tests/test_gate_set.py",
    "tests-test_selfbundle.py": "tests/test_selfbundle.py",
    "tests-test_thresholds.py": "tests/test_thresholds.py",
    "tests-test_fixtures.py": "tests/test_fixtures.py",
    "tests-test_golden_map.py": "tests/test_golden_map.py",
    "tests-test_m0_docs.py": "tests/test_m0_docs.py",
    "tests-test_conformance.py": "tests/test_conformance.py",
    "tests-mutation-run_mutations.py": "tests/mutation/run_mutations.py",
    "pyproject.toml": "pyproject.toml",
    "m0-01-data-classification.md": "docs/00-m0-decisions/01-data-classification.md",
    "m0-02-provider-terms.md": "docs/00-m0-decisions/02-provider-terms.md",
    "m0-03-funding-decision.md": "docs/00-m0-decisions/03-funding-decision.md",
    "m0-04-repo-and-versions.md": "docs/00-m0-decisions/04-repo-and-versions.md",
    "m0-07-breach-runbook.md": "docs/00-m0-decisions/07-breach-runbook.md",
}

SKIP_DIRS = {"__pycache__", ".git", ".pytest_cache", "var"}


def tree_files(root: Path) -> list[str]:
    found = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix in {".pyc"}:
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        found.append(str(path.relative_to(root)))
    return found


def round3_diff(baseline: Path | None) -> str:
    """One unified diff of everything that is not pasted in full, against round 3."""
    if baseline is None or not baseline.is_dir():
        return ("round 3 baseline: not available on this machine, so this section is a "
                "list of the files that changed rather than a diff\n")
    lines: list[str] = []
    current = set(tree_files(ROOT))
    before = set(tree_files(baseline))
    for name in sorted(current | before):
        if name in FULL_TEXT.values() or name.startswith("docs/m1_gate-r"):
            continue
        old_path, new_path = baseline / name, ROOT / name
        old = old_path.read_text(encoding="utf-8", errors="replace").splitlines(True) if old_path.exists() else []
        new = new_path.read_text(encoding="utf-8", errors="replace").splitlines(True) if new_path.exists() else []
        if old == new:
            continue
        lines.extend(difflib.unified_diff(old, new, fromfile=f"round3/{name}", tofile=f"round4/{name}"))
    return "".join(lines) or "no change outside the files pasted in full\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence", default=str(ROOT / "var" / "m1ev" / "evidence.json"))
    parser.add_argument("--outdir", default=str(ROOT / "var" / "bundles"))
    parser.add_argument("--baseline", default="/tmp/round3/pipe-orchestrator")
    parser.add_argument("--root", default=str(ROOT))
    options = parser.parse_args()

    payload = json.loads(Path(options.evidence).read_text())
    evidence = payload["gates"] if isinstance(payload, dict) else payload
    changelog = json.loads((ROOT / "fixtures" / "m1_changelog.json").read_text())
    checklist = json.loads((ROOT / "fixtures" / "m1_checklist.json").read_text())
    asks = json.loads((ROOT / "fixtures" / "m1_asks.json").read_text())

    documents = {name: (ROOT / path).read_text(encoding="utf-8") for name, path in FULL_TEXT.items()}
    documents["round3-diff.txt"] = round3_diff(Path(options.baseline) if options.baseline else None)

    dsn = os.environ.get("PIPE_DSN")
    if not dsn:
        import pgserver

        dsn = pgserver.get_server("/tmp/pipe-m1-bundle-pg").get_uri()
    with db.Database(dsn).autocommit() as conn:
        migrate.up(conn)
        registry.seed(conn)
        store = ArtifactStore(os.environ.get("PIPE_STORE", "/tmp/pipe-m1-bundle-store"))
        written = selfbundle.build(
            conn, store, evidence=evidence, changelog=changelog, checklist=checklist,
            asks=asks, documents=documents, outdir=options.outdir, root=options.root,
        )
    print(json.dumps(written, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
