#!/usr/bin/env python3
"""Run the CI job's content locally, and prove that it blocks (D-48).

There is no CI service behind this repository yet: no remote and no credential. This driver runs
the same two steps the workflow runs, keeps a run id and the artifacts, and exits non-zero when a
step fails, so the job's content and its blocking behaviour can be demonstrated without one.

It is not a CI service. It proves the job and its blocking behaviour, and it proves nothing about
a hosted run id, PR triggers or branch protection.

    python3 scripts/ci_local.py                     # workflow lint, canary and the 29-gate battery
    python3 scripts/ci_local.py --no-gates          # canary only
    python3 scripts/ci_local.py --plant-defect capacity-park
                                                    # the same job on a detached worktree of HEAD
                                                    # with one real defect planted; must fail
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

PLANTED_DEFECTS: dict[str, dict[str, str]] = {
    "capacity-park": {
        "file": "src/pipe/runner.py",
        "find": "    if not result.is_capacity:\n        return None\n",
        "replace": "    if result.is_capacity:\n        return None\n",
        "why": "the park never fires for a data class no provider may serve, so the confidential "
               "project is run instead of parked and canary scenario 1 fails",
    },
}


def _run(name: str, command: list[str], cwd: Path, log_path: Path) -> dict[str, Any]:
    started = time.monotonic()
    finished = subprocess.run(command, cwd=cwd, capture_output=True, text=True, check=False)
    duration = round(time.monotonic() - started, 1)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(f"$ {' '.join(command)}\nexit code: {finished.returncode}\n"
                        f"{finished.stdout}{finished.stderr}", encoding="utf-8")
    tail = (finished.stdout.strip().splitlines() or [""])[-1]
    return {"step": name, "command": " ".join(command), "exit_code": finished.returncode,
            "duration_s": duration, "log": str(log_path), "tail": tail}


def _planted_worktree(defect: str, holder: tempfile.TemporaryDirectory[str]) -> tuple[Path, str]:
    """A detached worktree of HEAD with one real defect planted, and the sentence naming it."""
    spec = PLANTED_DEFECTS[defect]
    path = Path(holder.name) / "tree"
    subprocess.run(["git", "worktree", "add", "--detach", str(path), "HEAD"], cwd=ROOT,
                   check=True, capture_output=True, text=True)
    target = path / spec["file"]
    source = target.read_text(encoding="utf-8")
    if spec["find"] not in source:
        raise SystemExit(f"planted defect {defect}: {spec['find']!r} is not in {spec['file']}")
    target.write_text(source.replace(spec["find"], spec["replace"], 1), encoding="utf-8")
    return path, spec["why"]


def main() -> int:
    parser = argparse.ArgumentParser(description="run the CI job's content locally")
    parser.add_argument("--label", default="local", help="a short name for this run")
    parser.add_argument("--no-gates", action="store_true", help="run the canary only")
    parser.add_argument("--plant-defect", choices=sorted(PLANTED_DEFECTS), default=None,
                        help="run the same job on a worktree of HEAD with one real defect planted")
    args = parser.parse_args()

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_id = f"{stamp}-ci-{args.label}"
    if args.plant_defect:
        run_id = f"{run_id}-planted-{args.plant_defect}"
    artifacts = ROOT / "var" / "ci" / run_id
    artifacts.mkdir(parents=True, exist_ok=True)
    started_at = datetime.now(timezone.utc)

    tree = ROOT
    holder: tempfile.TemporaryDirectory[str] | None = None
    planted = ""
    if args.plant_defect:
        holder = tempfile.TemporaryDirectory(prefix="ci-local-defect-")
        tree, planted = _planted_worktree(args.plant_defect, holder)

    steps = [_run("workflow", [sys.executable, "scripts/workflow_lint.py", ".github/workflows"],
                  tree, artifacts / "workflow-lint.log"),
             _run("canary", [sys.executable, "-m", "pytest", "tests/test_m2_step7_canary.py", "-v"],
                  tree, artifacts / "canary.log")]
    if not args.no_gates:
        steps.append(_run("gates", [sys.executable, "scripts/m1_gates.py",
                                    "--out", str(artifacts / "evidence.json")],
                          tree, artifacts / "gates.log"))

    traces: list[str] = []
    for path in sorted((tree / "var" / "runs").glob("*canary*")):
        if datetime.fromtimestamp(path.stat().st_mtime, timezone.utc) >= started_at:
            shutil.copytree(path, artifacts / "traces" / path.name, dirs_exist_ok=True)
            traces.append(path.name)

    failed = [step for step in steps if step["exit_code"] != 0]
    record = {
        "run_id": run_id,
        "tree": str(tree),
        "planted_defect": args.plant_defect,
        "planted_defect_effect": planted or None,
        "steps": steps,
        "traces_retained": traces,
        "ok": not failed,
        "note": "local driver: proves the job's content and its blocking behaviour, and nothing "
                "about a hosted run id, PR triggers or branch protection",
    }
    (artifacts / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

    if holder is not None:
        subprocess.run(["git", "worktree", "remove", "--force", str(tree)], cwd=ROOT,
                       check=False, capture_output=True, text=True)
        holder.cleanup()

    print(f"run id: {run_id}")
    print(f"artifacts: {artifacts}")
    for step in steps:
        print(f"  {step['step']:<7} exit {step['exit_code']:>2} {step['duration_s']:>7.1f}s  "
              f"{step['tail'][:90]}")
    print(f"traces retained: {len(traces)}")
    if planted:
        print(f"planted defect: {args.plant_defect} - {planted}")
    if failed:
        print("FAIL: " + ", ".join(f"{s['step']} exited {s['exit_code']}" for s in failed))
        return 1
    print("PASS: every step exited 0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
