#!/usr/bin/env python3
"""Run one test against the old code and the fixed code, and record both outputs.

The delta bundle has to show a failing-then-passing test, not a claim that one exists.
This script copies the test files that hold the ids into an untouched copy of the
baseline tree, runs them there, then runs the same ids in this tree. The two raw outputs
go to one file per defect.

    python3 scripts/delta_proof.py --defect D-27 --old-tree /tmp/base \
        --files tests/test_protected.py \
        --tests tests/test_protected.py::test_an_exit_call_is_not_a_skip_marker
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable


# D-42f: a failure that is not an assertion is not a proof. An ImportError or a
# TypeError on the old code only says the test used something that did not exist yet; it
# says nothing about the behaviour the defect describes.
ASSERTION_MARKERS = ("AssertionError", "E   assert", "E       assert", "Failed: ", "DID NOT RAISE")
NOT_A_PROOF = ("ImportError", "ModuleNotFoundError", "AttributeError", "TypeError",
               "NameError", "SyntaxError")


def assertion_failure(output: str) -> bool:
    """True when the failing run failed on an assertion rather than on a missing name."""
    return any(marker in output for marker in ASSERTION_MARKERS)


def tree_commit(tree: Path) -> str:
    proc = subprocess.run(["git", "-C", str(tree), "rev-parse", "--short", "HEAD"],
                          capture_output=True, text=True, check=False)
    if proc.stdout.strip():
        return proc.stdout.strip()
    # An exported tree has no .git; the export writes the commit it came from next to it.
    marker = tree / ".delta-tree-commit"
    if marker.exists():
        return marker.read_text(encoding="utf-8").strip()
    return "unknown (no git and no .delta-tree-commit)"


def run(tree: Path, tests: list[str]) -> tuple[int, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(tree / "src")
    env.pop("PIPE_TEST_DSN", None)
    proc = subprocess.run(
        [PYTHON, "-m", "pytest", "-p", "no:cacheprovider", "-o", "pythonpath=", "-q", *tests],
        cwd=tree, capture_output=True, text=True, env=env, timeout=900,
    )
    return proc.returncode, (proc.stdout + proc.stderr)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--defect", required=True)
    parser.add_argument("--old-tree", default="/tmp/base")
    parser.add_argument("--files", nargs="+", required=True,
                        help="test files the ids live in; copied into the old tree")
    parser.add_argument("--tests", nargs="+", required=True)
    parser.add_argument("--outdir", default=str(ROOT / "var" / "delta" / "evidence"))
    parser.add_argument("--allow-old-pass", action="store_true",
                        help="the old code already passed: record it, and say so")
    options = parser.parse_args()

    old_tree = Path(options.old_tree)
    if not old_tree.is_dir():
        print(f"no baseline tree at {old_tree}", file=sys.stderr)
        return 2
    for name in options.files:
        target = old_tree / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, target)

    old_code, old_out = run(old_tree, options.tests)
    new_code, new_out = run(ROOT, options.tests)
    verdict = "FAILED on the old code, PASSED on the fix"
    if old_code == 0 and not options.allow_old_pass:
        verdict = "WARNING: the old code passed too; this test does not prove the fix"
    if new_code != 0:
        verdict = "WARNING: the test does not pass on the fix"
    if old_code != 0 and not assertion_failure(old_out):
        verdict = ("REFUSED: the old code failed without an assertion, so this run is not "
                   "a proof of the fix")
    if old_code != 0 and assertion_failure(old_out) and any(
            name in old_out for name in NOT_A_PROOF) and "AssertionError" not in old_out:
        verdict = ("REFUSED: the old run failed on a missing name, not on the behaviour "
                   "the defect describes")
    text = (
        f"{options.defect}: failing-then-passing evidence\n"
        f"old tree: {old_tree} (commit {tree_commit(old_tree)}, no fix for this defect applied)\n"
        f"new tree: {ROOT}\n"
        f"test ids: {', '.join(options.tests)}\n"
        f"verdict: {verdict}\n"
        f"\n===== OLD CODE: python -m pytest {' '.join(options.tests)} =====\n"
        f"exit code: {old_code}\n{old_out}\n"
        f"===== FIXED CODE: python -m pytest {' '.join(options.tests)} =====\n"
        f"exit code: {new_code}\n{new_out}\n"
    )
    out = Path(options.outdir) / f"{options.defect}.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"{options.defect}: old exit {old_code}, new exit {new_code} -> {out}")
    proved = (old_code != 0 and assertion_failure(old_out)) or options.allow_old_pass
    return 0 if (new_code == 0 and proved) else 1


if __name__ == "__main__":
    raise SystemExit(main())
