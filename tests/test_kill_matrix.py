"""D-06: a real SIGKILL of a child process at three points, and at a random moment.

Round 3's evidence was a single test at one point, and the "kill" was a literal
``os._exit(137)`` inside runner.py: exit code 137 from the process itself, not a
signal. Here a child process is spawned, the parent waits for the named point, then
sends SIGKILL, which the child cannot catch or fake. The resumed run must not
duplicate an attempt, an artifact version, an idempotency key or a gate result.
"""
from __future__ import annotations

import os
import random
import subprocess
import sys
import time
from pathlib import Path

import pytest

from pipe import db, paperrun, projects, runner
from pipe.store import ArtifactStore

ROOT = Path(__file__).resolve().parents[1]
STAGE = "requirements"


def counts(conn) -> dict[str, int]:
    return {
        # Work attempts only: the critic pass is its own attempt kind, present at every stage since M4,
        # and a clean run has one of those per authoring attempt. It is still counted by distinct_keys
        # below, so a duplicated critic attempt fails the idempotency assertion rather than slipping past.
        "attempts": db.scalar(conn, "SELECT count(*) FROM attempt WHERE kind <> 'critic'"),
        "versions": db.scalar(conn, "SELECT count(*) FROM artifact_version"),
        "gate_results": db.scalar(conn, "SELECT count(*) FROM gate_result"),
        "bundles": db.scalar(conn, "SELECT count(*) FROM bundle"),
        "distinct_keys": db.scalar(
            conn, "SELECT count(DISTINCT idempotency_key) FROM attempt WHERE kind <> 'critic'"),
        "distinct_gate_pairs": db.scalar(
            conn, "SELECT count(*) FROM (SELECT DISTINCT attempt_id, gate_def_id FROM gate_result) AS pairs"),
        "distinct_versions": db.scalar(
            conn, "SELECT count(*) FROM (SELECT DISTINCT artifact_id, version_no FROM artifact_version) AS v"),
    }


def spawn(dsn: str, project_name: str, tmp_path: Path, *, point: str | None = None) -> subprocess.Popen:
    env = dict(os.environ)
    env.update({
        "PYTHONPATH": str(ROOT / "src"),
        "PIPE_STORE": str(tmp_path / "store"),
        "PIPE_VAR": str(tmp_path / "var"),
        "PIPE_BUNDLES": str(tmp_path / "var" / "bundles"),
    })
    if point:
        env["PIPE_KILL_AT"] = point
        env["PIPE_KILL_MARKER"] = str(tmp_path / f"marker-{point}")
    return subprocess.Popen(
        [sys.executable, "-c", "from pipe.cli import main; raise SystemExit(main(replay_gates_for_test=True))",
         "--dsn", dsn, "run", project_name, STAGE],
        cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def make_project(conn, name: str, *stores: ArtifactStore) -> dict:
    """A project with its test briefs. The briefs are content addressed, so each store that a run
    may read them from is given the same text."""
    project = projects.create_project(conn, name=name, data_class="synthetic",
                                      frontend_pack_id="frontend-react", backend_pack_id="backend-node")
    for brief_name, text in paperrun.GOLDEN_BRIEFS.items():
        projects.register_brief(conn, stores[0], project["id"], brief_name, text, actor="test")
        for other in stores[1:]:
            other.put(text)
    return project


@pytest.mark.parametrize("point,expected_state", [
    ("attempt", "authoring"),
    ("artifacts", "authoring"),
    ("gates", "gating"),
    # D-31: the points inside a phase, and around the bundle, not only between phases.
    ("artifacts-between-files", "authoring"),
    ("gates-between-results", "gating"),
    ("bundle-created", "gating"),
])
def test_a_sigkill_at_a_named_point_resumes_without_duplicate_work(
        point: str, expected_state: str, conn, dsn, tmp_path):
    project = make_project(conn, f"kill-{point}", ArtifactStore(tmp_path / "store"))
    marker = tmp_path / f"marker-{point}"
    child = spawn(dsn, project["name"], tmp_path, point=point)
    deadline = time.time() + 120
    while time.time() < deadline and not marker.exists() and child.poll() is None:
        time.sleep(0.05)
    if not marker.exists():
        out, err = child.communicate(timeout=60)
        pytest.fail(f"the child never reached {point} (rc={child.returncode})\n{out}\n{err}")
    child.kill()                      # SIGKILL: not catchable, not a chosen exit code
    child.wait(timeout=60)
    assert child.returncode == -9, f"the child was not killed by a signal: rc={child.returncode}"

    stage = projects.stage_row(conn, project["id"], STAGE)
    assert stage["state"] == expected_state
    before = counts(conn)
    assert before["attempts"] >= 1, f"{point}: the attempt row must survive the kill"
    assert before["distinct_keys"] == before["attempts"]

    store = ArtifactStore(tmp_path / "store")
    result = runner.run_stage(conn, store, project["name"], STAGE, outdir=str(tmp_path / "bundles"),
                              replay_gates_for_test=True)
    assert result["state"] == "in_review"

    after = counts(conn)
    assert after["attempts"] == max(2, before["attempts"]), \
        f"{point}: author + one repair, exactly as a clean run"
    assert after["distinct_keys"] == after["attempts"], f"{point}: a duplicate attempt idempotency key"
    assert after["distinct_versions"] == after["versions"], f"{point}: a duplicate artifact version"
    assert after["distinct_gate_pairs"] == after["gate_results"], f"{point}: a duplicate gate result"
    assert after["bundles"] == 1
    if point == "gates":
        gates_per_attempt = after["gate_results"] // after["attempts"]
        assert gates_per_attempt > 0
        assert before["gate_results"] == gates_per_attempt, \
            "the killed run had recorded one attempt's gate results"


def test_a_signal_at_a_random_point_and_moment_never_duplicates_work(conn, dsn, tmp_path):
    """The random loop the verdict asked for: which point and which instant vary per run.

    The child stops at a named point and the parent kills it there after a random delay,
    so the signal arrives at a moment nothing chose. The run takes well under a tenth of
    a second, so a kill at a random instant of a free-running child would land during
    interpreter startup and prove nothing about resuming work.
    """
    order = random.sample(["attempt", "artifacts", "gates"], 3)
    for index, point in enumerate(order):
        project = make_project(conn, f"kill-random-{index}",
                               ArtifactStore(tmp_path / "store"),
                               ArtifactStore(tmp_path / f"run{index}" / "store"))
        child = spawn(dsn, project["name"], tmp_path / f"run{index}", point=point)
        marker = tmp_path / f"run{index}" / f"marker-{point}"
        deadline = time.time() + 120
        while time.time() < deadline and not marker.exists() and child.poll() is None:
            time.sleep(0.02)
        if not marker.exists():
            out, err = child.communicate(timeout=60)
            pytest.fail(f"the child never reached {point} (rc={child.returncode})\n{out}\n{err}")
        delay = random.uniform(0.0, 0.30)
        time.sleep(delay)
        child.kill()
        child.wait(timeout=60)
        assert child.returncode == -9, f"{point}: the child was not killed by a signal (rc={child.returncode})"

        stage = projects.stage_row(conn, project["id"], STAGE)
        assert stage["state"] in ("ready", "authoring", "gating", "repairing")
        store = ArtifactStore(tmp_path / f"run{index}" / "store")
        result = runner.run_stage(conn, store, project["name"], STAGE,
                                  outdir=str(tmp_path / f"run{index}" / "bundles"), replay_gates_for_test=True)
        assert result["state"] == "in_review", f"{point}: the run did not finish after a kill"

        rows = db.q(
            conn,
            "SELECT count(*) AS n, count(DISTINCT a.idempotency_key) AS keys FROM attempt a "
            "JOIN stage s ON s.id = a.stage_id WHERE s.project_id = %s",
            (project["id"],),
        )
        assert rows[0]["n"] == rows[0]["keys"], f"{point}: duplicate attempt key"
        pairs = db.q(
            conn,
            "SELECT count(*) AS n FROM (SELECT DISTINCT g.attempt_id, g.gate_def_id FROM gate_result g "
            "JOIN attempt a ON a.id = g.attempt_id JOIN stage s ON s.id = a.stage_id "
            "WHERE s.project_id = %s) AS pairs",
            (project["id"],),
        )
        total = db.scalar(
            conn,
            "SELECT count(*) FROM gate_result g JOIN attempt a ON a.id = g.attempt_id "
            "JOIN stage s ON s.id = a.stage_id WHERE s.project_id = %s",
            (project["id"],),
        )
        assert pairs[0]["n"] == total, f"{point}: duplicate gate result"
        versions = db.q(
            conn,
            "SELECT count(*) AS n FROM (SELECT DISTINCT v.artifact_id, v.version_no FROM artifact_version v "
            "JOIN artifact a ON a.id = v.artifact_id WHERE a.project_id = %s) AS d",
            (project["id"],),
        )
        stored = db.scalar(
            conn,
            "SELECT count(*) FROM artifact_version v JOIN artifact a ON a.id = v.artifact_id "
            "WHERE a.project_id = %s",
            (project["id"],),
        )
        assert versions[0]["n"] == stored, f"{point}: duplicate artifact version"


def test_a_kill_between_two_files_resumes_with_the_complete_output_set(conn, dsn, tmp_path):
    """D-31: a partial output set is completed, never accepted as complete.

    The kill lands after the first of the three files the stub author writes. Round 4's
    _store_output returned early whenever the attempt had any version, so a resumed run
    would have kept one file and called the set complete.
    """
    project = make_project(conn, "kill-between-files", ArtifactStore(tmp_path / "store"))
    marker = tmp_path / "marker-artifacts-between-files"
    child = spawn(dsn, project["name"], tmp_path, point="artifacts-between-files")
    deadline = time.time() + 120
    while time.time() < deadline and not marker.exists() and child.poll() is None:
        time.sleep(0.05)
    if not marker.exists():
        out, err = child.communicate(timeout=60)
        pytest.fail(f"the child never reached the point (rc={child.returncode})\n{out}\n{err}")
    child.kill()
    child.wait(timeout=60)
    assert child.returncode == -9

    stage = projects.stage_row(conn, project["id"], STAGE)
    attempt = db.q1(conn, "SELECT * FROM attempt WHERE stage_id = %s ORDER BY started_at LIMIT 1",
                    (stage["id"],))
    names = {row["logical_name"] for row in db.q(
        conn,
        "SELECT a.logical_name FROM artifact_version v JOIN artifact a ON a.id = v.artifact_id "
        "WHERE v.produced_by_attempt_id = %s",
        (attempt["id"],))}
    assert len(names) == 1, f"the kill should land after one file, not {sorted(names)}"

    store = ArtifactStore(tmp_path / "store")
    result = runner.run_stage(conn, store, project["name"], STAGE, outdir=str(tmp_path / "bundles"),
                              replay_gates_for_test=True)
    assert result["state"] == "in_review"
    names = {row["logical_name"] for row in db.q(
        conn,
        "SELECT a.logical_name FROM artifact_version v JOIN artifact a ON a.id = v.artifact_id "
        "WHERE v.produced_by_attempt_id = %s",
        (attempt["id"],))}
    assert names == {f"{STAGE}/prd.json", f"{STAGE}/feasibility.json", f"{STAGE}/agent_output.json"}
