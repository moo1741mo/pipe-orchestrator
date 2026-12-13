"""The repair seam, as the first real agent will meet it (D-43)."""
from __future__ import annotations

import json

from pipe import db, projects, protected, repair, review, runner


def test_the_repair_brief_carries_the_previous_version_and_the_real_protected_list(conn, store, project,
                                                                                   tmp_path):
    """D-43: the brief named versions and hashes only, and listed eight of ~60 patterns."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_review(conn, store, stage, verdict="fail",
                         defects=[{"id": "D1", "severity": "major", "location": "prd.json:3",
                                   "description": "missing role", "required_fix": "add the support role"}])
    brief = repair.build_repair_brief(conn, store, projects.stage_row(conn, project["id"], "requirements"))
    text = brief["text"]
    row = db.q1(
        conn,
        "SELECT v.storage_ref FROM artifact_version v JOIN artifact a ON a.id = v.artifact_id "
        "WHERE a.logical_name = 'requirements/prd.json' ORDER BY v.version_no DESC LIMIT 1",
    )
    assert row is not None
    first_line = store.get(row["storage_ref"]).strip().splitlines()[0]
    assert first_line in text, "the brief must carry the previous version, not only its hash"
    patterns = protected.protected_paths_for(conn, project)
    assert len(patterns) > 40, len(patterns)
    for pattern in ("conftest.py", "pyproject.toml", "package-lock.json"):
        assert pattern in text, pattern


def test_a_repair_change_log_is_a_list_of_entries(conn, store, project, tmp_path):
    """D-43: REPAIR_ROLE asks for a list; the stub and the runner used a map keyed by id."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    row = db.q1(
        conn,
        "SELECT v.storage_ref FROM artifact_version v JOIN artifact a ON a.id = v.artifact_id "
        "WHERE a.logical_name = 'requirements/agent_output.json' ORDER BY v.version_no DESC LIMIT 1",
    )
    assert row is not None
    summary = json.loads(store.get(row["storage_ref"]))
    assert isinstance(summary["change_log"], list), summary["change_log"]
    assert all("id" in entry for entry in summary["change_log"]), summary["change_log"]
