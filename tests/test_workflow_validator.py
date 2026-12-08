"""The workflow validator, held to the defect it exists for.

Run 6 of the hosted workflow failed with "Unrecognized named-value: 'runner'" and created no jobs,
because a workflow-level env referenced a context that does not exist above a job. These tests keep
the validator honest about that exact form, and about the form the first fix attempt used.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
VALIDATOR = ROOT / "scripts" / "workflow_lint.py"
BROKEN = ROOT / "fixtures" / "workflows" / "broken-context.yml"
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"


def _run(path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(VALIDATOR), str(path)],
                          capture_output=True, text=True, check=False)


def test_the_validator_rejects_the_form_that_made_the_workflow_invalid() -> None:
    finished = _run(BROKEN)
    assert finished.returncode == 1, finished.stdout
    assert "context 'runner' is not allowed in workflow env" in finished.stdout
    assert f"{BROKEN}:4:" in finished.stdout, "the first offending line is named"
    assert f"{BROKEN}:5:" in finished.stdout, "the second offending line is named"
    assert "available contexts are github, inputs, secrets, vars" in finished.stdout


def test_the_validator_rejects_the_runner_context_in_a_job_environment(tmp_path) -> None:
    broken = tmp_path / "job-env.yml"
    broken.write_text(
        "name: b\non: push\njobs:\n  c:\n    runs-on: ubuntu-latest\n    env:\n"
        "      D: ${{ runner.temp }}/x\n    steps:\n      - run: echo ok\n", encoding="utf-8")
    finished = _run(broken)
    assert finished.returncode == 1, finished.stdout
    assert "context 'runner' is not allowed in job env" in finished.stdout


def test_a_step_may_use_the_runner_context(tmp_path) -> None:
    """The check is about scope, not about forbidding the context: inside a step it is allowed."""
    good = tmp_path / "step-env.yml"
    good.write_text(
        "name: g\non: push\njobs:\n  c:\n    runs-on: ubuntu-latest\n    steps:\n"
        "      - run: echo hi\n        env:\n          D: ${{ runner.temp }}/x\n", encoding="utf-8")
    finished = _run(good)
    assert finished.returncode == 0, finished.stdout


def test_the_repository_workflow_passes_the_validator() -> None:
    finished = _run(WORKFLOW)
    assert finished.returncode == 0, finished.stdout


def test_the_make_target_pins_the_version_and_verifies_the_digest() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert re.search(r"^ACTIONLINT_VERSION \?= \d+\.\d+\.\d+$", makefile, re.MULTILINE), (
        "the validator version is pinned in one place, not taken as whatever is latest")
    assert re.search(r"^ACTIONLINT_SHA256 \?= [0-9a-f]{64}$", makefile, re.MULTILINE), (
        "the fetched archive is pinned to a digest")
    assert "sha256sum -c -" in makefile, "the digest is checked before the archive is unpacked"
    assert "scripts/workflow_lint.py" in makefile, "the target runs the offline check too"


def test_the_hosted_workflow_runs_the_validator_before_the_canary() -> None:
    """The gap this closes: the check existed and the hosted workflow never called it.

    The step has to sit before the capability precheck as well as before the canary. If it ran
    after the precheck, a workflow that would not validate would be reported as a missing runner
    capability, which is the wrong diagnosis and the one that hid run 6 for a whole leg.
    """
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    steps = workflow["jobs"]["canary"]["steps"]
    runs = [str(step.get("run") or "") for step in steps]
    lint = [index for index, run in enumerate(runs) if "make workflow-lint" in run]
    canary = [index for index, run in enumerate(runs) if "make canary" in run]
    precheck = [index for index, step in enumerate(steps) if step.get("id") == "precheck"]
    assert lint, "the hosted canary job must run the project's own workflow check"
    assert canary, "the hosted canary job must still run the canary"
    assert precheck, "the capability precheck must stay in the hosted canary job"
    assert lint[0] < precheck[0] < canary[0], (
        "the check must run before the capability precheck and before the canary")
    assert not steps[lint[0]].get("if"), "the check must be unconditional: it blocks"
