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


def _workflow() -> dict:
    return yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))


def test_the_row_state_build_and_dump_are_one_step() -> None:
    """The build writes the rows and the dump reads them, so a step boundary between them is a hole.

    On the run for e07b3bf the cluster was gone by the step after the battery: the build met a socket
    path with no server behind it and the dump then failed inside pg_dump. Two steps meant two
    chances for that, and the dump's own comment says a dump of a database the battery never wrote is
    an empty file that looks like evidence. One step is the fix, and this is the check that the two
    commands stay in it: a step that runs one of them alone fails here.
    """
    steps = _workflow()["jobs"]["gates"]["steps"]
    running = [step for step in steps
               if isinstance(step.get("run"), str) and "m2_row_state.py" in step["run"]]
    builds = [step for step in running if "m2_row_state.py build" in step["run"]]
    dumps = [step for step in running if "m2_row_state.py dump" in step["run"]]
    assert len(builds) == 1, f"the build is in {len(builds)} steps, not one"
    assert len(dumps) == 1, f"the dump is in {len(dumps)} steps, not one"
    assert builds[0] is dumps[0], (
        "the build and the dump are in different steps, so the cluster can go away between them")
    assert "always()" in str(builds[0].get("if")), (
        "the row-state step does not run when the battery fails, so a red battery leaves no state")


def test_the_remote_tip_guard_reads_the_tip_after_the_push_it_guards() -> None:
    """A guard that runs before the push checks a tip the push has not moved yet.

    The defect this replaced was a carrier step printing a commit it never landed. The check that
    catches it has to come after the push, in the same step, and compare the remote to the local
    HEAD rather than to anything the earlier steps wrote down.
    """
    steps = _workflow()["jobs"]["gates"]["steps"]
    pushing = [step for step in steps
               if isinstance(step.get("run"), str) and "git push origin" in step["run"]]
    assert len(pushing) == 1, f"{len(pushing)} steps push the record, not one"
    run = pushing[0]["run"]
    assert "git ls-remote" in run, "the step that pushes does not read the remote tip back"
    assert run.index("git ls-remote") > run.index("git push origin"), (
        "the remote tip is read before the push, so the guard is checking a tip the push has not "
        "moved")
    assert "git rev-parse HEAD" in run, (
        "the guard does not compare the remote tip to the commit it pushed")


def _gates_job() -> dict:
    return _workflow()["jobs"]["gates"]


def test_the_gates_job_record_carries_its_own_verdict() -> None:
    """A job whose record cannot say whether it passed is a job nobody can act on.

    On the run for 86f39e6 the battery did not reach its end, so evidence.json was never written,
    and the commit step copied it with a fallback and said nothing. The record that landed had the
    row state and the capture and no verdict. The commit step now copies both documents when they
    exist and fails after the push when either is missing, so a run with no verdict is red and says
    which document is absent rather than looking green because the files it copied were the ones
    that happened to be there.
    """
    steps = _gates_job()["steps"]
    committing = [step for step in steps
                  if isinstance(step.get("run"), str) and "git push origin" in step["run"]]
    assert len(committing) == 1
    run = committing[0]["run"]
    for required in ("evidence.json", "execution-status.json"):
        assert required in run, f"the commit step does not handle {required}"
        assert f'"$GATE_ARTIFACT_DIR"/{required} var/m2ev/ 2>/dev/null || true' not in run, (
            f"{required} is still copied with a fallback, so its absence is not a failure")
    assert "missing from the record" in run, (
        "the commit step does not fail when a verdict document is missing")
    assert run.index("missing from the record") > run.index("git push origin"), (
        "the step fails before it commits, so a red run loses the row state it did produce")


def test_the_gates_job_records_how_long_it_took() -> None:
    """The battery grew when M2-CHAOS joined the set, and a ceiling should be seen before it is hit.

    The job's timeout is a runner limit and costs no money, so it was raised; but raising it without
    recording the duration would only move the discovery of the next ceiling. The execution-status
    record carries the elapsed seconds, read from the marker the first step touches.
    """
    steps = _gates_job()["steps"]
    status = [step for step in steps
              if isinstance(step.get("run"), str) and '"job": "gates"' in step["run"]]
    assert len(status) == 1, f"the gates execution-status record is in {len(status)} steps"
    assert "elapsed_seconds" in status[0]["run"], (
        "the gates record does not say how long the job took")
    assert ".started" in status[0]["run"], (
        "the elapsed time is not measured from the marker the first step touches")
    assert int(_gates_job()["timeout-minutes"]) >= 90, (
        f"the gates job timeout is {_gates_job()['timeout-minutes']} minutes, and the battery ran "
        f"61 minutes on the run for 86f39e6")
