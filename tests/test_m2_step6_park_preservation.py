"""M2 step 6: a non-capacity park changes nothing about identity, tier, data class or work.

The requirement is not that the park succeeds (the chaos tests cover that) but that it mutates
nothing it has no business mutating. So this drives the real path to the park, then reads the
database and the store afterwards and compares them with what was there before: the stage's tier,
the project's data class, the attempt's identity and tier, and a completed artifact version with
its content, its hash and its status.
"""
from __future__ import annotations

import pytest

from pipe import artifacts, db, projects, runner
from pipe.adapters.base import TransportError


def _author_attempt(conn):
    return db.q1(conn, "SELECT * FROM attempt WHERE kind = 'author' ORDER BY started_at DESC LIMIT 1")


def test_a_waiting_provider_park_preserves_tier_data_class_identity_and_completed_work(
        conn, store, project, tmp_path, monkeypatch) -> None:
    from pipe.stubs import StubAgents

    stub = StubAgents()

    def failing(stage_key: str):
        raise TransportError("503", status=503)

    monkeypatch.setattr(stub, "author_output", failing)

    # the first call creates the author attempt and schedules a retry; the stage is not parked yet
    with pytest.raises(runner.RunRefused):
        runner.run_stage(conn, store, project["name"], "requirements", stubs=stub,
                         outdir=str(tmp_path), replay_gates_for_test=True)
    first = _author_attempt(conn)
    assert first is not None
    stage = projects.stage_row(conn, project["id"], "requirements")
    assert stage["state"] != "waiting_provider", "one retry left is not a park"

    # completed work that exists before the park: a version this attempt produced and that was
    # accepted, written through the real artifact path
    done = artifacts.create_version(
        conn, store, project_id=project["id"], logical_name="requirements/prd.json",
        content='{"requirement": "the preserved one"}\n', attempt_id=first["id"],
        status="approved")

    before = {
        "tier": stage["tier"],
        "data_class": db.q1(conn, "SELECT data_class FROM project WHERE id = %s",
                            (project["id"],))["data_class"],
        "attempt_id": first["id"],
        "attempt_tier": first["tier"],
        "version_id": done["id"],
        "version_hash": done["content_hash"],
        "version_status": done["status"],
        "version_content": store.get(done["storage_ref"]),
    }

    # three more calls spend the retry bound, and the fourth is the non-capacity park
    for _ in range(3):
        with pytest.raises(runner.RunRefused):
            runner.run_stage(conn, store, project["name"], "requirements", stubs=stub,
                             outdir=str(tmp_path), replay_gates_for_test=True)

    after_stage = projects.stage_row(conn, project["id"], "requirements")
    after_attempt = _author_attempt(conn)
    after_version = db.q1(conn, "SELECT * FROM artifact_version WHERE id = %s",
                          (before["version_id"],))

    assert after_stage["state"] == "waiting_provider", "the park is the state under test"
    assert after_attempt["retry_count"] == 3, "four calls, counted on the row"
    assert after_attempt["id"] == before["attempt_id"], "the attempt is not replaced by the park"
    assert db.q1(conn, "SELECT count(*) AS n FROM attempt")["n"] == 1, (
        "the park created no second attempt")

    assert after_attempt["tier"] == before["attempt_tier"], "the attempt keeps its tier"
    assert after_stage["tier"] == before["tier"], "the stage keeps its tier"
    assert db.q1(conn, "SELECT data_class FROM project WHERE id = %s",
                 (project["id"],))["data_class"] == before["data_class"], (
        "the project keeps its data class")
    assert after_version is not None, "completed work is still there"
    assert after_version["id"] == before["version_id"]
    assert after_version["content_hash"] == before["version_hash"], "the content did not change"
    assert after_version["status"] == before["version_status"], "an accepted version stays accepted"
    assert store.get(after_version["storage_ref"]) == before["version_content"], (
        "the stored bytes are the same bytes")
    assert db.q1(conn, "SELECT count(*) AS n FROM artifact_version WHERE artifact_id = "
                       "(SELECT artifact_id FROM artifact_version WHERE id = %s)",
                 (before["version_id"],))["n"] == 1, "the park produced no new version"
    assert after_attempt["output_version_ids"] == [], (
        "the parked attempt claims no output of its own")
