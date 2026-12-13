"""D-37: evidence is the run that produced it, not an id that happens to match.

``check_evidence`` compares the gate set by id; the verdict's point was that an id
alone lets a result from another version of the definition, or with a different
blocking flag, stand in for a fresh one. The refusal is in the code, and these
tests are what keeps it there.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from pipe import bundles, db, gates, projects, runner


@pytest.mark.parametrize(
    "field, value, expected",
    [("version", 99, "does not mix gate versions"),
     ("blocking", False, "does not mix gate versions")],
)
def test_a_gate_result_that_differs_from_the_expected_definition_refuses_the_bundle(
        conn, store, project, tmp_path, monkeypatch, field, value, expected):
    """A bundle does not mix gate versions or blocking flags (D-37)."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    real = bundles.expected_gate_set

    def changed(connection, stage_key):
        rows = real(connection, stage_key)
        first = next(iter(rows))
        rows[first] = {**rows[first], field: value}
        return rows

    monkeypatch.setattr(bundles, "expected_gate_set", changed)
    with pytest.raises(bundles.BundleError, match=expected):
        bundles.create_bundle(conn, stage, store)


def test_a_gate_result_without_its_run_is_refused(conn, store):
    """GateEvidenceError is the direct refusal for a result with no run behind it (D-37).

    Every one of the four things the run leaves is checked, and each check is asked
    for here, so a guard that goes missing shows up as a failure rather than as a
    quietly accepted result.
    """
    gate_def = {"id": "G1-01", "version": 1}
    good = {
        "attempt_id": "attempt-none",
        "gate_def": gate_def,
        "raw_output": "",
        "exit_code": 0,
        "started_at": datetime.now(timezone.utc),
        "tool_version": "1.0",
        "source_tree_hash": "a" * 64,
    }
    cases = {
        "no tool version": {"tool_version": "   "},
        "no start time": {"started_at": None},
        "no source-tree hash": {"source_tree_hash": ""},
        "exit code 0 cannot be recorded as": {"status": "fail"},
    }
    for expected, override in cases.items():
        with pytest.raises(gates.GateEvidenceError, match=expected):
            gates.record_gate_result(conn, store, **{**good, **override})


def test_a_recorded_result_is_not_rewritten(conn, store, project, tmp_path):
    """The other half of D-37: a result that exists for this attempt is compared, not replaced."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    row = db.q1(
        conn,
        """
        SELECT gr.attempt_id, gr.gate_def_id, gr.gate_def_version, gr.exit_code,
               gr.tool_version, gr.source_tree_hash
        FROM gate_result gr LIMIT 1
        """,
    )
    assert row is not None
    with pytest.raises(gates.GateEvidenceError, match="already recorded with a different"):
        gates.record_gate_result(
            conn, store,
            attempt_id=row["attempt_id"],
            gate_def={"id": row["gate_def_id"], "version": row["gate_def_version"]},
            raw_output="",
            exit_code=0 if row["exit_code"] != 0 else 1,
            started_at=datetime.now(timezone.utc),
            tool_version=row["tool_version"],
            source_tree_hash=row["source_tree_hash"],
        )
