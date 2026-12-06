"""Stage state machine, artifact versioning and invalidation (plan sections 2.4, 2.6)."""
from __future__ import annotations

import psycopg
import pytest

from pipe import artifacts, db, invalidation, projects, review, runner, state
from pipe.ids import stable_id
from pipe.store import ArtifactStore
from pipe.stubs import StubAgents


class AlwaysFailingGates(StubAgents):
    """A stub gate runner whose one blocking gate never passes."""

    def gate_scenario(self, stage_key: str, index: int) -> dict:
        return {
            "failures": {
                "G1-03": {
                    "status": "fail",
                    "raw": "$ pipe-gate G1-03 --stage requirements\nvague term\n",
                    "findings": [{"severity": "blocker", "rule_id": "G1-03", "location": "prd.json:7",
                                  "message": "vague term 'robust'"}],
                }
            }
        }


def test_every_state_in_the_plan_is_reachable_in_the_transition_table() -> None:
    reachable = set(state.ALLOWED) | {t for targets in state.ALLOWED.values() for t in targets}
    assert reachable == {
        "pending", "ready", "authoring", "gating", "repairing", "in_review", "passed",
        "awaiting_approval", "approved", "failed", "escalated", "human_takeover",
        "rerun_on_higher_tier", "waiting_capacity", "invalidated",
    }


def test_illegal_transition_is_refused(conn, project):
    stage = projects.stage_row(conn, project["id"], "design")
    with pytest.raises(state.TransitionRefused, match="not a legal transition"):
        state.transition(conn, stage, "authoring")
    assert projects.stage_row(conn, project["id"], "design")["state"] == "pending"


def test_stage_cannot_start_before_its_predecessors_are_approved(conn, project):
    stage = projects.stage_row(conn, project["id"], "design")
    with pytest.raises(state.TransitionRefused, match="predecessor requirements"):
        state.transition(conn, stage, "ready")


def test_happy_path_transitions_and_bundle(conn, store, project, tmp_path):
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))
    assert result["state"] == "in_review"
    assert result["inner_repairs_used"] == 1  # the scripted vague-word failure is repaired once
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_review(conn, store, stage, verdict="pass", defects=[])
    stage = projects.stage_row(conn, project["id"], "requirements")
    assert stage["state"] == "awaiting_approval"
    review.record_approval(conn, stage, approver="client", role="client", evidence_ref="paper:1")
    assert projects.stage_row(conn, project["id"], "requirements")["state"] == "approved"
    assert projects.stage_row(conn, project["id"], "design")["state"] == "ready"


def test_approval_needs_the_right_role(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_review(conn, store, stage, verdict="pass", defects=[])
    stage = projects.stage_row(conn, project["id"], "requirements")
    with pytest.raises(review.ApprovalRefused, match="needs a client approval"):
        review.record_approval(conn, stage, approver="me", role="owner", evidence_ref="paper:1")


def test_approval_against_an_old_bundle_is_refused(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_review(conn, store, stage, verdict="pass", defects=[])
    stage = projects.stage_row(conn, project["id"], "requirements")
    old_hash = db.scalar(conn, "SELECT bundle_hash FROM bundle WHERE stage_id = %s", (stage["id"],))
    # an upstream change after the approval makes the approval stale
    runner.new_version_for_artifact(conn, store, project_ref=project["name"],
                                   logical_name="requirements/prd.json", content="{\"changed\": true}\n")
    assert projects.stage_row(conn, project["id"], "requirements")["state"] == "invalidated"
    with pytest.raises(review.ApprovalRefused):
        review.record_approval(conn, stage, approver="client", role="client",
                               evidence_ref="paper:1", bundle_hash=old_hash)


def test_inner_budget_is_three_then_the_candidate_goes_to_review_as_a_fail_bundle(conn, store, project, tmp_path):
    stub = AlwaysFailingGates()
    result = runner.run_stage(conn, store, project["name"], "requirements", stubs=stub, outdir=str(tmp_path))
    assert result["state"] == "in_review"
    assert result["inner_repairs_used"] == 3
    assert result["blocking_failures"] == ["G1-03"]
    attempts = db.q(conn, "SELECT kind FROM attempt WHERE stage_id = ("
                          "SELECT id FROM stage WHERE project_id = %s AND stage_key = 'requirements') "
                          "ORDER BY inner_index", (project["id"],))
    assert [row["kind"] for row in attempts] == ["author", "repair", "repair", "repair"]
    stage = projects.stage_row(conn, project["id"], "requirements")
    with pytest.raises(state.TransitionRefused, match="blocking gates did not pass"):
        review.record_review(conn, store, stage, verdict="pass", defects=[])


def test_three_failed_rounds_escalate_the_stage(conn, store, project, tmp_path):
    stub = AlwaysFailingGates()
    for round_no in (1, 2, 3):
        runner.run_stage(conn, store, project["name"], "requirements", stubs=stub, outdir=str(tmp_path))
        stage = projects.stage_row(conn, project["id"], "requirements")
        outcome = review.record_review(conn, store, stage, verdict="fail",
                                       defects=[{"id": "D1", "severity": "blocker", "location": "prd.json",
                                                 "description": "vague", "required_fix": "quantify"}])
        if round_no < 3:
            assert outcome["state"] == "repairing"
            assert projects.stage_row(conn, project["id"], "requirements")["outer_round"] == round_no + 1
    assert projects.stage_row(conn, project["id"], "requirements")["state"] == "escalated"


def test_review_fail_produces_a_repair_brief_with_the_defects(conn, store, project, tmp_path):
    from pipe import repair

    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_review(conn, store, stage, verdict="fail",
                         defects=[{"id": "D1", "severity": "major", "location": "prd.json:3",
                                   "description": "missing role", "required_fix": "add the support role"}])
    brief = repair.build_repair_brief(conn, store, projects.stage_row(conn, project["id"], "requirements"))
    assert brief["defect_ids"] == ["D1"]
    assert "Never touch protected paths" in brief["text"]
    assert "add the support role" in brief["text"]


def test_artifacts_are_versioned_with_a_parent_and_content_hash(conn, store, project):
    stage = projects.stage_row(conn, project["id"], "requirements")
    attempt_id = stable_id("t", stage["id"])
    conn.execute(
        "INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id, model_id,"
        " prompt_hash, input_bundle_hash, idempotency_key, status)"
        " VALUES (%s, %s, 1, 0, 'author', 'T1', 'local-stub', 'stub-author-v1', 'p', 'i', 'k', 'ok')",
        (attempt_id, stage["id"]),
    )
    first = artifacts.create_version(conn, store, project_id=project["id"], logical_name="doc.md",
                                     content="one\n", attempt_id=attempt_id)
    second = artifacts.create_version(conn, store, project_id=project["id"], logical_name="doc.md",
                                      content="two\n", attempt_id=attempt_id)
    assert (first["version_no"], second["version_no"]) == (1, 2)
    assert second["parent_version_id"] == first["id"]
    assert first["content_hash"] != second["content_hash"]
    assert db.scalar(conn, "SELECT status FROM artifact_version WHERE id = %s", (first["id"],)) == "superseded"


def test_invalidation_marks_transitive_downstream_versions_stale(conn, store, project, tmp_path):
    from pipe import paperrun

    result = paperrun.run_paper(conn, store, project["name"], outdir=str(tmp_path))
    assert result["completed"] is True
    prd = artifacts.get_artifact(conn, project["id"], "requirements/prd.json")
    assert prd is not None
    before = db.q(conn, "SELECT id, status FROM artifact_version")
    stale_before = [row for row in before if row["status"] == "stale"]
    assert stale_before == []

    outcome = runner.new_version_for_artifact(conn, store, project_ref=project["name"],
                                             logical_name="requirements/prd.json",
                                             content="{\"project\": \"golden-synthetic\", \"v\": 2}\n")
    # The producing stage is invalidated too: its own artifact changed under it.
    assert sorted(outcome["invalidated_stages"]) == sorted([
        "backend", "contract_schema", "design", "frontend", "handoff", "integration",
        "qa_security", "requirements", "staging_acceptance",
    ])
    assert len(outcome["stale_versions"]) > 10
    assert projects.stage_row(conn, project["id"], "requirements")["state"] == "invalidated"
    assert projects.stage_row(conn, project["id"], "design")["state"] == "invalidated"


def test_acknowledging_a_change_returns_the_stage_to_ready(conn, store, project, tmp_path):
    from pipe import paperrun

    paperrun.run_paper(conn, store, project["name"], outdir=str(tmp_path))
    runner.new_version_for_artifact(conn, store, project_ref=project["name"],
                                   logical_name="requirements/prd.json", content="{}\n")
    # re-run and re-approve the changed stage first: a stage cannot go ready while a
    # predecessor is still invalidated
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_review(conn, store, stage, verdict="pass", defects=[])
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_approval(conn, stage, approver="client", role="client", evidence_ref="paper:2")

    stage = projects.stage_row(conn, project["id"], "design")
    assert stage["state"] == "invalidated"
    stage = invalidation.acknowledge_change(conn, stage, actor="owner", note="design unaffected")
    assert stage["state"] == "ready"


def test_run_refuses_when_an_input_artifact_is_stale(conn, store, project, tmp_path):
    from pipe import paperrun

    paperrun.run_paper(conn, store, project["name"], outdir=str(tmp_path))
    runner.new_version_for_artifact(conn, store, project_ref=project["name"],
                                   logical_name="requirements/prd.json", content="{}\n")
    with pytest.raises(runner.RunRefused):
        runner.run_stage(conn, store, project["name"], "backend", outdir=str(tmp_path))


def test_change_request_records_its_impact(conn, project, tmp_path, store):
    from pipe import changes, paperrun

    paperrun.run_paper(conn, store, project["name"], outdir=str(tmp_path))
    row = changes.add(conn, project["name"], origin_stage_key="contract_schema",
                      description="add a currency table")
    assert set(row["impact_json"]["stale_stages"]) >= {"backend", "frontend", "integration"}
    decided = changes.decide(conn, str(row["id"]), decision="loop_back", decided_by="owner")
    assert decided["decision"] == "loop_back"


def test_event_log_is_append_only(conn, project):
    from pipe import events

    events.log_event(conn, "test", "test.event", {"a": 1}, project_id=project["id"])
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        conn.execute("UPDATE event_log SET type = 'changed'")
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        conn.execute("DELETE FROM event_log")


def test_artifact_store_round_trip(tmp_path) -> None:
    store = ArtifactStore(tmp_path)
    digest, ref = store.put("content\n")
    assert store.get(ref) == "content\n"
    assert store.path_for(ref).name == digest


def test_the_first_file_fault_point_fires_after_exactly_one_file(conn, store, project, tmp_path,
                                                                 monkeypatch):
    """D-33: the fault point sits between the first and second file, not after the last one.

    This is a kill suite for the runner.py mutation gate, so the assertion is on the state
    the point sees: with the comparison flipped it fires after the last file instead.
    """
    from pipe import runner as runner_mod

    seen: list[int] = []

    def record(name: str) -> None:
        if name == "artifacts-between-files":
            seen.append(int(db.scalar(conn, "SELECT count(*) FROM artifact_version")))

    monkeypatch.setattr(runner_mod, "_fault_point", record)
    runner_mod.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))
    assert seen and seen[0] == 1, (
        "the first time the point fires, exactly one file has been stored; with the comparison "
        f"flipped it fires after the last file instead: {seen}")


def test_a_failing_stub_gate_records_the_replay_duration(conn, store, project, tmp_path):
    """D-33: the replay duration of a scripted failing gate is a pinned number, not a loose one."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))
    durations = {row["duration_ms"] for row in db.q(
        conn, "SELECT duration_ms FROM gate_result WHERE status <> 'pass'")}
    assert durations == {55}, f"the scripted duration moved: {sorted(durations)}"


def test_a_spent_inner_budget_says_so_in_the_transition_reason(conn, store, project, tmp_path):
    """D-33: the reason on the move to review distinguishes spent budget from a clean pass."""
    db.x(conn, "UPDATE stage_def SET max_inner_repairs = 0 WHERE key = 'requirements'")
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))
    row = db.q1(conn, "SELECT payload_json FROM event_log WHERE type = 'stage.transition' "
                      "ORDER BY id DESC LIMIT 1")
    assert row["payload_json"]["reason"] == "inner repair budget spent"
