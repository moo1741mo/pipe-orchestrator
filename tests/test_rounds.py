"""D-22: round, reviewer and verdict are derived from the review rows.

Round 3's header said "round 2 of 3" while its ask said round 3, because the round was
a hard-coded UPDATE and the reviews were written with a fixed reviewer and verdict.
These tests drive three real rounds through the state machine and read the header.
"""
from __future__ import annotations

from pathlib import Path

from pipe import db, projects, registry, review, runner, state


def _fail(conn, store, project, defect_id="D1", reviewer="critic"):
    stage = projects.stage_row(conn, project["id"], "requirements")
    return review.record_review(
        conn, store, stage, verdict="fail", reviewer=reviewer,
        defects=[{"id": defect_id, "severity": "major", "location": "requirements/prd.json",
                  "description": "no deletion story", "required_fix": "add one"}],
    )


def test_three_recorded_rounds_are_derived_from_the_review_rows(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    assert projects.stage_row(conn, project["id"], "requirements")["outer_round"] == 1

    _fail(conn, store, project, "D1")
    stage = projects.stage_row(conn, project["id"], "requirements")
    assert stage["outer_round"] == 2, "the round after a failed review is the next one"
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)

    _fail(conn, store, project, "D2")
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    assert stage["outer_round"] == 3

    rounds = [row["outer_round"] for row in state.review_rounds(conn, stage["id"])]
    assert rounds == [1, 2], "two reviews are recorded; the third round is in review now"
    assert state.derive_round(conn, stage["id"], stage["outer_round"]) == 3

    outcome = _fail(conn, store, project, "D3")
    assert outcome["state"] == "escalated", "a third failed round escalates; there is no round 4 here"
    assert [row["outer_round"] for row in state.review_rounds(conn, stage["id"])] == [1, 2, 3]


def test_the_header_round_is_the_derived_round_and_says_so(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    _fail(conn, store, project)
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path),
                              replay_gates_for_test=True)
    text = Path(result["bundle_path"]).read_text()
    assert "outer_round: 2 of 3" in text
    assert "round_source: outer_round is derived from the review rows" in text


def test_the_round_column_is_a_cache_not_the_source_of_truth(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    _fail(conn, store, project)
    stage = projects.stage_row(conn, project["id"], "requirements")
    db.x(conn, "UPDATE stage SET outer_round = 9 WHERE id = %s", (stage["id"],))
    assert state.derive_round(conn, stage["id"], 9) == 2, \
        "the derived round comes from the review rows, so a wrong column value cannot invent a round"


def test_the_reviewer_and_verdict_are_stored_as_recorded(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    _fail(conn, store, project, reviewer="claude")
    row = db.q1(conn, "SELECT reviewer, verdict, evidence_ref FROM review ORDER BY outer_round DESC LIMIT 1")
    assert row["reviewer"] == "claude"
    assert row["verdict"] == "fail"
    assert row["evidence_ref"].startswith("bundle:"), "a stored review names the bundle it judged"


def test_the_attempt_records_the_pinned_author_not_a_stub_default(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    attempt = db.q1(conn, "SELECT provider_id, model_id FROM attempt WHERE kind = 'author'")
    pin = registry.model_pin(conn, "requirements", "author")
    assert (attempt["provider_id"], attempt["model_id"]) == (pin["provider_id"], pin["model_id"])

    from pipe import selfbundle

    selfbundle.ensure_stage_def(conn)
    m1_pin = registry.model_pin(conn, "m1_gate", "author")
    assert m1_pin is not None, "the M1 gate stage must have its own author pin"
    assert m1_pin["model_id"] == "escalation-author-r4", \
        "the M1 bundle is authored by the escalation author, not by stub-author-v1"


def test_versions_accumulate_across_rounds_instead_of_resetting(conn, store, project, tmp_path):
    import shutil

    from pipe import paths
    from pipe.stubs import StubAgents

    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    first = [row["version_no"] for row in db.q(
        conn,
        "SELECT v.version_no FROM artifact_version v JOIN artifact a ON a.id = v.artifact_id "
        "WHERE a.logical_name = 'requirements/prd.json' ORDER BY v.version_no")]
    _fail(conn, store, project)
    # round 2 authors a changed document: an unchanged one is reused (same bytes, same
    # version), so a second version only exists because the author actually wrote again
    fixtures = tmp_path / "fixtures"
    shutil.copytree(paths.fixtures_dir(), fixtures)
    prd = fixtures / "stubs" / "requirements" / "files" / "prd.json"
    prd.write_text(prd.read_text(encoding="utf-8") + "\n")
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path),
                     stubs=StubAgents(fixtures), replay_gates_for_test=True)
    versions = db.q(
        conn,
        "SELECT v.version_no FROM artifact_version v JOIN artifact a ON a.id = v.artifact_id "
        "WHERE a.logical_name = 'requirements/prd.json' ORDER BY v.version_no",
    )
    numbers = [row["version_no"] for row in versions]
    assert numbers[:len(first)] == first, "round 2 keeps round 1's versions"
    assert max(numbers) > max(first), "round 2 added a version instead of resetting to 1"
    assert numbers == list(range(1, len(numbers) + 1)), f"versions are not contiguous: {numbers}"


def test_the_prior_round_section_reads_the_recorded_review(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    _fail(conn, store, project, "D7")
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path),
                              replay_gates_for_test=True)
    text = Path(result["bundle_path"]).read_text()
    prior = text.split("6. PRIOR ROUND")[1].split("7. ARTIFACTS")[0]
    assert "round 1 verdict fail" in prior
    assert "D7" in prior


def test_the_derived_round_has_no_off_by_one(conn, store, project, tmp_path):
    """The mutants that survived round 4's first mutation run: +1 read as +2, and 1 as 2.

    The review rows are written directly so the stage's own round column stays where the
    test puts it: a run would move it, and then the off-by-one branches would never be
    taken.
    """
    from pipe import state

    stage = projects.stage_row(conn, project["id"], "requirements")
    assert state.derive_round(conn, stage["id"], 1) == 1, "no reviews yet: the next round is 1"

    db.x(conn, """
        INSERT INTO review (id, stage_id, outer_round, reviewer, bundle_id, verdict, evidence_ref)
        VALUES ('00000000-0000-0000-0000-00000000aa01', %s, 1, 'claude', NULL, 'fail', 'file:v.txt')
    """, (stage["id"],))
    assert state.derive_round(conn, stage["id"], 1) == 1, "a round already reviewed keeps its number"
    assert state.derive_round(conn, stage["id"], 99) == 2, "the next round is the highest reviewed plus one"

    stage = projects.stage_row(conn, project["id"], "requirements")
    assert stage["outer_round"] == 1, "the review row alone does not move the stage"
    moved = state.begin_round(conn, stage, actor="operator", reason="test")
    assert moved["outer_round"] == 2, "begin_round takes the highest reviewed round plus one"


def test_begin_round_without_a_review_uses_the_stage(conn):
    """The last surviving mutant of round 4: the branch with no review rows at all."""
    from pipe import state

    fresh = projects.create_project(conn, name="round-fresh", data_class="synthetic",
                                    frontend_pack_id="frontend-react",
                                    backend_pack_id="backend-node")
    stage = projects.stage_row(conn, fresh["id"], "requirements")
    assert stage["outer_round"] == 1
    moved = state.begin_round(conn, stage, actor="operator", reason="no review recorded yet")
    assert moved["outer_round"] == 2, "with no review rows the round comes from the stage, plus one"
