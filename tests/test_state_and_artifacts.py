"""Stage state machine, artifact versioning and invalidation (plan sections 2.4, 2.6)."""
from __future__ import annotations

import json

import psycopg
import pytest

from pipe import artifacts, attempts, db, invalidation, projects, review, runner, state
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
        # M2 plan revision 4: a provider that cannot serve the call, and an ambiguous
        # call waiting for someone to reconcile its usage.
        "waiting_provider", "waiting_reconciliation",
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
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path),
                              replay_gates_for_test=True)
    assert result["state"] == "in_review"
    assert result["inner_repairs_used"] == 1  # the scripted vague-word failure is repaired once
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_review(conn, store, stage, verdict="pass", defects=[])
    stage = projects.stage_row(conn, project["id"], "requirements")
    assert stage["state"] == "awaiting_approval"
    review.record_approval(conn, stage, store, approver="client", role="client", evidence_ref="paper:1")
    assert projects.stage_row(conn, project["id"], "requirements")["state"] == "approved"
    assert projects.stage_row(conn, project["id"], "design")["state"] == "ready"


def test_approval_needs_the_right_role(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_review(conn, store, stage, verdict="pass", defects=[])
    stage = projects.stage_row(conn, project["id"], "requirements")
    with pytest.raises(review.ApprovalRefused, match="needs a client approval"):
        review.record_approval(conn, stage, store, approver="me", role="owner", evidence_ref="paper:1")


def test_approval_against_an_old_bundle_is_refused(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_review(conn, store, stage, verdict="pass", defects=[])
    stage = projects.stage_row(conn, project["id"], "requirements")
    old_hash = db.scalar(conn, "SELECT bundle_hash FROM bundle WHERE stage_id = %s", (stage["id"],))
    # an upstream change after the approval makes the approval stale
    runner.new_version_for_artifact(conn, store, project_ref=project["name"],
                                   logical_name="requirements/prd.json", content="{\"changed\": true}\n")
    assert projects.stage_row(conn, project["id"], "requirements")["state"] == "invalidated"
    with pytest.raises(review.ApprovalRefused):
        review.record_approval(conn, stage, store, approver="client", role="client",
                               evidence_ref="paper:1", bundle_hash=old_hash)


def test_inner_budget_is_three_then_the_candidate_goes_to_review_as_a_fail_bundle(conn, store, project, tmp_path):
    stub = AlwaysFailingGates()
    result = runner.run_stage(conn, store, project["name"], "requirements", stubs=stub, outdir=str(tmp_path),
                              replay_gates_for_test=True)
    assert result["state"] == "in_review"
    assert result["inner_repairs_used"] == 3
    assert result["blocking_failures"] == ["G1-03"]
    # Work attempts: the critic pass is its own kind and judges each of these rather than adding work.
    attempts = db.q(conn, "SELECT kind FROM attempt WHERE stage_id = ("
                          "SELECT id FROM stage WHERE project_id = %s AND stage_key = 'requirements') "
                          "AND kind <> 'critic' ORDER BY inner_index", (project["id"],))
    assert [row["kind"] for row in attempts] == ["author", "repair", "repair", "repair"]
    stage = projects.stage_row(conn, project["id"], "requirements")
    with pytest.raises(state.TransitionRefused, match="blocking gates did not pass"):
        review.record_review(conn, store, stage, verdict="pass", defects=[])


def test_three_failed_rounds_escalate_the_stage(conn, store, project, tmp_path):
    stub = AlwaysFailingGates()
    for round_no in (1, 2, 3):
        runner.run_stage(conn, store, project["name"], "requirements", stubs=stub, outdir=str(tmp_path),
                         replay_gates_for_test=True)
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

    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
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


def test_the_latest_eligible_version_skips_an_attempt_that_did_not_succeed(conn, store, project):
    """An attempt that has not succeeded must not have its version served as the latest output.

    The newer row belongs to an attempt that is still parked, so the older accepted version is the
    artifact's latest eligible output. When that attempt succeeds, its version becomes eligible.
    """
    stage = projects.stage_row(conn, project["id"], "requirements")
    accepted_id = stable_id("t", stage["id"])
    unfinished_id = stable_id("t2", stage["id"])
    insert = (
        "INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,"
        " model_id, pinned_model_id, pinned_provider_id, serving_model_id, serving_provider_id,"
        " serving_transport, prompt_hash, input_bundle_hash, idempotency_key, status)"
        " VALUES (%s, %s, 1, %s, 'author', 'T1', 'local-stub', 'stub-author-v1', 'stub-author-v1',"
        " 'local-stub', %s, %s, %s, 'p', 'i', %s, %s)"
    )
    conn.execute(insert, (accepted_id, stage["id"], 0, "stub-author-v1", "local-stub", "stub",
                          "k-ok", "ok"))
    conn.execute(insert, (unfinished_id, stage["id"], 1, None, None, None, "k-parked", "parked"))
    accepted = artifacts.create_version(conn, store, project_id=project["id"], logical_name="doc.md",
                                        content="one\n", attempt_id=accepted_id, status="approved")
    unfinished = artifacts.create_version(conn, store, project_id=project["id"], logical_name="doc.md",
                                          content="two\n", attempt_id=unfinished_id)
    artifacts.set_status(conn, accepted["id"], "approved")

    def latest_ids() -> list[str]:
        return [row["id"] for row in artifacts.latest_project_versions(conn, project["id"])]

    assert unfinished["version_no"] > accepted["version_no"], "the unfinished attempt wrote the newer row"
    assert unfinished["id"] not in latest_ids(), "an unfinished attempt's work is not served"
    assert latest_ids() == [accepted["id"]], "the accepted version is still the latest eligible one"

    attempts.finish(conn, unfinished_id, status="ok", output_version_ids=[unfinished["id"]],
                    serving_transport="stub")
    assert latest_ids() == [unfinished["id"]], "a successful attempt makes its version eligible"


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
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_review(conn, store, stage, verdict="pass", defects=[])
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_approval(conn, stage, store, approver="client", role="client", evidence_ref="paper:2")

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
        runner.run_stage(conn, store, project["name"], "backend", outdir=str(tmp_path), replay_gates_for_test=True)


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
    runner_mod.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path),
                         replay_gates_for_test=True)
    assert seen and seen[0] == 1, (
        "the first time the point fires, exactly one file has been stored; with the comparison "
        f"flipped it fires after the last file instead: {seen}")


def test_a_failing_stub_gate_records_the_replay_duration(conn, store, project, tmp_path):
    """D-33: the replay duration of a scripted failing gate is a pinned number, not a loose one."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    durations = {row["duration_ms"] for row in db.q(
        conn, "SELECT duration_ms FROM gate_result WHERE status <> 'pass'")}
    assert durations == {55}, f"the scripted duration moved: {sorted(durations)}"


def test_a_spent_inner_budget_says_so_in_the_transition_reason(conn, store, project, tmp_path):
    """D-33: the reason on the move to review distinguishes spent budget from a clean pass."""
    db.x(conn, "UPDATE stage_def SET max_inner_repairs = 0 WHERE key = 'requirements'")
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    row = db.q1(conn, "SELECT payload_json FROM event_log WHERE type = 'stage.transition' "
                      "ORDER BY id DESC LIMIT 1")
    assert row["payload_json"]["reason"] == "inner repair budget spent"


class MixedGateStatuses(StubAgents):
    """A stub gate runner that returns one failing gate and one gate that could not run."""

    def gate_scenario(self, stage_key: str, index: int) -> dict:
        return {
            "failures": {
                "G1-02": {
                    "status": "fail",
                    "raw": "$ pipe-gate G1-02 --stage requirements\nvague term\n",
                    "findings": [{"severity": "blocker", "rule_id": "G1-02", "location": "prd.json:7",
                                  "message": "vague term 'robust'"}],
                },
                "G1-05": {
                    "status": "error",
                    "raw": "$ pipe-gate G1-05 --stage requirements\ntraceback: the tool crashed\n",
                    "findings": [{"severity": "blocker", "rule_id": "G1-05", "location": "prd.json",
                                  "message": "the gate tool crashed before it reported"}],
                },
            }
        }


def test_each_gate_status_records_its_own_exit_code(conn, store, project, tmp_path):
    """D-33: pass, fail and error each record their own exit code, and error is not fail.

    The stub replay is the only thing in M1 that writes an exit code, so these three
    numbers are the runner's own mapping and nothing else. A gate that could not run
    records 2: a crash and a finding are different evidence.
    """
    db.x(conn, "UPDATE stage_def SET max_inner_repairs = 0 WHERE key = 'requirements'")
    runner.run_stage(conn, store, project["name"], "requirements",
                     stubs=MixedGateStatuses(), outdir=str(tmp_path), replay_gates_for_test=True)
    rows = {row["gate_def_id"]: (row["status"], row["exit_code"]) for row in db.q(
        conn, "SELECT gate_def_id, status, exit_code FROM gate_result")}
    assert rows["G1-02"] == ("fail", 1), rows
    assert rows["G1-05"] == ("error", 2), rows
    passing = {code for status, code in rows.values() if status == "pass"}
    assert passing == {0}, f"a passing gate records 0: {sorted(passing)}"


def test_the_stub_attempt_records_its_token_counts(conn, store, project, tmp_path):
    """D-33: the author attempt and the repair attempt record the stub's own token counts."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    rows = db.q(conn, "SELECT kind, status, tokens_in, tokens_out FROM attempt ORDER BY inner_index, kind")
    assert rows, "the run recorded no attempt"
    finished = [row for row in rows if row["status"] == "ok" and row["kind"] != "critic"]
    assert {row["kind"] for row in finished} >= {"author", "repair"}, rows
    assert {row["tokens_out"] for row in finished} == {400}, rows
    assert all(row["tokens_in"] and row["tokens_in"] > 0 for row in finished), rows


def test_a_passing_stub_gate_records_the_replay_duration(conn, store, project, tmp_path):
    """D-33: a passing gate records the stub's own 40 ms, which is not a failure's 55 ms."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    durations = {row["duration_ms"] for row in db.q(
        conn, "SELECT duration_ms FROM gate_result WHERE status = 'pass'")}
    assert durations == {40}, f"the passing replay duration moved: {sorted(durations)}"


def test_the_summary_artifact_is_written_with_sorted_keys(conn, store, project, tmp_path):
    """D-33: agent_output.json is canonical JSON, so the same run writes the same bytes."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    row = db.q1(
        conn,
        "SELECT v.storage_ref FROM artifact_version v JOIN artifact a ON a.id = v.artifact_id "
        "WHERE a.logical_name = 'requirements/agent_output.json' ORDER BY v.version_no DESC LIMIT 1",
    )
    text = store.get(row["storage_ref"])
    assert text == json.dumps(json.loads(text), indent=2, sort_keys=True) + "\n", (
        "the summary keys are not in the order they are inserted, so unsorted output differs")


def test_the_author_attempt_counts_its_prompt_in_quarter_tokens(conn, store, project, tmp_path):
    """D-33: tokens_in is the recorded prompt's length over four, and the prompt is the one pinned."""
    from pipe import prompt as prompt_mod
    from pipe.hashing import sha256_text

    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    row = db.q1(conn, "SELECT * FROM attempt WHERE kind = 'author' AND status = 'ok' "
                      "ORDER BY inner_index LIMIT 1")
    stage = projects.stage_row(conn, project["id"], "requirements")
    upstream = prompt_mod.upstream_versions(conn, project, stage)
    text = prompt_mod.build_author_prompt(
        conn, store, project=project, stage=stage, catalog=runner._catalog(),
        upstream_versions=upstream, brief=projects.latest_brief(conn, store, project["id"], "intake"),
    )
    assert sha256_text(text) == row["prompt_hash"], "the rebuilt prompt is not the one the attempt ran"
    assert row["tokens_in"] == len(text) // 4, (
        f"tokens_in {row['tokens_in']} is not the prompt length {len(text)} over four")


def test_a_failed_stage_is_refused_with_the_state_it_is_in(conn, store, project, tmp_path):
    """D-33: a stage that cannot be run names its own state instead of falling through."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    state.transition(conn, stage, "failed", actor="reviewer", reason="review failed")
    with pytest.raises(runner.RunRefused, match="failed and cannot be run"):
        runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)


def test_a_review_repair_writes_the_change_log_onto_each_defect(conn, store, project, tmp_path):
    """D-33: a repair prompted by a failing review records what it changed on the defect."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_review(conn, store, stage, verdict="fail",
                         defects=[{"id": "D1", "severity": "major", "location": "prd.json:3",
                                   "description": "missing role", "required_fix": "add the support role"}])
    assert projects.stage_row(conn, project["id"], "requirements")["state"] == "repairing"
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    row = db.q1(conn, "SELECT change_log FROM defect WHERE local_id = 'D1'")
    assert row["change_log"] is not None, "the repair recorded nothing on the defect it was asked to fix"
    assert row["change_log"]["status"] == "fixed", row["change_log"]
    assert row["change_log"]["verification"], row["change_log"]


def test_the_repair_attempt_counts_its_prompt_in_quarter_tokens(conn, store, project, tmp_path, monkeypatch):
    """D-33: the repair attempt records its own prompt's length over four."""
    from pipe import prompt as prompt_mod
    from pipe.hashing import sha256_text

    seen: list[str] = []
    real = prompt_mod.build_repair_prompt

    def record(*args, **kwargs):
        text = real(*args, **kwargs)
        seen.append(text)
        return text

    monkeypatch.setattr(prompt_mod, "build_repair_prompt", record)
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    assert seen, "the run built no repair prompt"
    rows = db.q(conn, "SELECT * FROM attempt WHERE kind = 'repair' AND status = 'ok' ORDER BY inner_index")
    assert len(rows) == len(seen), (len(rows), len(seen))
    for row, text in zip(rows, seen, strict=True):
        assert sha256_text(text) == row["prompt_hash"], "the recorded prompt is not the one that ran"
        assert row["tokens_in"] == len(text) // 4, (
            f"tokens_in {row['tokens_in']} is not the prompt length {len(text)} over four")


def test_a_gate_spec_without_a_duration_uses_the_replay_default(conn, store, project, tmp_path):
    """D-33: a scripted gate that states no duration records the stub's 55 ms default."""
    db.x(conn, "UPDATE stage_def SET max_inner_repairs = 0 WHERE key = 'requirements'")
    runner.run_stage(conn, store, project["name"], "requirements",
                     stubs=MixedGateStatuses(), outdir=str(tmp_path), replay_gates_for_test=True)
    durations = {row["duration_ms"] for row in db.q(
        conn, "SELECT duration_ms FROM gate_result WHERE status <> 'pass'")}
    assert durations == {55}, f"the default replay duration moved: {sorted(durations)}"


def test_live_dispatch_runs_reviewed_command_and_records_non_replay_evidence(conn, store, project, tmp_path):
    from pipe import gate_sandbox, gates, live_gates

    argv = ('/usr/bin/python3', '-I', '-B', '/work/check.py')
    probe = gate_sandbox.run(['/usr/bin/python3', '-I', '-B', '--version'], tmp_path)
    assert probe.exit_code == 0, probe.stderr
    tool_version = probe.stdout.strip().lower()
    gate = 'dispatch-real-command'
    db.x(conn, "INSERT INTO gate_def (id, version, stage_key, name, command, parser, blocking) "
               "VALUES (%s,1,'requirements',%s,%s,'json',true)",
         (gate, gate, json.dumps(list(argv), separators=(',', ':'))))
    plan = live_gates.GatePlan(
        (('check.py', b'import sys\nprint(\'{"findings": []}\')\nprint("dispatch sentinel", file=sys.stderr)\n'),),
        ((gate, 1),), (live_gates.GateSpec(gate, 1, argv, tool_version),))

    class NoReplay(StubAgents):
        def gate_scenario(self, stage_key, index):
            pytest.fail('a live plan may not consult gate replay')

    result = runner.run_stage(conn, store, project['name'], 'requirements', stubs=NoReplay(),
                              outdir=str(tmp_path), gate_plan=lambda _: plan)
    row, = gates.results_for_bundle(conn, result['bundle_id'])
    assert (row['gate_def_id'], row['status'], row['tool_version']) == (gate, 'pass', tool_version)
    assert 'dispatch sentinel' in store.get(row['raw_output_ref'])


@pytest.mark.parametrize('entry', [runner.run_stage, runner._run_stage])
@pytest.mark.parametrize('ambiguous', [False, True])
def test_stage_refuses_implicit_or_ambiguous_gate_modes_without_authoring(
        conn, store, project, entry, ambiguous):
    def no_plan_selection(_):
        pytest.fail('invalid gate mode evaluated a plan')

    options = {'gate_plan': no_plan_selection, 'replay_gates_for_test': True} if ambiguous else {}
    stage = projects.stage_row(conn, project['id'], 'requirements')
    with pytest.raises(runner.RunRefused, match='exactly one reviewed live gate plan'):
        entry(conn, store, project['name'], 'requirements', **options)
    assert projects.stage_row(conn, project['id'], 'requirements')['state'] == stage['state']
    assert not db.q(conn, 'SELECT id FROM attempt')


def test_dispatch_refuses_missing_and_conflicting_modes_without_recording(conn, store, project):
    """Even a direct call to the writer boundary must not replay or evaluate a conflicting plan."""
    stage = projects.stage_row(conn, project['id'], 'requirements')

    class NoReplay(StubAgents):
        def gate_scenario(self, stage_key, index):
            pytest.fail('invalid gate mode reached replay')

    def no_plan_selection(_):
        pytest.fail('invalid gate mode evaluated a plan')

    for options in ({}, {'gate_plan': no_plan_selection, 'replay_gates_for_test': True}):
        with pytest.raises(runner.RunRefused, match='exactly one reviewed live gate plan'):
            runner._record_gates(conn, store, stage, {'id': 'not a gate attempt'}, NoReplay(), 0,
                                 source_tree_hash='invalid-mode-test', **options)
    assert not db.q(conn, 'SELECT id FROM gate_result')


def test_defect_change_log_jsonb_stores_both_key_orders_identically(conn, store, project, tmp_path):
    """Pin the schema premise behind the existing sort_keys equivalence."""
    runner.run_stage(conn, store, project['name'], 'requirements', outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project['id'], 'requirements')
    review.record_review(conn, store, stage, verdict='fail', defects=[
        {'id': 'D1', 'severity': 'major', 'location': 'prd.json:3',
         'description': 'missing role', 'required_fix': 'add the support role'},
    ])
    first = {'status': 'fixed', 'verification': 'checked'}
    other_order = {'verification': 'checked', 'status': 'fixed'}
    encoded = [json.dumps(first, sort_keys=False), json.dumps(other_order, sort_keys=False)]
    assert encoded[0] != encoded[1]
    observed = []
    for value in encoded:
        db.x(conn, "UPDATE defect SET change_log = %s WHERE local_id = 'D1'", (value,))
        row = db.q1(conn, "SELECT pg_typeof(change_log)::text AS type, change_log, "
                          "change_log::text AS stored_text FROM defect WHERE local_id = 'D1'")
        assert row['type'] == 'jsonb' and row['change_log'] == first
        observed.append(row['stored_text'])
    assert observed[0] == observed[1]
