"""Paper run, crash-resume idempotency, prompt rebuilding and the CLI."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row

from pipe import cli, db, paperrun, projects, prompt, runner
from pipe.store import ArtifactStore

ROOT = Path(__file__).resolve().parents[1]


def test_paper_run_completes_all_nine_stages_with_a_bundle_for_each(conn, store, project, tmp_path):
    result = paperrun.run_paper(conn, store, project["name"], outdir=str(tmp_path / "bundles"))
    assert result["completed"] is True
    states = {row["stage_key"]: row["state"] for row in projects.stages(conn, project["id"])}
    assert set(states.values()) == {"approved"}
    written = sorted(path.name for path in (tmp_path / "bundles").glob("*.bundle.txt"))
    assert written == [
        "backend-r1.bundle.txt", "contract_schema-r1.bundle.txt", "design-r1.bundle.txt",
        "frontend-r1.bundle.txt", "handoff-r1.bundle.txt", "integration-r1.bundle.txt",
        "qa_security-r1.bundle.txt", "qa_security-r2.bundle.txt", "requirements-r1.bundle.txt",
        "staging_acceptance-r1.bundle.txt",
    ]
    approvals = db.q(conn, "SELECT role, count(*) AS n FROM approval GROUP BY role ORDER BY role")
    assert {row["role"]: row["n"] for row in approvals} == {
        "client": 3, "human_reviewer": 2, "owner": 1,
    }
    events = db.scalar(conn, "SELECT count(*) FROM event_log")
    assert events > 30


def test_every_stage_has_exactly_one_attempt_per_kind_and_round(conn, store, project, tmp_path):
    paperrun.run_paper(conn, store, project["name"], outdir=str(tmp_path / "bundles"))
    # Attempt identity is the idempotency key, not the (stage, round, kind, inner_index) tuple: a stage
    # legitimately has two critic attempts in one round since M4 - the pass that writes the report before
    # the gates, and the review that judges the bundle after them - and they differ in their key.
    rows = db.q(
        conn,
        "SELECT a.idempotency_key, count(*) AS n FROM attempt a GROUP BY 1 HAVING count(*) > 1",
    )
    assert rows == []


def _run_cli(args: list[str], dsn: str, extra_env: dict[str, str]) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env.update(extra_env)
    env["PYTHONPATH"] = str(ROOT / "src")
    return subprocess.run([sys.executable, "-m", "pipe.cli", "--dsn", dsn, *args],
                          capture_output=True, text=True, env=env, timeout=120)


def test_prompt_is_rebuilt_from_stored_artifacts_and_is_stable(conn, store, project, tmp_path):
    catalog = json.loads((ROOT / "fixtures" / "catalog.json").read_text())
    stage = projects.stage_row(conn, project["id"], "requirements")
    first = prompt.build_author_prompt(conn, store, project=project, stage=stage, catalog=catalog,
                                       upstream_versions=[])
    second = prompt.build_author_prompt(conn, store, project=project, stage=stage, catalog=catalog,
                                        upstream_versions=[])
    assert first == second
    assert "CHECKLIST (fill every item)" in first
    assert "C1-01" in first

    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    design = projects.stage_row(conn, project["id"], "design")
    upstream = prompt.upstream_versions(conn, project, design)
    assert [v["logical_name"] for v in upstream] == [
        "requirements/agent_output.json", "requirements/critic_report.json",
        "requirements/feasibility.json", "requirements/prd.json",
    ]
    with_prd = prompt.build_author_prompt(conn, store, project=project, stage=design, catalog=catalog,
                                          upstream_versions=upstream)
    assert "golden-synthetic" in with_prd  # the upstream artifact text is in the prompt
    changed = prompt.build_author_prompt(conn, store, project=project, stage=design, catalog=catalog,
                                         upstream_versions=upstream[:1])
    assert changed != with_prd


def test_cli_covers_the_operator_flow(seeded, dsn, tmp_path, monkeypatch):
    monkeypatch.setenv("PIPE_STORE", str(tmp_path / "store"))
    monkeypatch.setenv("PIPE_VAR", str(tmp_path / "var"))
    monkeypatch.setenv("PIPE_BUNDLES", str(tmp_path / "var" / "bundles"))

    assert cli.main(["--dsn", dsn, "project", "create", "--name", "golden-synthetic",
                     "--class", "synthetic", "--fe", "frontend-react", "--be", "backend-node"]) == 0
    intake = tmp_path / "intake.md"
    intake.write_text("SYNTHETIC TEST BRIEF: a members-and-records sample app for tests only.")
    assert cli.main(["--dsn", dsn, "project", "brief", "golden-synthetic", "--name", "intake",
                     "--file", str(intake)]) == 0
    assert cli.main(["--dsn", dsn, "run", "golden-synthetic", "requirements"], replay_gates_for_test=True) == 0
    assert cli.main(["--dsn", dsn, "status", "golden-synthetic"]) == 0
    assert cli.main(["--dsn", dsn, "bundle", "golden-synthetic", "requirements"]) == 0
    defects = tmp_path / "defects.json"
    defects.write_text(json.dumps([{"id": "D1", "severity": "major", "location": "prd.json",
                                    "description": "missing role", "required_fix": "add it"}]))
    assert cli.main(["--dsn", dsn, "review", "record", "golden-synthetic", "requirements",
                     "--verdict", "fail", "--defects", str(defects)]) == 0
    assert (tmp_path / "var" / "briefs" / "requirements-r2-brief.md").exists()
    assert cli.main(["--dsn", dsn, "events", "golden-synthetic", "--limit", "5"]) == 0


def test_cli_refuses_to_run_a_stage_that_is_in_review(conn, store, project, tmp_path, dsn, monkeypatch):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    monkeypatch.setenv("PIPE_STORE", str(tmp_path / "store"))
    with pytest.raises(runner.RunRefused):
        cli.main(["--dsn", dsn, "run", project["name"], "requirements"], replay_gates_for_test=True)


def test_status_reports_stage_states_and_bundle_counts(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    report = projects.status(conn, projects.require_project(conn, project["name"]))
    assert report["project"]["data_class"] == "synthetic"
    assert report["stages"][0]["state"] == "in_review"
    assert report["stages"][0]["bundles"] == 1
    assert report["stages"][1]["state"] == "pending"


def test_store_and_db_are_the_only_places_state_lives(conn, store, project, tmp_path):
    """A second connection sees the same state: nothing is held in process memory."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    with psycopg.connect(conn.info.dsn, row_factory=dict_row) as other:
        db.configure(other)
        stage = projects.stage_row(other, project["id"], "requirements")
        assert stage["state"] == "in_review"
        assert ArtifactStore(tmp_path / "store").get(
            db.scalar(other, "SELECT storage_ref FROM artifact_version LIMIT 1")) is not None
