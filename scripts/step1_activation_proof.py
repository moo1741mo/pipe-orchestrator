#!/usr/bin/env python3
"""Step 1: the committed-tree tests, seen failing against the unfixed gate and passing here.

The reviewer's two notes are the two bugs injected into a throwaway copy of this tree:

  A. the activation commit is taken from HEAD instead of the commit that introduced the entry;
  B. the decision record is read from the working directory instead of the activation commit.

Each bug is injected on its own. The named tests must fail in the copy with an assertion and
pass in this tree. The raw output of every run goes to one file, because a claim that a test
fails before the fix is not evidence of anything.

    python3 scripts/step1_activation_proof.py --out var/step1-activation-proof.txt
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pipe.selfbundle import source_tree  # noqa: E402

PYTHON = sys.executable

BUGS = {
    "A_head_instead_of_the_activation_commit": (
        '    log = _git(root, "log", "--format=%H", "--", ALLOWLIST_PATH).split()\n',
        '    return _git(root, "rev-parse", "HEAD").strip()\n    log = []\n',
    ),
    "B_record_read_from_the_working_directory": (
        '    return _git(root, "show", f"{rev}:{path}")\n',
        '    return (Path(root) / path).read_text(encoding="utf-8")\n',
    ),
}

# the same markers the delta harness accepts: an uncaught exception proves nothing
PROOF_MARKERS = ("AssertionError", "E   assert", "E       assert", "Failed: ", "DID NOT RAISE")

TESTS = [
    "tests/test_activation.py::test_a_valid_entry_passes_and_names_the_commit_that_introduced_it",
    "tests/test_activation.py::test_a_record_that_lives_only_in_the_working_directory_is_refused",
    "tests/test_activation.py::test_editing_the_record_after_activation_is_reported_as_drift",
]


def _run(tree: Path, tests: list[str]) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(tree / "src")
    return subprocess.run(
        [PYTHON, "-m", "pytest", "-q", "-p", "no:cacheprovider", *tests],
        cwd=tree, env=env, capture_output=True, text=True)


def _copy(destination: Path) -> Path:
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(ROOT, destination,
                    ignore=shutil.ignore_patterns(".git", "var", "__pycache__", "*.pyc"))
    return destination


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="var/step1-activation-proof.txt")
    args = parser.parse_args()
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)

    lines: list[str] = []
    failures = 0

    # the evidence has to name the tree it was produced on, or it proves nothing about it
    tree = source_tree(ROOT)
    lines.append(f"tree_sha256: {tree['tree_sha256']}\n"
                 f"commit: {tree['commit']} ({tree['commit_kind']})\n"
                 f"working_tree_clean: {tree['working_tree_clean']}\n"
                 f"activation.py sha256: "
                 f"{hashlib.sha256((ROOT / 'src' / 'pipe' / 'activation.py').read_bytes()).hexdigest()}\n")

    for bug, (old, new) in BUGS.items():
        tree = _copy(Path(tempfile.mkdtemp(prefix="step1-proof-")) / bug)
        source = tree / "src" / "pipe" / "activation.py"
        text = source.read_text(encoding="utf-8")
        if old not in text:
            lines.append(f"{bug}: the anchor is not in activation.py; the proof cannot run\n")
            failures += 1
            continue
        source.write_text(text.replace(old, new), encoding="utf-8")
        result = _run(tree, TESTS)
        lines.append(f"===== with {bug} (copy at {tree}) =====\n{result.stdout}{result.stderr}")
        lines.append(f"exit code {result.returncode}\n")
        if result.returncode == 0:
            lines.append("FAILED PROOF: the tests pass with the bug in place\n")
            failures += 1
        elif not any(marker in result.stdout for marker in PROOF_MARKERS):
            lines.append("FAILED PROOF: the tests failed on something other than an assertion\n")
            failures += 1

    result = _run(ROOT, TESTS)
    lines.append(f"===== this tree, no bug injected =====\n{result.stdout}{result.stderr}")
    lines.append(f"exit code {result.returncode}\n")
    if result.returncode != 0:
        lines.append("FAILED PROOF: the tests do not pass in this tree\n")
        failures += 1

    schema = subprocess.run([PYTHON, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                             "tests/test_m2_step1_schema.py"], cwd=ROOT, capture_output=True,
                            text=True)
    lines.append(f"===== the schema tests on this tree =====\n{schema.stdout}{schema.stderr}")
    lines.append(f"exit code {schema.returncode}\n")
    if schema.returncode != 0:
        lines.append("FAILED PROOF: the schema tests do not pass in this tree\n")
        failures += 1

    out.write_text("".join(lines), encoding="utf-8")
    print("".join(lines[-8:]))
    print(f"written to {out}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
