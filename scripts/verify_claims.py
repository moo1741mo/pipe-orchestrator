#!/usr/bin/env python3
"""No claim without a test that exists and passed in this bundle (M1 review D-18).

The change log is machine-readable: every defect that is claimed fixed names the test
node ids that prove it. This gate collects the tests pytest can see in this tree, reads
the JUnit report from the test run in this bundle, and fails when a cited id is absent,
was skipped, or did not pass. A defect that is not fixed needs a written reason instead
of a verification id, so "cannot fix" cannot hide behind an empty field either.

    python3 scripts/verify_claims.py --changelog fixtures/m1_changelog.json \
        --junit /tmp/m1ev/tests.xml
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLAIMED_FIXED = {"fixed"}


def collected_node_ids(root: Path = ROOT) -> set[str]:
    """Run pytest --collect-only in this tree and return the node ids it reports."""
    proc = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q"],
                          cwd=root, capture_output=True, text=True, timeout=900)
    ids: set[str] = set()
    for line in proc.stdout.splitlines():
        text = line.strip()
        if "::" in text and not text.startswith("="):
            ids.add(text)
    if proc.returncode not in (0, 5):
        print(f"collect-only exited {proc.returncode}:\n{proc.stdout}\n{proc.stderr}", file=sys.stderr)
    return ids


def junit_outcomes(path: Path) -> dict[str, str]:
    """node id -> passed | failed | error | skipped, from the JUnit report of this run."""
    outcomes: dict[str, str] = {}
    if not path.exists():
        return outcomes
    tree = ET.parse(path)
    for case in tree.getroot().iter("testcase"):
        classname = case.get("classname") or ""
        name = case.get("name") or ""
        module = classname.replace(".", "/") + ".py" if classname else ""
        node = f"{module}::{name}" if module else name
        if case.find("failure") is not None:
            outcomes[node] = "failed"
        elif case.find("error") is not None:
            outcomes[node] = "error"
        elif case.find("skipped") is not None:
            outcomes[node] = "skipped"
        else:
            outcomes[node] = "passed"
    return outcomes


def _is_collected(node: str, collected: set[str]) -> bool:
    """True when the tree collects the test, including as a parametrised family."""
    if node in collected:
        return True
    module, _, name = node.partition("::")
    base = name.split("[", 1)[0]
    return any(item.split("::")[0].endswith(module)
               and item.split("::", 1)[-1].split("[", 1)[0] == base for item in collected)


def _lookup(node: str, outcomes: dict[str, str]) -> str | None:
    """The outcome of a cited test, allowing for the spellings pytest reports.

    A parametrised test reports as ``name[param]``, and a class-scoped test as
    ``module.py::Class::test``. A claim cites the family, so the family passes only
    when every one of its cases passed.
    """
    if node in outcomes:
        return outcomes[node]
    module, _, name = node.partition("::")
    base = name.split("[", 1)[0]
    matches = [value for key, value in outcomes.items()
               if key.split("::")[0].endswith(module)
               and key.split("::", 1)[-1].split("[", 1)[0].endswith(base)]
    if not matches:
        return None
    failures = [value for value in matches if value != "passed"]
    return failures[0] if failures else "passed"


def verify(changelog: dict, collected: set[str], outcomes: dict[str, str]) -> list[str]:
    problems: list[str] = []
    for entry in changelog.get("defects", []):
        defect_id = entry.get("id", "?")
        status = entry.get("status", "")
        verification = list(entry.get("verification") or [])
        if status in CLAIMED_FIXED:
            if not verification:
                problems.append(f"{defect_id}: claimed fixed with no verification id")
                continue
            for node in verification:
                if not _is_collected(node, collected):
                    problems.append(f"{defect_id}: {node} is not collected by pytest in this tree")
                    continue
                outcome = _lookup(node, outcomes)
                if outcome is None:
                    problems.append(f"{defect_id}: {node} did not run in this bundle's test run")
                elif outcome != "passed":
                    problems.append(f"{defect_id}: {node} {outcome} in this bundle's test run")
        elif status in ("open", "cannot_fix", "disagree", "partly_fixed"):
            if not str(entry.get("reason") or "").strip():
                problems.append(f"{defect_id}: status {status!r} needs a written reason")
        else:
            problems.append(f"{defect_id}: unknown status {status!r}")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--changelog", default=str(ROOT / "fixtures" / "m1_changelog.json"))
    parser.add_argument("--junit", default=None)
    parser.add_argument("--skip-collect", action="store_true",
                        help="only check the change log shape (used by the gate's own tests)")
    options = parser.parse_args()

    changelog = json.loads(Path(options.changelog).read_text(encoding="utf-8"))
    outcomes = junit_outcomes(Path(options.junit)) if options.junit else {}
    collected = set() if options.skip_collect else collected_node_ids()
    if not options.skip_collect and not collected:
        print("FAIL: pytest --collect-only reported no tests")
        return 1

    problems = verify(changelog, collected, outcomes)
    claimed = [entry for entry in changelog.get("defects", []) if entry.get("status") in CLAIMED_FIXED]
    print(f"claims: {len(claimed)} defects claimed fixed, "
          f"{sum(len(entry.get('verification') or []) for entry in claimed)} verification ids")
    for entry in changelog.get("defects", []):
        status = entry.get("status")
        ids = entry.get("verification") or []
        if status in CLAIMED_FIXED:
            marks = []
            for node in ids:
                outcome = _lookup(node, outcomes) or (
                    "collected" if _is_collected(node, collected) else "missing")
                marks.append(f"{node.split('::')[-1]}={outcome}")
            print(f"  {entry['id']:<6} {status:<13} {len(ids)} ids  {' '.join(marks)}")
        else:
            print(f"  {entry['id']:<6} {status:<13} reason: {str(entry.get('reason') or '')[:70]}")
    if problems:
        print("FAIL:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("PASS: every cited verification id exists in this tree and passed in this run")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
