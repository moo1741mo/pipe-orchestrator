#!/usr/bin/env python3
"""Assemble the hand-fixed delta bundle for the escalated m1_gate stage (D-32, D-36).

The bundle carries what a reviewer needs and nothing summarised: the provenance sentence,
the source-only diff against the round-4 baseline (src/, scripts/, migrations/ and
tests/*.py, goldens excluded), the failing-then-passing raw output per defect, the full text
of the files the verdict named, the corrected M0.1 and M0.4 documents, the corrected ASK 4
sentence, the full changelog, and the cold-cache lint and typecheck runs.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = "1ee594d"
FULL_TEXT = [
    "src/pipe/artifacts.py", "src/pipe/attempts.py", "src/pipe/invalidation.py",
    "src/pipe/repair.py", "src/pipe/cli.py", "src/pipe/prompt.py",
    "tests/test_bundles_and_review.py", "tests/test_mutation_harness.py",
    "tests/test_paper_run.py", "tests/test_state_and_artifacts.py",
    "tests/test_state_guards.py", "tests/test_preconditions.py",
]
DOCUMENTS = ["docs/00-m0-decisions/01-data-classification.md",
             "docs/00-m0-decisions/04-repo-and-versions.md"]
# D-42f: Appendix G.2 treats gate definitions and thresholds as protected
# configuration, so the fixtures that define the gates are part of the source diff. A
# reviewer reading a threshold change has to see it, not take it on trust.
DIFF_PATHS = [
    "src", "scripts", "migrations", "tests/*.py",
    "fixtures/catalog.json", "fixtures/m1_gate_set.json", "fixtures/m1_gate_set_changes.json",
    "fixtures/m1_gate_set_r3.json", "fixtures/registry.json", "fixtures/m1_checklist.json",
    "fixtures/m1_asks.json", "fixtures/m1_changelog.json", "fixtures/m1_review_history.json",
    "fixtures/golden_gate_map.json", "fixtures/gates",
]


def source_diff() -> str:
    out = subprocess.run(["git", "diff", f"{BASELINE}..HEAD", "--", *DIFF_PATHS],
                         cwd=ROOT, capture_output=True, text=True, check=True)
    return out.stdout


def main() -> int:
    out_path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "var" / "delta" / "m1-delta-bundle.txt"
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                          text=True, check=True).stdout.strip()
    lines: list[str] = []
    add = lines.append
    add("M1 hand-fixed delta bundle")
    add("=" * 70)
    add(f"baseline commit: {BASELINE} (round 4, the 128-file tree)")
    add(f"delta commit: {head}")
    add("")
    add((ROOT / "var" / "delta" / "evidence" / "provenance.txt").read_text(encoding="utf-8").rstrip())
    add("")
    add("This bundle is assembled by scripts/m1_delta_bundle.py from the tree and the recorded")
    add("runs. Every file below is printed in full: nothing is summarised, and no number is")
    add("typed by hand.")
    add("")
    add("=" * 70)
    add("1. SOURCE-ONLY DIFF")
    add("")
    add("Scope: src/, scripts/, migrations/ and tests/*.py, plus the fixtures that define the")
    add("gates and thresholds (catalog.json, the m1_gate_set files, registry.json, the checklist,")
    add("the asks, the changelog and the review history), which Appendix G.2 treats as protected")
    add("configuration. Golden bundle text is excluded from the diff because it is evidence; the")
    add("documents the verdict asked about appear in full in section 4.")
    add("")
    add("```diff")
    add(source_diff().rstrip("\n"))
    add("```")
    add("")
    add("=" * 70)
    add("2. FAILING-THEN-PASSING RAW OUTPUT PER DEFECT")
    add("")
    for path in sorted((ROOT / "var" / "delta" / "evidence").glob("D-*.txt")):
        add(f"--- {path.name} ---")
        add(path.read_text(encoding="utf-8").rstrip("\n"))
        add("")
    add("=" * 70)
    add("3. FULL TEXT OF THE FILES THE VERDICT NAMED")
    add("")
    for name in FULL_TEXT:
        add(f"--- {name} ---")
        add((ROOT / name).read_text(encoding="utf-8").rstrip("\n"))
        add("")
    add("=" * 70)
    add("4. CORRECTED DOCUMENTS (M0.1 and M0.4)")
    add("")
    for name in DOCUMENTS:
        add(f"--- {name} ---")
        add((ROOT / name).read_text(encoding="utf-8").rstrip("\n"))
        add("")
    add("=" * 70)
    add("5. CORRECTED ASK 4 SENTENCE, THE FULL CHANGELOG AND THE DELTA CHANGELOG")
    add("")
    add("--- fixtures/m1_asks.json ---")
    add((ROOT / "fixtures" / "m1_asks.json").read_text(encoding="utf-8").rstrip("\n"))
    add("")
    add("--- fixtures/m1_changelog.json ---")
    add((ROOT / "fixtures" / "m1_changelog.json").read_text(encoding="utf-8").rstrip("\n"))
    add("")
    add("--- fixtures/m1_delta_changelog.json ---")
    add((ROOT / "fixtures" / "m1_delta_changelog.json").read_text(encoding="utf-8").rstrip("\n"))
    add("")
    add("--- var/delta/evidence/D-42-claims.txt "
        "(every cited verification id, checked against this run's JUnit report) ---")
    add((ROOT / "var" / "delta" / "evidence" / "D-42-claims.txt")
        .read_text(encoding="utf-8").rstrip("\n"))
    add("")
    add("=" * 70)
    add("6. COLD-CACHE LINT AND TYPECHECK")
    add("")
    add((ROOT / "var" / "delta" / "evidence" / "D-COLD-lint-typecheck.txt")
        .read_text(encoding="utf-8").rstrip("\n"))
    add("")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {out_path} ({out_path.stat().st_size} bytes, {len(lines)} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
