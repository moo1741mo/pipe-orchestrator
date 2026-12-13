"""Every guard on the transition table, exercised.

The state machine is the part of M1 that decides what may happen next, so each
guard gets a test that tries to sneak past it.
"""
from __future__ import annotations

import pytest

from pipe import db, projects, review, runner, state
from pipe.stubs import StubAgents


class CleanGates(StubAgents):
    def gate_scenario(self, stage_key: str, index: int) -> dict:
        return {}


def _set_stage(conn, stage, **fields) -> dict:
    for key, value in fields.items():
        db.x(conn, f"UPDATE stage SET {key} = %s WHERE id = %s", (value, stage["id"]))
    return projects.stage_row(conn, stage["project_id"], stage["stage_key"])


def test_a_transition_to_the_same_state_is_a_no_op(conn, project):
    stage = projects.stage_row(conn, project["id"], "requirements")
    assert state.transition(conn, stage, "ready")["state"] == "ready"


def test_can_transition_knows_the_wildcards() -> None:
    assert state.can_transition("approved", "invalidated") is True
    assert state.can_transition("authoring", "waiting_capacity") is True
    assert state.can_transition("approved", "authoring") is False
    assert state.can_transition("pending", "gating") is False


def test_waiting_capacity_parks_and_resumes(conn, project):
    """A park has to be earned, and the resume has to pass the preconditions again (M2 step 7).

    Before step 7 this test parked a synthetic project with no capacity condition at all, which
    is exactly what the ready -> waiting_capacity guard now refuses. The park is exercised on a
    project whose data class no active provider may serve, and the eligible project is kept as
    the refusal case.
    """
    stage = projects.stage_row(conn, project["id"], "requirements")
    with pytest.raises(state.TransitionRefused, match="not a capacity condition"):
        state.transition(conn, stage, "waiting_capacity", reason="no provider allowed right now")

    secret = projects.create_project(
        conn, name="confidential-guard", data_class="confidential",
        frontend_pack_id="frontend-react", backend_pack_id="backend-node",
    )
    stage = projects.stage_row(conn, secret["id"], "requirements")
    stage = state.transition(conn, stage, "waiting_capacity", reason="no provider allowed right now")
    assert stage["state"] == "waiting_capacity"
    # the return edge runs the preconditions again, so recovery needs the condition to have gone
    db.x(conn, "UPDATE provider SET allowed_data_classes = '{synthetic,public,confidential}' "
               "WHERE id = 'local-stub'")
    stage = state.transition(conn, stage, "ready", reason="capacity back")
    assert stage["state"] == "ready"


def test_stage_without_approval_never_waits_for_one(conn, store, project, tmp_path):
    from pipe import paperrun

    paperrun.run_paper(conn, store, project["name"], outdir=str(tmp_path / "bundles"))
    backend = _set_stage(conn, projects.stage_row(conn, project["id"], "backend"), state="passed")
    assert backend["needs_approval"] is False
    with pytest.raises(state.TransitionRefused, match="needs no approval"):
        state.transition(conn, backend, "awaiting_approval")
    requirements = _set_stage(conn, projects.stage_row(conn, project["id"], "requirements"), state="passed")
    assert requirements["needs_approval"] is True
    with pytest.raises(state.TransitionRefused, match="needs client approval"):
        state.transition(conn, requirements, "approved")


def test_stage_with_approval_cannot_skip_it(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_review(conn, store, stage, verdict="pass", defects=[])
    stage = projects.stage_row(conn, project["id"], "requirements")
    assert stage["state"] == "awaiting_approval"
    with pytest.raises(state.TransitionRefused, match="no client approval recorded"):
        state.transition(conn, stage, "approved")


def test_inner_repair_budget_guard(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    stage = _set_stage(conn, stage, state="gating", inner_repairs_used=3)
    with pytest.raises(state.TransitionRefused, match="inner repair budget spent"):
        state.transition(conn, stage, "repairing")


def test_outer_round_guard(conn, project):
    stage = projects.stage_row(conn, project["id"], "requirements")
    stage = _set_stage(conn, stage, state="failed", outer_round=4)
    with pytest.raises(state.TransitionRefused, match="exceeds the limit"):
        state.transition(conn, stage, "repairing")


def test_invalidation_needs_a_reason(conn, project):
    stage = projects.stage_row(conn, project["id"], "requirements")
    with pytest.raises(state.TransitionRefused, match="needs the upstream change"):
        state.transition(conn, stage, "invalidated")


def test_escalation_paths(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    with pytest.raises(state.TransitionRefused, match="needs a recorded reason"):
        review.record_review(conn, store, stage, verdict="escalate", defects=[])
    early = review.record_review(conn, store, stage, verdict="escalate", defects=[],
                                 evidence_ref="docs/reference/verdict-early.txt")
    assert early["state"] == "escalated"
    assert projects.stage_row(conn, project["id"], "requirements")["escalation_level"] == 1
    # The full walk out of escalation: level 1 means a rerun on a higher tier.
    stage_row = projects.stage_row(conn, project["id"], "requirements")
    higher = state.transition(conn, stage_row, "rerun_on_higher_tier", reason="level 1")
    assert higher["state"] == "rerun_on_higher_tier"
    assert state.transition(conn, higher, "ready", reason="round 4")["state"] == "ready"

    # Level 2 is human takeover, and the level is recorded on the stage.
    takeover = _set_stage(conn, projects.stage_row(conn, project["id"], "design"), state="escalated")
    human = state.transition(conn, takeover, "human_takeover", reason="level 2")
    assert human["state"] == "human_takeover"
    assert human["escalation_level"] == 2


def test_review_refuses_a_verdict_for_a_stage_without_a_critic(conn, store, project, tmp_path):
    from pipe import paperrun

    paperrun.run_paper(conn, store, project["name"], outdir=str(tmp_path / "bundles"))
    stage = _set_stage(conn, projects.stage_row(conn, project["id"], "staging_acceptance"),
                       state="in_review")
    with pytest.raises(review.ReviewError, match="no critic"):
        review.record_review(conn, store, stage, verdict="fail", defects=[])


def test_approval_refused_when_the_bundle_has_stale_versions(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_review(conn, store, stage, verdict="pass", defects=[])
    stage = projects.stage_row(conn, project["id"], "requirements")
    db.x(conn, "UPDATE artifact_version SET status = 'stale' WHERE id = ANY(%s)",
         (list(db.q1(conn, "SELECT version_ids FROM bundle LIMIT 1")["version_ids"]),))
    with pytest.raises(review.ApprovalRefused, match="stale versions"):
        review.record_approval(conn, stage, store, approver="client", role="client", evidence_ref="paper")


def test_invalidation_of_a_stage_that_never_started_is_a_no_op(conn, store, project, tmp_path):
    from pipe import invalidation

    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    artifact = db.q1(conn, "SELECT a.id FROM artifact a JOIN artifact_version v ON v.artifact_id = a.id "
                           "WHERE a.logical_name = 'requirements/prd.json'")
    assert artifact is not None
    report = invalidation.propagate(conn, project_id=project["id"], artifact_id=artifact["id"],
                                    new_version_id="00000000-0000-0000-0000-000000000000")
    # The producing stage goes stale too: its approved output is no longer what the
    # project holds, so it has to re-run and re-approve as well.
    assert report["invalidated_stages"] == ["requirements"]
    # Nothing downstream existed to mark stale, and the change is still logged: a reader
    # of the log has to see the invalidation whether or not a version moved (the mutant
    # that logs only when both happened survived round 4's first mutation run).
    assert db.scalar(conn, "SELECT count(*) FROM event_log WHERE type = 'artifacts.invalidated'") == 1

    unknown = invalidation.propagate(conn, project_id=project["id"],
                                     artifact_id="00000000-0000-0000-0000-000000000000",
                                     new_version_id="00000000-0000-0000-0000-000000000000")
    assert unknown["invalidated_stages"] == []


def test_acknowledge_refuses_a_stage_that_is_not_invalidated(conn, project):
    from pipe import invalidation

    stage = projects.stage_row(conn, project["id"], "requirements")
    with pytest.raises(state.TransitionRefused, match="not invalidated"):
        invalidation.acknowledge_change(conn, stage, actor="owner", note="nothing changed")


def test_an_illegal_transition_is_refused(conn, store, project, tmp_path):
    from pipe import paperrun

    paperrun.run_paper(conn, store, project["name"], outdir=str(tmp_path / "bundles"))
    approved = projects.stage_row(conn, project["id"], "backend")
    assert approved["state"] == "approved"
    with pytest.raises(state.TransitionRefused, match="not a legal transition"):
        state.transition(conn, approved, "authoring")


def test_a_predecessor_that_is_not_approved_blocks_the_next_stage(conn, project):
    design = projects.stage_row(conn, project["id"], "design")
    assert design["state"] == "pending"
    with pytest.raises(state.TransitionRefused, match="predecessor requirements is ready, not approved"):
        state.transition(conn, design, "ready")


def test_the_inner_budget_allows_the_last_repair(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    stage = _set_stage(conn, stage, state="gating",
                       inner_repairs_used=stage["max_inner_repairs"] - 1)
    assert state.transition(conn, stage, "repairing")["state"] == "repairing"


def test_the_last_outer_round_can_still_repair(conn, project):
    stage = projects.stage_row(conn, project["id"], "requirements")
    stage = _set_stage(conn, stage, state="failed", outer_round=stage["max_outer_rounds"])
    assert state.transition(conn, stage, "repairing")["state"] == "repairing"


def test_a_stage_that_needs_approval_can_wait_for_one(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_review(conn, store, stage, verdict="pass", defects=[])
    stage = projects.stage_row(conn, project["id"], "requirements")
    assert stage["state"] == "awaiting_approval"


def test_only_an_approve_decision_counts(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_review(conn, store, stage, verdict="pass", defects=[])
    stage = projects.stage_row(conn, project["id"], "requirements")
    bundle = db.q1(conn, "SELECT * FROM bundle WHERE stage_id = %s", (stage["id"],))
    db.x(conn, """
        INSERT INTO approval (id, stage_id, bundle_id, approver, role, decision, evidence_ref, signed_at)
        VALUES ('00000000-0000-0000-0000-0000000000aa', %s, %s, 'client', 'client',
                'changes', 'paper', now())
    """, (stage["id"], bundle["id"]))
    with pytest.raises(state.TransitionRefused, match="no client approval recorded"):
        state.transition(conn, stage, "approved")


def test_a_consumer_that_is_not_approved_is_left_alone(conn, store, project, tmp_path):
    from pipe import invalidation, paperrun

    paperrun.run_paper(conn, store, project["name"], outdir=str(tmp_path / "bundles"))
    design = _set_stage(conn, projects.stage_row(conn, project["id"], "design"), state="ready")
    artifact = db.q1(conn, "SELECT a.id FROM artifact a WHERE a.logical_name = 'requirements/prd.json'")
    report = invalidation.propagate(conn, project_id=project["id"], artifact_id=artifact["id"],
                                    new_version_id="00000000-0000-0000-0000-000000000000")
    assert design["stage_key"] not in report["invalidated_stages"]
    assert "requirements" in report["invalidated_stages"]


def test_a_version_already_stale_is_not_marked_again(conn, store, project, tmp_path):
    """The other half of the same mutation gap: marking a stale version twice."""
    from pipe import invalidation, paperrun

    paperrun.run_paper(conn, store, project["name"], outdir=str(tmp_path / "bundles"))
    artifact = db.q1(conn, "SELECT a.id FROM artifact a WHERE a.logical_name = 'requirements/prd.json'")
    # a second version of the requirement, authored after design ran: the design stage's
    # versions were built from version 1, so they are downstream of version 2
    _set_stage(conn, projects.stage_row(conn, project["id"], "requirements"), state="ready")
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path / "again"),
                     replay_gates_for_test=True)
    version = db.q1(conn, "SELECT id, version_no FROM artifact_version WHERE artifact_id = %s "
                          "ORDER BY version_no DESC LIMIT 1", (artifact["id"],))
    assert version["version_no"] > 1, "the second run wrote a new version"
    first = invalidation.propagate(conn, project_id=project["id"], artifact_id=artifact["id"],
                                   new_version_id=version["id"])
    assert first["stale_versions"], "the design stage's versions are marked stale"
    stale = db.scalar(conn, "SELECT count(*) FROM artifact_version WHERE status = 'stale'")
    assert stale == len(first["stale_versions"])

    second = invalidation.propagate(conn, project_id=project["id"], artifact_id=artifact["id"],
                                    new_version_id=version["id"])
    assert second["stale_versions"] == [], "a version already stale is skipped, not marked twice"
    assert db.scalar(conn, "SELECT count(*) FROM artifact_version WHERE status = 'stale'") == stale


def test_the_approval_refusal_quotes_twelve_characters_of_the_bundle_hash(conn, store, project, tmp_path):
    """D-35: the slice length is observable text, so it is pinned rather than called equivalent."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = _set_stage(conn, projects.stage_row(conn, project["id"], "requirements"),
                       state="awaiting_approval")
    with pytest.raises(state.TransitionRefused, match=r"bundle [0-9a-f]{12}$"):
        state.transition(conn, stage, "approved")
