"""An unfilled checklist is repaired before the stage reaches review.

The hole this closes: the author's JSON schema required a ``checklist`` key, not one entry per
catalog item, and no gate read the list. A live run on golden-synthetic-4 answered none of the 14
requirements items, every gate passed, and the bundle printed 14 MISSING lines while the stage
went to in_review. The bundle told the truth; nothing acted on it.
"""
from __future__ import annotations

from pathlib import Path

import psycopg
import pytest

from pipe import db, runner
from pipe.stubs import StubAgents


class _EmptyChecklistAuthor(StubAgents):
    """An author that answers nothing, and a repair that answers everything."""

    def author_output(self, stage_key: str) -> dict:
        output = super().author_output(stage_key)
        output["checklist"] = []
        return output

    def gate_scenario(self, stage_key: str, index: int) -> dict:
        return {}  # every gate passes, so the checklist is the only thing that can send it back


class _NeverFillsChecklist(_EmptyChecklistAuthor):
    def repair_output(self, stage_key: str, defects: list[dict]) -> dict:
        output = super().repair_output(stage_key, defects)
        output["checklist"] = []
        return output


def test_an_empty_checklist_is_repaired_before_the_stage_reaches_review(
        conn: psycopg.Connection, store, project, tmp_path: Path) -> None:
    result = runner.run_stage(conn, store, project["name"], "requirements",
                              stubs=_EmptyChecklistAuthor(), outdir=str(tmp_path), replay_gates_for_test=True)
    assert result["inner_repairs_used"] >= 1, "the unfilled checklist costs a repair, not a pass"
    from pipe import db

    reason = db.q1(conn, "SELECT payload_json FROM event_log WHERE type = 'checklist.incomplete' "
                         "ORDER BY ts DESC LIMIT 1")
    assert reason is not None, "the checklist itself is the reason the submission was sent back"
    text = Path(result["bundle_path"]).read_text()
    assert "MISSING" not in text, "the repaired submission answers every item"
    assert result["checklist_gaps"] == []


def test_the_repair_brief_names_the_items_that_were_not_answered(
        conn: psycopg.Connection, store, project, tmp_path: Path, monkeypatch) -> None:
    seen: list[list[str]] = []
    from pipe import repair as repair_mod

    original = repair_mod.build_repair_brief

    def capture(*args, **kwargs):
        seen.append(list(kwargs.get("checklist_gaps") or []))
        return original(*args, **kwargs)

    monkeypatch.setattr(repair_mod, "build_repair_brief", capture)
    runner.run_stage(conn, store, project["name"], "requirements",
                     stubs=_EmptyChecklistAuthor(), outdir=str(tmp_path), replay_gates_for_test=True)
    assert seen and seen[0], "the brief carries the gaps instead of an empty defect list"
    assert any(gap.startswith("C1-01") for gap in seen[0])


def test_a_spent_budget_reaches_review_with_the_gaps_named_not_hidden(
        conn: psycopg.Connection, store, project, tmp_path: Path) -> None:
    result = runner.run_stage(conn, store, project["name"], "requirements",
                              stubs=_NeverFillsChecklist(), outdir=str(tmp_path), replay_gates_for_test=True)
    assert result["state"] == "in_review"
    assert len(result["checklist_gaps"]) == 14, "every unanswered item is named in the result"
    text = Path(result["bundle_path"]).read_text()
    assert "C1-01 | MISSING" in text, "and the bundle still prints it honestly"


def _to_awaiting_approval(conn, store, project):
    from pipe import projects, review

    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_review(conn, store, stage, verdict="pass", defects=[])
    stage = projects.stage_row(conn, project["id"], "requirements")
    assert stage["state"] == "awaiting_approval"
    return stage


def test_an_incomplete_bundle_cannot_be_approved(conn: psycopg.Connection, store, project,
                                                 tmp_path: Path) -> None:
    """Proved on the approval path, not in the renderer: the row is never written."""
    from pipe import projects, review

    runner.run_stage(conn, store, project["name"], "requirements",
                     stubs=_NeverFillsChecklist(), outdir=str(tmp_path), replay_gates_for_test=True)
    stage = _to_awaiting_approval(conn, store, project)
    with pytest.raises(review.ApprovalRefused) as refused:
        review.record_approval(conn, stage, store, approver="the owner", role="client",
                               evidence_ref="general instruction", bundle_hash=None)
    assert "checklist items are unanswered" in str(refused.value)
    assert projects.stage_row(conn, project["id"], "requirements")["state"] == "awaiting_approval"
    assert db.q(conn, "SELECT id FROM approval WHERE stage_id = %s", (stage["id"],)) == []


def test_a_complete_bundle_can_still_be_approved(conn: psycopg.Connection, store, project,
                                                 tmp_path: Path) -> None:
    from pipe import projects, review

    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = _to_awaiting_approval(conn, store, project)
    outcome = review.record_approval(conn, stage, store, approver="the owner", role="client",
                                     evidence_ref="review of the bundle", bundle_hash=None)
    assert outcome["state"] == "approved"
    assert projects.stage_row(conn, project["id"], "requirements")["state"] == "approved"
