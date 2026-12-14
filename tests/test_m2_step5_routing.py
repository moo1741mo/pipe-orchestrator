"""M2 step 5: the routing decision reaches the stage bundle, and a refusal is visible in it.

Every test here drives the orchestration entry point, ``runner.run_stage``. None of them calls
``pins.record_decision`` or ``pins.assert_runnable`` and infers that the stage is protected.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from pipe import db, projects, runner


def test_run_stage_records_the_decision_and_the_bundle_carries_it(conn, store, project, tmp_path):
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path),
                              replay_gates_for_test=True)
    text = Path(result["bundle_path"]).read_text()
    stage = projects.stage_row(conn, project["id"], "requirements")
    rows = db.q(
        conn,
        "SELECT d.* FROM routing_decision d JOIN attempt a ON a.id = d.attempt_id "
        "WHERE a.stage_id = %s AND a.outer_round = %s",
        (stage["id"], stage["outer_round"]),
    )
    # The critic pass is its own attempt kind and records no routing decision, because it is the stub and
    # reaches no provider; the claim here is about attempts that took the execution path.
    attempts = db.q(conn, "SELECT id FROM attempt WHERE stage_id = %s AND outer_round = %s "
                          "AND kind <> 'critic'", (stage["id"], stage["outer_round"]))
    # Since step 10 every attempt that reaches the execution path leaves a decision, repairs
    # included: the repair is a call like any other, and a call without a decision is the defect
    # this leg exists to prevent.
    assert len(rows) == len(attempts), "every attempt in the round leaves exactly one decision"
    assert len({row["attempt_id"] for row in rows}) == len(rows), "and only one each"
    assert "--- routing decision ---" in text
    for row in rows:
        assert row["attempt_id"] in text, "the decision names the attempt it decided"
        assert f"role {row['role']}: {row['decision']}" in text
        assert row["reason"] in text


def test_the_decision_is_inside_the_bundle_hash(conn, store, project, tmp_path):
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path),
                              replay_gates_for_test=True)
    text = Path(result["bundle_path"]).read_text()
    bundle = db.q1(conn, "SELECT * FROM bundle WHERE id = %s", (result["bundle_id"],))
    assert bundle["render_hash"] == hashlib.sha256(text.encode()).hexdigest()
    without = "\n".join(line for line in text.split("\n")
                        if not line.startswith(("--- routing decision ---", "  pin model:",
                                                "  capabilities required:", "  data class:",
                                                "  activated provider:", "  reason:"))
                        and "role author:" not in line)
    assert hashlib.sha256(without.encode()).hexdigest() != bundle["render_hash"], \
        "removing the decision changes the hash, so the decision is inside it"


def test_a_refusal_is_rendered_rather_than_hidden(conn, store, project, tmp_path):
    """No provider is activated, so the decision is a refusal and the bundle says so."""
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path),
                              replay_gates_for_test=True)
    text = Path(result["bundle_path"]).read_text()
    row = db.q1(
        conn,
        "SELECT d.* FROM routing_decision d JOIN attempt a ON a.id = d.attempt_id "
        "WHERE a.stage_id = (SELECT stage_id FROM bundle WHERE id = %s)",
        (result["bundle_id"],),
    )
    assert row["decision"] == "refused"
    assert row["activated_provider"] is None
    assert "no provider is activated" in text
    assert "activated provider: None" in text


def test_the_decision_is_immutable_once_written(conn, store, project, tmp_path):
    import psycopg
    import pytest
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    row = db.q1(conn, "SELECT * FROM routing_decision ORDER BY id LIMIT 1")
    with pytest.raises(psycopg.errors.RaiseException, match="immutable"):
        db.x(conn, "UPDATE routing_decision SET decision = 'allowed' WHERE id = %s", (row["id"],))
