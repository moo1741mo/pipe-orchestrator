"""The self-bundle module: the thing that produced the M1 bundle.

Round 3's defects that live here: the round was a hard-coded UPDATE (D-22), the
attempt was attributed to the stub author (D-22), the gate count compared the gates
passed in with the gates rendered (D-21), and evidence was accepted from anywhere
(D-20). Each of those has a test below.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from pipe import db, projects, selfbundle

ROOT = Path(__file__).resolve().parents[1]

CHANGELOG = {
    "round": 3,
    "reviewer": "claude",
    "verdict": "fail",
    "evidence_ref": "docs/reference/verdict-round3.txt",
    "defects": [{
        "id": "D-19", "severity": "blocker", "location": "src/pipe/protected.py",
        "description": "nested config files are not protected",
        "required_fix": "match at any depth and normalise the path",
        "status": "fixed", "change": "rewrote the matcher",
        "verification": ["tests/test_protected.py::test_the_plans_own_nested_layout_is_covered"],
    }],
}


@pytest.fixture()
def tree(tmp_path):
    root = tmp_path / "tree"
    (root / "src" / "pipe").mkdir(parents=True)
    (root / "src" / "pipe" / "state.py").write_text("x = 1\n")
    (root / "Makefile").write_text("test:\n\tpython3 -m pytest\n")
    return root


def evidence_for(tree_hash: str, gates: list[dict] | None = None) -> list[dict]:
    fixture = json.loads((ROOT / "fixtures" / "m1_gate_set.json").read_text())
    rows = []
    for gate in fixture["gates"]:
        rows.append({
            "id": gate["id"], "name": gate["name"], "command": f"run {gate['id']}",
            "status": "pass", "exit_code": 0, "started_at": "2026-12-06T00:00:00+00:00",
            "tool_version": "test/1", "source_tree_hash": tree_hash,
            "blocking": gate["blocking"], "version": gate["version"], "version_reason": "",
            "raw_output": f"output of {gate['id']}\n", "duration_ms": 5,
        })
    return rows if gates is None else gates


def build(conn, store, tmp_path, tree, *, changelog=None, evidence=None):
    tree_hash = selfbundle.source_tree(tree)["tree_sha256"]
    return selfbundle.build(
        conn, store,
        evidence=evidence if evidence is not None else evidence_for(tree_hash),
        changelog=changelog or CHANGELOG,
        checklist=[{"id": "M1-01", "status": "done", "evidence": "the archive", "reason": ""}],
        asks=["one ask"],
        documents={"note.md": "# note\n"},
        outdir=str(tmp_path / "bundles"),
        root=tree,
    )


def test_every_gate_reaches_the_rendered_bundle(conn, store, tmp_path, tree):
    written = build(conn, store, tmp_path, tree)
    text = (tmp_path / "bundles" / "m1_gate-r4.bundle.txt").read_text()
    fixture = json.loads((ROOT / "fixtures" / "m1_gate_set.json").read_text())
    assert written["gate_count"] == len(fixture["gates"])
    for gate in fixture["gates"]:
        assert gate["id"] in text, gate["id"]
        assert f"output of {gate['id']}" in text
    assert written["round"] == 4


def test_the_round_is_derived_from_the_review_rows(conn, store, tmp_path, tree):
    written = build(conn, store, tmp_path, tree)
    text = (tmp_path / "bundles" / "m1_gate-r4.bundle.txt").read_text()
    assert written["round"] == 4
    assert "outer_round: 4 (escalation round beyond the 3-round limit, plan 4.4 level 1)" in text
    rows = db.q(conn, "SELECT outer_round, reviewer, verdict FROM review ORDER BY outer_round")
    assert [(row["outer_round"], row["reviewer"], row["verdict"]) for row in rows] == [
        (1, "claude", "fail"), (2, "claude", "fail"), (3, "claude", "escalate")]


def test_the_attempt_is_attributed_to_the_escalation_author(conn, store, tmp_path, tree):
    build(conn, store, tmp_path, tree)
    attempt = db.q1(conn, "SELECT provider_id, model_id, outer_round FROM attempt")
    assert (attempt["provider_id"], attempt["model_id"]) == ("local-escalation-author", "escalation-author-r4")
    assert attempt["outer_round"] == 4


def test_a_gate_with_no_output_is_refused(conn, store, tmp_path, tree):
    tree_hash = selfbundle.source_tree(tree)["tree_sha256"]
    evidence = evidence_for(tree_hash)
    evidence[1]["raw_output"] = "   \n"
    with pytest.raises(selfbundle.BundleError, match="no raw output"):
        build(conn, store, tmp_path, tree, evidence=evidence)


def test_evidence_from_another_tree_is_refused(conn, store, tmp_path, tree):
    evidence = evidence_for("0" * 64)
    with pytest.raises(selfbundle.BundleError, match="not from this tree"):
        build(conn, store, tmp_path, tree, evidence=evidence)


def test_evidence_without_its_run_is_refused(conn, store, tmp_path, tree):
    tree_hash = selfbundle.source_tree(tree)["tree_sha256"]
    evidence = evidence_for(tree_hash)
    del evidence[0]["exit_code"]
    with pytest.raises(selfbundle.BundleError, match="no exit_code"):
        build(conn, store, tmp_path, tree, evidence=evidence)


def test_a_gate_missing_from_the_evidence_refuses_the_bundle(conn, store, tmp_path, tree):
    tree_hash = selfbundle.source_tree(tree)["tree_sha256"]
    evidence = evidence_for(tree_hash)[:-1]
    with pytest.raises(Exception, match="gate set does not match the expected set"):
        build(conn, store, tmp_path, tree, evidence=evidence)


def test_a_second_build_in_the_same_round_is_refused(conn, store, tmp_path, tree):
    build(conn, store, tmp_path, tree)
    with pytest.raises(selfbundle.BundleError, match="in_review"):
        build(conn, store, tmp_path, tree)


def test_a_rebuild_keeps_unchanged_versions(conn, store, tmp_path, tree):
    """A rebuild stores nothing new for bytes that did not change (D-22).

    A fail verdict on round 4 escalates the stage, so there is no round 5 to build
    here; the reuse rule is the writer's, and this drives it directly with the bytes
    the first build stored.
    """
    build(conn, store, tmp_path, tree)
    stage = projects.stage_row(conn, projects.get_project(conn, selfbundle.PROJECT_NAME)["id"],
                               selfbundle.STAGE_KEY)
    row = db.q1(
        conn,
        """
        SELECT a.logical_name, v.id, v.version_no, v.storage_ref
          FROM artifact_version v JOIN artifact a ON a.id = v.artifact_id
         WHERE a.logical_name = 'm1_gate/source_tree.json'
        """,
    )
    content = store.get(row["storage_ref"])
    attempt = db.q1(conn, "SELECT id FROM attempt WHERE stage_id = %s LIMIT 1", (stage["id"],))
    again = selfbundle._version(conn, store, project_id=stage["project_id"],
                                logical_name=row["logical_name"], content=content,
                                attempt_id=attempt["id"])
    assert again["id"] == row["id"], "the same bytes reused the same version"
    assert again["version_no"] == row["version_no"] == 1

    changed = selfbundle._version(conn, store, project_id=stage["project_id"],
                                  logical_name=row["logical_name"], content=content + "\n",
                                  attempt_id=attempt["id"])
    assert changed["version_no"] == 2, "changed bytes do get a new version"

    versions = db.q(
        conn,
        "SELECT a.logical_name, max(v.version_no) AS v FROM artifact_version v "
        "JOIN artifact a ON a.id = v.artifact_id GROUP BY a.logical_name ORDER BY a.logical_name",
    )
    assert [r for r in versions if r["logical_name"] != row["logical_name"] and r["v"] != 1] == [], versions


def test_the_source_tree_artifact_covers_code_and_moves_with_it(conn, store, tmp_path, tree):
    written = build(conn, store, tmp_path, tree)
    text = (tmp_path / "bundles" / "m1_gate-r4.bundle.txt").read_text()
    assert f"source_commit: {written['source_commit']}" in text
    assert "source_tree:" in text
    row = db.q1(
        conn,
        "SELECT v.storage_ref FROM artifact_version v JOIN artifact a ON a.id = v.artifact_id "
        "WHERE a.logical_name = 'm1_gate/source_tree.json'",
    )
    stored = json.loads(store.get(row["storage_ref"]))
    paths = [entry[0] for entry in stored["files"]]
    assert "src/pipe/state.py" in paths
    # D-26: the 4.2 header says whether the tree the gates ran on was clean, so a bundle
    # built over uncommitted edits cannot pass for a bundle of the commit
    assert "working_tree_clean" in stored
    expected = "clean" if stored["working_tree_clean"] else "dirty"
    assert f"working_tree: {expected} (" in text
    assert all("__pycache__" not in path for path in paths)


def test_the_header_commit_changes_when_a_source_byte_changes(tmp_path):
    probe = tmp_path / "probe"
    (probe / "src").mkdir(parents=True)
    (probe / "src" / "a.py").write_text("x = 1\n")
    one = selfbundle.source_tree(probe)
    (probe / "src" / "a.py").write_text("x = 2\n")
    two = selfbundle.source_tree(probe)
    assert one["tree_sha256"] != two["tree_sha256"]
    assert one["commit"].startswith("tree-") or len(one["commit"]) == 40


def test_a_stage_that_failed_can_still_be_authored(conn, store, tmp_path, tree):
    """D-30: selfbundle walked failed -> repairing -> authoring, an edge the machine does not
    have, so a build after a failed review raised instead of writing the next round."""
    from pipe import state

    first = build(conn, store, tmp_path, tree, changelog={**CHANGELOG, "round": 1})
    assert first["round"] == 2
    project = projects.require_project(conn, first["project"])
    stage = projects.stage_row(conn, project["id"], "m1_gate")
    state.transition(conn, stage, "failed", actor="operator", reason="round 2 failed in review")

    written = build(conn, store, tmp_path, tree, changelog={**CHANGELOG, "round": 2})
    assert written["round"] == 3
    assert projects.stage_row(conn, project["id"], "m1_gate")["state"] == "in_review"


def test_all_four_reviews_are_recorded_with_their_true_verdicts_and_the_stage_escalates(conn, store, tmp_path, tree):
    """D-32: four review rows, the verdicts each round actually gave, and a stage in escalated."""
    changelog = json.loads((ROOT / "fixtures" / "m1_changelog.json").read_text())
    selfbundle.ensure_stage_def(conn)
    from pipe import registry

    registry.seed(conn)
    project = selfbundle.project_for(conn)
    stage = projects.stage_row(conn, project["id"], "m1_gate")
    final = selfbundle.walk_review_history(conn, stage, changelog)
    assert final["state"] == "escalated"
    assert final["outer_round"] == 3
    rows = db.q(conn, "SELECT outer_round, verdict, evidence_ref FROM review ORDER BY outer_round")
    assert [(row["outer_round"], row["verdict"]) for row in rows] == [
        (1, "fail"), (2, "fail"), (3, "escalate"), (4, "escalate")]
    assert [row["evidence_ref"] for row in rows] == [
        "file:verdict-cc81ecee.txt", "file:verdict-round2-0eb26ab1.txt",
        "file:verdict-round3-5e85965b-58cb1bff.txt", "file:verdict-round4-2026-12-06-713b793a.txt"]
    # the changelog's round brings its defects, and round 4 brings the twelve its verdict named
    assert db.scalar(conn, "SELECT count(*) FROM defect") == len(changelog["defects"]) + 12
    round4 = db.q(conn, """
        SELECT d.local_id, d.severity, d.state FROM defect d
        JOIN review r ON r.id = d.review_id WHERE r.outer_round = 4 ORDER BY d.local_id
    """)
    assert [row["local_id"] for row in round4] == [f"D-{n}" for n in range(27, 39)]
    assert sum(1 for row in round4 if row["severity"] == "major") == 8
    assert sum(1 for row in round4 if row["state"] == "open") == 7


def test_walking_the_history_twice_records_no_second_row(conn, store, tmp_path, tree):
    """D-32: a rebuild compares its own rows instead of writing history again."""
    changelog = json.loads((ROOT / "fixtures" / "m1_changelog.json").read_text())
    selfbundle.ensure_stage_def(conn)
    from pipe import registry

    registry.seed(conn)
    project = selfbundle.project_for(conn)
    selfbundle.walk_review_history(conn, projects.stage_row(conn, project["id"], "m1_gate"), changelog)
    again = selfbundle.walk_review_history(
        conn, projects.stage_row(conn, project["id"], "m1_gate"), changelog)
    assert again["state"] == "escalated"
    assert db.scalar(conn, "SELECT count(*) FROM review") == 4


def test_the_checklist_evidence_matches_the_artifacts():
    """D-36: the checklist's numbers are the ones the artifacts hold, not older prose."""
    checklist = {item["id"]: item for item in
                 json.loads((ROOT / "fixtures" / "m1_checklist.json").read_text())}
    catalog = json.loads((ROOT / "fixtures" / "catalog.json").read_text())
    gaps = catalog["gate_gaps"]
    closed = sum(1 for gap in gaps if gap.get("status") == "closed")
    open_gaps = [gap["id"] for gap in gaps if gap.get("status") != "closed"]
    evidence = checklist["M1-12"]["evidence"]
    assert f"{len(gaps)} gate gaps, {closed} closed, {len(open_gaps)} open" in evidence, evidence
    for gap_id in open_gaps:
        assert gap_id in evidence, gap_id
    rounds = sorted(path.name.split("_")[0] for path in (ROOT / "migrations").glob("*.up.sql"))
    assert f"migrations {rounds[0]} to {rounds[-1]}" in checklist["M1-03"]["evidence"]
    # D-42(d): the mutation line quotes the battery run's own records, never a cached file.
    # A module the run did not mutate must be named as unmeasured rather than quoted from
    # an older sweep, which is what this test used to require.
    pointer = ROOT / "var" / "delta" / "checklist-run.txt"
    if not pointer.is_file():
        pytest.skip("no checklist run recorded under var/delta")
    run_dir = ROOT / "var" / "runs" / pointer.read_text(encoding="utf-8").strip()
    if not (run_dir / "run.json").is_file():
        pytest.skip(f"the checklist's run {run_dir.name} is not on disk")
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    evidence = checklist["M1-09"]["evidence"]
    sweep_path = ROOT / "var" / "delta" / "evidence" / "runner-sweep-summary.json"
    sweep = (json.loads(sweep_path.read_text(encoding="utf-8"))
             if sweep_path.is_file() else None)
    if sweep is not None and sweep.get("tree_sha256") != run.get("tree_sha256"):
        # The tree hash moves whenever anything in the tree changes, including this checklist, so
        # a sweep of runner.py is matched on the runner's own blob, exactly as the gate matches it:
        # same bytes, same sweep. A sweep of different runner bytes is still refused.
        blob = subprocess.run(["git", "hash-object", "src/pipe/runner.py"], cwd=ROOT,
                              capture_output=True, text=True, check=False).stdout.strip()
        if not (sweep.get("runner_blob") and sweep["runner_blob"] == blob):
            sweep = None  # a sweep of another tree's runner is not this run's measurement
    quoted = 0
    for module in ("state.py", "invalidation.py", "runner.py"):
        item = run.get("mutations", {}).get(module)
        if item is None:
            if sweep is not None and module == "runner.py":
                assert (f"runner.py {sweep['killed']} of {sweep['total']} mutants killed in "
                        f"{sweep['shards']} shards, matched on runner.py's own blob "
                        f"({sweep['runner_blob'][:12]})") in evidence, evidence
                continue
            assert f"{module} is not mutated in this run" in evidence, evidence
            continue
        records = [json.loads(line) for line in
                   (run_dir / item["results"]).read_text().splitlines() if line.strip()]
        killed = sum(1 for record in records if record["status"] == "killed")
        assert f"{module} {killed} of {len(records)}" in evidence, evidence
        quoted += 1
    assert quoted >= 1, "the checklist quotes no mutation number at all"


def test_a_suite_record_declares_a_documentation_only_diff() -> None:
    """The section 9 rule says a green names a tree, and that the commit carrying the record changes
    nothing but evidence. That is a property of the archive, not a sentence in a report: the record
    lists the paths its own commit changed, every one of them under docs/evidence, and where history
    is present the list is compared with what git says the commit did."""
    records = sorted((ROOT / "docs" / "evidence").glob("*suite-chunks.json"))
    assert records, "no suite record to check"
    for path in records:
        record = json.loads(path.read_text(encoding="utf-8"))
        relative = path.relative_to(ROOT).as_posix()
        declared = record.get("paths_changed_after_measured_tip")
        assert declared, f"{path.name} does not list the paths its record commit changed"
        assert relative in declared, f"{path.name} does not list itself"
        outside = [item for item in declared if not item.startswith("docs/evidence/")]
        assert not outside, f"{path.name} carries changes outside docs/evidence: {outside}"
        if not (ROOT / ".git").exists():
            continue  # an extracted archive has the record but no history to compare it with
        added = subprocess.run(["git", "-C", str(ROOT), "log", "--diff-filter=A", "-1",
                                "--format=%H", "--", relative],
                               capture_output=True, text=True)
        carrying = added.stdout.strip()
        assert carrying, f"{path.name} is not in this repository's history"
        tip = record["measured_tip"]
        present = subprocess.run(["git", "-C", str(ROOT), "cat-file", "-e", f"{tip}^{{commit}}"],
                                 capture_output=True, text=True)
        assert present.returncode == 0, (
            f"{path.name} names a measured tip {tip[:7]} this repository does not contain")
        diff = subprocess.run(["git", "-C", str(ROOT), "diff", "--name-only", tip, carrying],
                              capture_output=True, text=True)
        assert diff.returncode == 0, diff.stderr
        assert sorted(diff.stdout.split()) == sorted(declared), (
            f"{path.name} declares {sorted(declared)} and its record commit changed "
            f"{sorted(diff.stdout.split())}")
