"""The four D-44 items: two weak guards, a second writer, and a cascade that stops early."""
from __future__ import annotations

from pathlib import Path

import pytest

from pipe import db, invalidation, projects, review, runner, state

ROOT = Path(__file__).resolve().parents[1]


def _set_stage(conn, stage, **fields) -> dict:
    for key, value in fields.items():
        db.x(conn, f"UPDATE stage SET {key} = %s WHERE id = %s", (value, stage["id"]))
    return projects.stage_row(conn, stage["project_id"], stage["stage_key"])


def test_a_free_text_reason_does_not_satisfy_the_invalidation_guard(conn, project):
    """D-44a: transition() seeds ctx["reason"], so any sentence used to pass the guard."""
    stage = projects.stage_row(conn, project["id"], "requirements")
    with pytest.raises(state.TransitionRefused, match="needs the upstream change"):
        state.transition(conn, stage, "invalidated", reason="because I said so")


def test_an_escalation_needs_the_reviewers_reference_not_the_bundles_hash(conn, store, project, tmp_path):
    """D-44c: the system's own bundle hash is not a reason a person gave."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    with pytest.raises(state.TransitionRefused, match="not the bundle's own hash"):
        review.record_review(conn, store, stage, verdict="escalate", defects=[])
    outcome = review.record_review(conn, store, stage, verdict="escalate", defects=[],
                                   evidence_ref="docs/reference/verdict-early.txt")
    assert outcome["state"] == "escalated"


def test_a_stage_mid_run_is_invalidated_when_its_input_changes(conn, store, project, tmp_path):
    """D-44d: the cascade used to stop at the review states, leaving a running stage stale."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_review(conn, store, stage, verdict="pass", defects=[])
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_approval(conn, stage, store, approver="client", role="client", evidence_ref="paper:1")
    runner.run_stage(conn, store, project["name"], "design", outdir=str(tmp_path), replay_gates_for_test=True)
    design = _set_stage(conn, projects.stage_row(conn, project["id"], "design"), state="authoring")
    assert design["state"] == "authoring"
    artifact = db.q1(conn, "SELECT a.id FROM artifact a WHERE a.logical_name = 'requirements/prd.json'")
    assert artifact is not None
    report = invalidation.propagate(conn, project_id=project["id"], artifact_id=artifact["id"],
                                    new_version_id="00000000-0000-0000-0000-000000000000")
    assert "design" in report["invalidated_stages"], report
    assert projects.stage_row(conn, project["id"], "design")["state"] == "invalidated"


def test_the_round_column_has_one_writer():
    """D-44b: review.py wrote stage.outer_round itself, beside state.begin_round."""
    writers = sorted(
        path.name for path in (ROOT / "src" / "pipe").glob("*.py")
        if "UPDATE stage SET outer_round" in path.read_text(encoding="utf-8")
    )
    assert writers == ["state.py"], writers
