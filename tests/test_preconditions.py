"""Every precondition of plan section 2.5, one test each.

``projects.preconditions`` is the gate in front of the author loop: no stage starts
unless the predecessors are approved, the inputs are fresh, the pack pair is still
certified and some provider is allowed for the project's data class.
"""
from __future__ import annotations

import pytest

from pipe import db, projects, runner


def test_an_unapproved_predecessor_is_a_problem(conn, project):
    problems = projects.preconditions(conn, project, "design")
    assert any("predecessor requirements is ready, not approved" in p for p in problems)


def test_a_stale_input_is_a_problem(conn, store, project, tmp_path):
    from pipe import artifacts, paperrun

    paperrun.run_paper(conn, store, project["name"], outdir=str(tmp_path / "bundles"))
    version = db.q1(
        conn,
        """
        SELECT v.id FROM artifact_version v JOIN artifact a ON a.id = v.artifact_id
         WHERE a.logical_name = 'requirements/prd.json'
        """,
    )
    artifacts.set_status(conn, version["id"], "stale")
    problems = projects.preconditions(conn, project, "design")
    assert any("requirements/prd.json" in p and "stale" in p for p in problems)


def test_an_uncertified_pair_is_a_problem(conn, project):
    db.x(conn, "DELETE FROM pack_pair")
    problems = projects.preconditions(conn, project, "requirements")
    assert "the chosen pack pair is no longer certified" in problems


def test_an_unavailable_pack_is_a_problem(conn, project):
    db.x(conn, "UPDATE pack SET status = 'coming_soon' WHERE id = 'backend-node'")
    problems = projects.preconditions(conn, project, "requirements")
    assert any("backend-node is not available" in p for p in problems)


def test_no_provider_for_the_data_class_is_a_problem(conn, project):
    db.x(conn, "UPDATE provider SET allowed_data_classes = ARRAY[]::data_class[]")
    problems = projects.preconditions(conn, project, "requirements")
    assert any("no active enabled provider is allowed for data class synthetic" in p for p in problems)


def test_a_clean_project_has_no_preconditions_outstanding(conn, project):
    assert projects.preconditions(conn, project, "requirements") == []


def test_a_refused_precondition_stops_the_run_before_any_attempt(conn, store, project, tmp_path):
    db.x(conn, "DELETE FROM pack_pair")
    with pytest.raises(Exception, match="certified"):
        runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    assert db.scalar(conn, "SELECT count(*) FROM attempt") == 0
