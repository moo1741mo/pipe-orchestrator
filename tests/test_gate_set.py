"""D-21: the rendered gate set is checked against the catalog, not against itself."""
from __future__ import annotations

import json
from pathlib import Path

import psycopg
import pytest

from pipe import bundles, db, paths, projects, registry, runner
from pipe.ids import stable_id

ROOT = Path(__file__).resolve().parents[1]


def test_the_rendered_set_equals_the_catalogs_set(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = __import__("pipe.projects", fromlist=["stage_row"]).stage_row(conn, project["id"], "requirements")
    bundle = bundles.current_bundle(conn, stage["id"])
    diff = bundles.gate_set_diff(conn, bundle["id"])
    assert diff["problems"] == []
    assert diff["rendered_count"] == diff["expected_count"] == len(
        [g for g in json.loads((paths.fixtures_dir() / "catalog.json").read_text())["gates"]
         if g["stage_key"] == "requirements"])


def test_a_gate_omitted_from_the_evidence_refuses_the_bundle(conn, store, project, tmp_path,
                                                            monkeypatch):
    """A bundle whose evidence is missing a gate is refused (D-37).

    The evidence can no longer be deleted from the database, so the missing gate is
    presented to the check directly: that is the situation the check exists for, and a
    test that had to break the database to reach it would not be a test of the check.
    """
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    real = bundles.gates.results_for_attempt

    def without_g1_01(connection, attempt_id):
        return [row for row in real(connection, attempt_id) if row["gate_def_id"] != "G1-01"]

    monkeypatch.setattr(bundles.gates, "results_for_attempt", without_g1_01)
    with pytest.raises(bundles.BundleError, match="does not match the expected set"):
        bundles.create_bundle(conn, stage, store)


def test_a_gate_result_attached_to_a_bundle_cannot_be_deleted(conn, store, project, tmp_path):
    """D-37: what a reviewer was shown is immutable."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    with pytest.raises(psycopg.errors.RaiseException, match="evidence is immutable"):
        db.x(conn, "DELETE FROM gate_result WHERE gate_def_id = 'G1-01'")


def test_an_unexpected_gate_refuses_the_bundle(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = __import__("pipe.projects", fromlist=["stage_row"]).stage_row(conn, project["id"], "requirements")
    attempt = bundles.candidate_attempts(conn, stage)[-1]
    db.x(
        conn,
        "INSERT INTO gate_def (id, version, stage_key, name, command, parser, blocking) "
        "VALUES ('G1-99', 1, 'requirements', 'not in the catalog', 'true', 'json', true)",
    )
    db.x(
        conn,
        """
        INSERT INTO gate_result (id, attempt_id, gate_def_id, gate_def_version, status, raw_output_ref,
                                 exit_code, started_at, tool_version, source_tree_hash)
        VALUES (%s, %s, 'G1-99', 1, 'pass', 'store:00/00', 0, now(), 'stub-gate-replay/1', %s)
        """,
        (stable_id("extra-gate"), attempt["id"],
         db.scalar(conn, "SELECT source_tree_hash FROM gate_result LIMIT 1")),
    )
    with pytest.raises(bundles.BundleError, match="unexpected"):
        bundles.create_bundle(conn, stage, store)


def test_a_changed_definition_at_the_same_version_is_refused(conn, project):
    registry.seed(conn)
    # Read the seeded version rather than naming one: a literal version stopped matching a row the
    # moment the catalogue bumped G1-01 to v2, and an UPDATE matching no row raises nothing, so the
    # guard was no longer exercised while the test kept its shape.
    seeded = db.scalar(conn, "SELECT max(version) FROM gate_def WHERE id = 'G1-01'")
    assert seeded >= 1
    with pytest.raises(Exception, match="immutable"):
        db.x(conn, "UPDATE gate_def SET blocking = false WHERE id = 'G1-01' AND version = %s", (seeded,))


def test_the_round3_gate_set_diff_is_fully_documented():
    """Every gate added, removed or bumped since round 3 has a recorded reason."""
    expected = json.loads((ROOT / "fixtures" / "m1_gate_set.json").read_text())
    previous = json.loads((ROOT / "fixtures" / "m1_gate_set_r3.json").read_text())
    documented = {row["id"]: row for row in
                  json.loads((ROOT / "fixtures" / "m1_gate_set_changes.json").read_text())["changes"]}
    old = {row["id"]: row["version"] for row in previous["gates"]}
    new = {row["id"]: row["version"] for row in expected["gates"]}
    changed = sorted(set(new) ^ set(old)) + sorted(
        key for key in set(new) & set(old) if new[key] != old[key])
    assert changed, "the battery did change in round 4"
    missing = [gate_id for gate_id in changed if gate_id not in documented]
    assert missing == [], f"undocumented gate-set changes: {missing}"
    for gate_id in changed:
        assert documented[gate_id]["reason"].strip(), gate_id
    split = {gate_id for gate_id, row in documented.items() if row.get("kind") == "split"}
    assert not [gate_id for gate_id in old if gate_id not in new and gate_id not in split], \
        "no gate may disappear unless the reason is recorded, as a split or a removal"


def test_the_expected_set_comes_from_the_fixture_not_the_caller(conn, project):
    """Deleting a gate from the catalog makes the expected set shrink: the comparison
    is against the file, so it cannot be satisfied by passing the same set in."""
    expected = bundles.expected_gate_set(conn, "requirements")
    assert "G1-01" in expected
    assert bundles.expected_gate_set(conn, "m1_gate"), "the M1 gate stage has its own expected set"
    fixture = json.loads((paths.fixtures_dir() / "m1_gate_set.json").read_text())
    assert set(bundles.expected_gate_set(conn, "m1_gate")) == {row["id"] for row in fixture["gates"]}


def test_a_second_review_of_the_same_round_is_refused_by_the_database(conn, store, project, tmp_path):
    """D-37: review is unique per (stage, round); history is not overwritten or duplicated."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    db.x(conn, """
        INSERT INTO review (id, stage_id, outer_round, reviewer, bundle_id, verdict, evidence_ref)
        VALUES (%s, %s, 1, 'claude', %s, 'fail', 'verdict.txt')
        """, (stable_id("review", stage["id"], 1), stage["id"],
              bundles.current_bundle(conn, stage["id"])["id"]))
    with pytest.raises(psycopg.errors.UniqueViolation):
        db.x(conn, """
            INSERT INTO review (id, stage_id, outer_round, reviewer, bundle_id, verdict, evidence_ref)
            VALUES (%s, %s, 1, 'claude', %s, 'escalate', 'verdict.txt')
            """, (stable_id("review-dup", stage["id"]), stage["id"],
                  bundles.current_bundle(conn, stage["id"])["id"]))


def test_a_bundle_refuses_a_result_from_another_gate_version(conn, store, project, tmp_path,
                                                             monkeypatch):
    """D-37: comparing gate ids is not enough; a version or blocking change is a refusal."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    expected = bundles.expected_gate_set(conn, "requirements")
    bumped = {gate_id: dict(value) for gate_id, value in expected.items()}
    first = sorted(bumped)[0]
    bumped[first]["version"] = bumped[first]["version"] + 1
    monkeypatch.setattr(bundles, "expected_gate_set", lambda conn_, stage_key: bumped)
    with pytest.raises(bundles.BundleError, match="does not mix gate versions"):
        bundles.create_bundle(conn, stage, store)
