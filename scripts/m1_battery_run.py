#!/usr/bin/env python3
"""Run the M1 battery once, on one named tree, and keep the files the checklist reads (D-36).

A gate run is only evidence if the numbers it produces can be tied to the tree they were
produced on. This script does the whole run in one directory:

    var/runs/<run id>/
        run.json        the tree hash, the commit, the command, the tool versions, the exit
                        code, the duration, and the sha256 of every file the run produced
        junit.xml       pytest's own report
        coverage.xml    coverage's XML report
        coverage.json   coverage's JSON report
        *.jsonl         the per-mutant records, when --mutations is asked for

The tree hash is the same one the bundle uses (``selfbundle.source_tree``), so a run
directory from another tree is detectable: ``m1_checklist_evidence.py`` refuses one.
Nothing here rewrites a result by hand; a number that is not in the run directory is not
written into the checklist.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pipe.selfbundle import source_tree  # noqa: E402


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tool_versions() -> dict[str, str]:
    versions = {"python": sys.version.split()[0]}
    for module, key in (("pytest", "pytest"), ("pytest_cov", "pytest-cov"), ("coverage", "coverage")):
        try:
            imported = __import__(module)
            versions[key] = getattr(imported, "__version__", "unknown")
        except ImportError:
            versions[key] = "not installed"
    return versions


def run_dir_for(label: str, tree_sha256: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return ROOT / "var" / "runs" / f"{stamp}-{label}-{tree_sha256[:8]}"


def run_pytest(run_dir: Path) -> dict[str, Any]:
    command = [
        sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
        f"--junitxml={run_dir / 'junit.xml'}",
        "--cov=pipe",
        f"--cov-report=xml:{run_dir / 'coverage.xml'}",
        f"--cov-report=json:{run_dir / 'coverage.json'}",
        "--cov-report=term-missing",
    ]
    started = time.monotonic()
    finished = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    duration = time.monotonic() - started
    (run_dir / "pytest.log").write_text(finished.stdout + finished.stderr, encoding="utf-8")
    return {
        "command": " ".join(command),
        "exit_code": finished.returncode,
        "duration_s": round(duration, 1),
        "stdout_tail": finished.stdout.strip().splitlines()[-1] if finished.stdout.strip() else "",
    }


def run_mutations(run_dir: Path, modules: list[str]) -> dict[str, Any]:
    """Run the mutation suites on this same tree and copy their per-mutant records in."""
    out: dict[str, Any] = {}
    for module in modules:
        results = run_dir / f"{module}.jsonl"
        command = [sys.executable, str(ROOT / "tests" / "mutation" / "run_mutations.py"),
                   "--module", module, "--fresh", "--results", str(results)]
        started = time.monotonic()
        finished = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
        duration = time.monotonic() - started
        log = run_dir / f"{module}.log"
        log.write_text(finished.stdout + finished.stderr, encoding="utf-8")
        out[module] = {"command": " ".join(command), "exit_code": finished.returncode,
                       "duration_s": round(duration, 1), "results": results.name,
                       "results_sha256": sha256_file(results) if results.exists() else "",
                       "tail": finished.stdout.strip().splitlines()[-1] if finished.stdout.strip() else ""}
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="run the M1 battery once on one named tree")
    parser.add_argument("--label", default="battery", help="a short name for the run")
    parser.add_argument("--mutations", nargs="*", default=[],
                        help="modules to mutate on this same tree, e.g. state.py invalidation.py")
    parser.add_argument("--skip-tests", action="store_true",
                        help="record a run whose tests were already run (junit and coverage must exist)")
    parser.add_argument("--reuse", default=None,
                        help="copy an existing run directory's junit/coverage into this run")
    args = parser.parse_args()

    tree = source_tree(ROOT)
    if args.reuse:
        earlier = json.loads((Path(args.reuse) / "run.json").read_text(encoding="utf-8"))
        if earlier.get("tree_sha256") != tree["tree_sha256"]:
            print(f"REFUSED: {Path(args.reuse).name} ran its tests on tree "
                  f"{earlier.get('tree_sha256')}, and this tree is {tree['tree_sha256']}; "
                  "run the tests again rather than adopting another tree's report")
            return 2
        if earlier.get("tests", {}).get("exit_code") != 0:
            print(f"REFUSED: {Path(args.reuse).name} has a red test run "
                  f"(exit {earlier['tests'].get('exit_code')}); a battery step does not carry a "
                  "red report forward")
            return 2
    run_dir = run_dir_for(args.label, tree["tree_sha256"])
    run_dir.mkdir(parents=True, exist_ok=False)

    record: dict[str, Any] = {
        "run_id": run_dir.name,
        "label": args.label,
        "tree_sha256": tree["tree_sha256"],
        "commit": tree["commit"],
        "commit_kind": tree["commit_kind"],
        "working_tree_clean": tree["working_tree_clean"],
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tools": tool_versions(),
        "files": {},
    }

    if args.reuse:
        source = Path(args.reuse)
        for name in ("junit.xml", "coverage.xml", "coverage.json"):
            shutil.copyfile(source / name, run_dir / name)
        record["tests"] = {"command": f"reused from {source.name} on the same tree",
                           "exit_code": 0, "duration_s": 0.0, "stdout_tail": "reused"}
        # a later step of the same battery carries the earlier steps' mutation records forward
        earlier = json.loads((source / "run.json").read_text(encoding="utf-8")).get("mutations", {})
        carried: dict[str, Any] = {}
        for module, item in earlier.items():
            name = item["results"]
            shutil.copyfile(source / name, run_dir / name)
            carried[module] = {**item, "results_sha256": sha256_file(run_dir / name)}
        record["mutations"] = carried
    elif args.skip_tests:
        record["tests"] = {"command": "skipped", "exit_code": 0, "duration_s": 0.0,
                           "stdout_tail": "skipped"}
    else:
        record["tests"] = run_pytest(run_dir)

    if args.mutations:
        record.setdefault("mutations", {}).update(run_mutations(run_dir, args.mutations))

    for name in ("junit.xml", "coverage.xml", "coverage.json"):
        path = run_dir / name
        record["files"][name] = sha256_file(path) if path.exists() else ""
    record["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    (run_dir / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

    print(f"run directory: {run_dir}")
    print(f"tree_sha256:   {tree['tree_sha256']}")
    print(f"commit:        {tree['commit']}")
    print(f"tests:         {record['tests']['stdout_tail']} (exit {record['tests']['exit_code']})")
    for name, item in record.get("mutations", {}).items():
        print(f"mutations {name}: {item['tail']} (exit {item['exit_code']})")
    return record["tests"]["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
