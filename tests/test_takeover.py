"""Plan 4.4 level 2: the human takeover is a transition with a record (M1 closure).

The reviewer refused PASS because the takeover the plan requires was never recorded. These
tests hold the record to what the plan asks: the stage moves escalated -> human_takeover
through the state machine, the level goes to 2, and the audit log carries one row naming
who took the stage over, the decision, what it authorizes and where the decision was given.
"""
from __future__ import annotations

import json

import pytest

from pipe import db, events, projects, state


def _escalated(conn, project) -> dict:
    stage = projects.stage_row(conn, project["id"], "design")
    db.x(conn, "UPDATE stage SET state = 'escalated', escalation_level = 1 WHERE id = %s",
         (stage["id"],))
    return projects.stage_row(conn, project["id"], "design")


def test_the_takeover_is_a_transition_and_leaves_one_record(conn, project):
    stage = _escalated(conn, project)
    record = state.record_human_takeover(
        conn, stage,
        actor="owner:Muhammed Mustafa",
        decision="fix_by_hand",
        authorizes=["close D-02", "close D-45", "one final battery", "independent closure review"],
        evidence_ref="telegram:70334134",
        note="recorded from his own yes to the takeover question",
    )
    assert record["from_state"] == "escalated"
    assert record["to_state"] == "human_takeover"
    assert record["escalation_level"] == 2
    assert record["event_id"] > 0
    assert record["recorded_at"]
    row = projects.stage_row(conn, project["id"], "design")
    assert row["state"] == "human_takeover"
    assert row["escalation_level"] == 2
    logged = db.q1(conn, "SELECT actor, type, payload_json FROM event_log WHERE id = %s",
                   (record["event_id"],))
    assert logged["type"] == "stage.human_takeover"
    assert logged["actor"] == "owner:Muhammed Mustafa"
    payload = logged["payload_json"]
    assert payload["decision"] == "fix_by_hand"
    assert payload["evidence_ref"] == "telegram:70334134"
    assert payload["authorizes"] == ["close D-02", "close D-45", "one final battery",
                                     "independent closure review"]
    # the transition itself is logged as well, so the state change is traceable on its own
    transitions = [row for row in events.events_for(conn, project["id"], limit=20)
                   if row["type"] == "stage.transition"]
    assert transitions, "the takeover left no stage.transition event"
    assert json.loads(json.dumps(transitions[0]["payload_json"]))["to"] == "human_takeover"


def test_a_takeover_needs_an_escalated_stage(conn, project):
    stage = projects.stage_row(conn, project["id"], "design")
    db.x(conn, "UPDATE stage SET state = 'in_review' WHERE id = %s", (stage["id"],))
    stage = projects.stage_row(conn, project["id"], "design")
    with pytest.raises(state.TransitionRefused, match="recorded on an escalated stage"):
        state.record_human_takeover(conn, stage, actor="owner:X", decision="fix_by_hand",
                                    authorizes=["a"], evidence_ref="telegram:1")


def test_a_takeover_needs_the_evidence_and_the_scope(conn, project):
    stage = _escalated(conn, project)
    with pytest.raises(state.TransitionRefused, match="needs who took it"):
        state.record_human_takeover(conn, stage, actor="owner:X", decision="fix_by_hand",
                                    authorizes=["a"], evidence_ref="  ")
    with pytest.raises(state.TransitionRefused, match="needs who took it"):
        state.record_human_takeover(conn, stage, actor="owner:X", decision="fix_by_hand",
                                    authorizes=[], evidence_ref="telegram:1")


def test_a_takeover_needs_one_of_the_plans_decisions(conn, project):
    stage = _escalated(conn, project)
    with pytest.raises(state.TransitionRefused, match="unknown takeover decision"):
        state.record_human_takeover(conn, stage, actor="owner:X", decision="pass",
                                    authorizes=["a"], evidence_ref="telegram:1")
