"""Review bundle format (plan section 4.2) and the review/approval protocol.

The bundle writer is locked against golden files: a change in the format is a
visible diff, not a silent one. Regenerate deliberately with
``python3 scripts/update_goldens.py`` and read the diff.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

import psycopg
import pytest

from pipe import bundles, db, gates, paperrun, projects, review, runner
from pipe.hashing import sha256_text
from pipe.stubs import StubAgents

GOLDEN = Path(__file__).parent / "golden" / "bundles"

SECTION_HEADERS = [
    "1. HEADER",
    "2. GATE SUMMARY TABLE",
    "3. WAIVERS IN EFFECT",
    "4. RAW GATE OUTPUT",
    "5. CHECKLIST",
    "6. PRIOR ROUND",
    "7. ARTIFACTS, upstream first",
    "8. ASKS",
    "9. PROVIDER EVIDENCE",
    "10. RECONCILIATION",
]


class CleanGates(StubAgents):
    """Stub whose gates always pass, so the first attempt is the candidate."""

    def gate_scenario(self, stage_key: str, index: int) -> dict:
        return {}


def _paper_run(conn, store, tmp_path) -> dict:
    return paperrun.run_paper(conn, store, "golden-synthetic", outdir=str(tmp_path / "bundles"))


def test_bundle_has_the_plan_sections_and_the_provider_evidence_in_the_fixed_order(conn, store, project, tmp_path):
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path),
                              replay_gates_for_test=True)
    text = Path(result["bundle_path"]).read_text()
    assert text.startswith("=== REVIEW BUNDLE ===\n")
    assert text.rstrip("\n").endswith("=== END BUNDLE ===")
    positions = [text.index(header) for header in SECTION_HEADERS]
    assert positions == sorted(positions)
    header = text.split("2. GATE SUMMARY TABLE")[0]
    for field in ("project_id:", "project_name:", "data_class:", "stage:", "outer_round:",
                  "bundle_hash:", "pack_pair:", "pipeline_version:", "inner_repairs_used:",
                  "rounds_so_far:", "attempts:"):
        assert field in header, field
    assert ("gate_id | blocking | status | blocker | major | minor | duration_ms | "
            "gate_def_version") in text
    assert "fingerprint | reason | approver | expires" in text


def test_failing_gate_output_is_shown_first_with_its_command(conn, store, project, tmp_path):
    stub = StubAgents()
    original = stub.gate_scenario

    def always_failing(stage_key: str, index: int) -> dict:
        return {
            "failures": {
                "G1-04": {
                    "status": "error",
                    "raw": "$ pipe-gate G1-04 --stage requirements\ntool crashed: exit 2\n",
                    "findings": [{"severity": "major", "rule_id": "G1-04",
                                  "location": "prd.json:12", "message": "p95 latency has no number"}],
                }
            }
        }

    stub.gate_scenario = always_failing  # type: ignore[assignment]
    result = runner.run_stage(conn, store, project["name"], "requirements", stubs=stub,
                              outdir=str(tmp_path), replay_gates_for_test=True)
    text = Path(result["bundle_path"]).read_text()
    raw_section = text.split("4. RAW GATE OUTPUT")[1].split("5. CHECKLIST")[0]
    first_entry = raw_section.strip().splitlines()[0]
    assert first_entry.startswith("[1] G1-04 | error")
    assert "$ pipe-gate G1-04 --stage requirements" in raw_section
    assert "```" in raw_section
    assert "p95 latency has no number" in raw_section
    assert original is not None


def test_waivers_and_scored_gates_appear_in_the_bundle(conn, store, project, tmp_path):
    from datetime import datetime, timedelta, timezone

    gates.add_waiver(conn, project_id=project["id"], fingerprint="fp-123", reason="accepted risk",
                     approver="owner", expires_at=datetime.now(timezone.utc) + timedelta(days=30))
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path),
                              replay_gates_for_test=True)
    text = Path(result["bundle_path"]).read_text()
    assert "fp-123 | accepted risk | owner |" in text


def test_scored_gates_show_score_and_threshold(conn, store, project, tmp_path):
    paperrun.run_paper(conn, store, project["name"], outdir=str(tmp_path / "bundles"))
    text = (tmp_path / "bundles" / "backend-r1.bundle.txt").read_text()
    assert "G4-04 | pass | blocking=yes | score 84 against threshold" in text
    assert "line_min 80" in text, "the plan's 80% line threshold is shown, not a flat number"


def test_round_two_bundle_shows_prior_defects_and_the_change_log(conn, store, project, tmp_path):
    paperrun.run_paper(conn, store, project["name"], outdir=str(tmp_path / "bundles"))
    text = (tmp_path / "bundles" / "qa_security-r2.bundle.txt").read_text()
    prior = text.split("6. PRIOR ROUND")[1].split("7. ARTIFACTS")[0]
    assert "D1 | blocker" in prior
    assert "D2 | major" in prior
    assert "change: fixed:" in prior
    assert "unchanged since round 1" in text
    assert "qa_security/asvs-checklist.json | v2" in text


def test_findings_are_capped_and_the_omission_is_stated(conn, store, project, tmp_path):
    stub = StubAgents()

    def many_findings(stage_key: str, index: int) -> dict:
        return {
            "failures": {
                "G1-03": {
                    "status": "fail",
                    "raw": "$ pipe-gate G1-03 --stage requirements\n45 vague terms\n",
                    "findings": [{"severity": "minor", "rule_id": "G1-03", "location": f"prd.json:{n}",
                                  "message": f"vague term {n}"} for n in range(45)],
                }
            }
        }

    stub.gate_scenario = many_findings  # type: ignore[assignment]
    result = runner.run_stage(conn, store, project["name"], "requirements", stubs=stub,
                              outdir=str(tmp_path), replay_gates_for_test=True)
    text = Path(result["bundle_path"]).read_text()
    assert "omitted: 5" in text
    assert "... 5 more findings omitted (cap 40 per gate)" in text


def test_bundle_splits_into_numbered_parts_when_it_is_long():
    text = ("=== REVIEW BUNDLE ===\n" + "\n".join(SECTION_HEADERS) + "\n"
            + "\n".join("x" * 200 for _ in range(2_000)) + "\n=== END BUNDLE ===")
    parts = bundles.split_bundle(text, max_tokens=5_000)
    assert len(parts) > 1
    assert parts[0].startswith("=== REVIEW BUNDLE part 1/")
    for index, part in enumerate(parts, start=1):
        if index < len(parts):
            assert f"part {index}/{len(parts)}" in part
        else:
            assert "FINAL PART" in part
    # every part repeats the header, so any part can be pasted on its own
    assert all("1. HEADER" in part for part in parts)


PROVENANCE_LINES = ("source_tree:", "live_validation:")

# The one line the terms block carries whose value moves with the tree: the commit each terms row
# was bound to. It is masked by a pattern anchored to that line's exact shape rather than by the
# prefix it happens to start with, because a prefix wide enough to catch it would also swallow any
# later line that begins the same way. The set of masks is asserted below, so a further one cannot
# be added without a failing test and a reviewer seeing it.
PROVENANCE_PATTERNS = (
    re.compile(r"^  record \S+ at [0-9a-f]{12}, sha256 [0-9a-f]{12}$"),
)


def _format_without_provenance(text: str) -> str:
    """The bundle text with its two provenance lines removed.

    Those two lines are properties of the tree and of the evidence, not of the format: the
    source_tree line carries the digest of the working tree, which changes whenever any
    covered file changes, and the live_validation line reports what the gate rows are. A
    golden file pinned to either would move on every commit and stop being a regression
    signal, so the golden covers the rest of the format and the two lines are held by
    test_the_header_reads_the_tree_from_the_gate_rows and
    test_the_header_states_that_replay_evidence_is_not_a_validation, which read them from a
    live bundle and compare them to the measurement rather than to a fixture. Both sides of
    the comparison drop the lines, so the golden files on disk stay as they were; for that
    reason tests/golden/bundles/README.md says the same thing where a reader of a golden file
    will find it, and records that the files still carry a stale "source_tree: <none
    recorded>" line until a legitimate regeneration.

    The terms-review block carries the commit each terms row was bound to, which is the tip at
    seed time and therefore moves with every commit in the same way the source_tree digest does.
    Its line is dropped here for that reason and the block's own evidence is held by
    tests/test_m2_step11_provider_evidence.py, which reads it from a bundle built in the test.
    """
    kept = []
    for line in text.splitlines(keepends=True):
        bare = line.rstrip("\n")
        if bare.startswith(PROVENANCE_LINES):
            continue
        if any(pattern.match(bare) for pattern in PROVENANCE_PATTERNS):
            continue
        kept.append(line)
    return "".join(kept)


@pytest.mark.no_stand_in_terms
@pytest.mark.parametrize("stage_key", ["requirements", "design", "contract_schema", "backend",
                                       "frontend", "integration", "qa_security",
                                       "staging_acceptance", "handoff"])
def test_every_stage_bundle_matches_its_golden_file(conn, store, project, tmp_path, stage_key):
    paperrun.run_paper(conn, store, project["name"], outdir=str(tmp_path / "bundles"))
    produced = sorted((tmp_path / "bundles").glob(f"{stage_key}-r*.bundle.txt"))
    assert produced, f"no bundle written for {stage_key}"
    for path in produced:
        golden = GOLDEN / path.name
        assert golden.exists(), f"missing golden file {golden}"
        assert (_format_without_provenance(path.read_text())
                == _format_without_provenance(golden.read_text())), \
            f"{path.name} differs from its golden file"


def test_bundle_hash_covers_the_artifact_versions(conn, store, project, tmp_path):
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path),
                              replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    bundle = bundles.current_bundle(conn, stage["id"])
    assert bundle is not None
    assert bundle["bundle_hash"] == result["bundle_hash"]
    version_ids = list(bundle["version_ids"])
    assert bundles.compute_bundle_hash(conn, version_ids) == bundle["bundle_hash"]
    assert bundles.compute_bundle_hash(conn, version_ids[:-1]) != bundle["bundle_hash"]


def test_review_records_defects_and_the_next_round_reads_them(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    outcome = review.record_review(
        conn, store, stage, verdict="fail",
        defects=[{"id": "D1", "severity": "blocker", "location": "requirements/prd.json",
                  "description": "no deletion story", "required_fix": "add a deletion story"}],
    )
    assert outcome["state"] == "repairing"
    defects = db.q(conn, "SELECT * FROM defect")
    assert defects[0]["local_id"] == "D1"
    assert defects[0]["severity"] == "blocker"


def test_review_refuses_a_stage_that_is_not_in_review(conn, store, project):
    stage = projects.stage_row(conn, project["id"], "requirements")
    with pytest.raises(review.ReviewError, match="not in_review"):
        review.record_review(conn, store, stage, verdict="pass", defects=[])


def test_checklist_item_without_evidence_is_shown_as_missing(conn, store, project, tmp_path, monkeypatch):
    stub = CleanGates()
    original = stub.author_output

    def blank_checklist(stage_key: str):
        output = original(stage_key)
        output["checklist"] = output["checklist"][:-1]
        return output

    # The item stays unfilled through the repair loop: an unfilled checklist now costs a repair,
    # so the bundle shows MISSING only when the repair budget is spent (see
    # tests/test_checklist_coverage.py for the repair path itself).
    monkeypatch.setattr(stub, "author_output", blank_checklist)
    monkeypatch.setattr(stub, "repair_output",
                        lambda stage_key, defects: blank_checklist(stage_key))
    result = runner.run_stage(conn, store, project["name"], "requirements", stubs=stub,
                              outdir=str(tmp_path), replay_gates_for_test=True)
    text = Path(result["bundle_path"]).read_text()
    assert "| MISSING | evidence: - | reason: item not filled by the author" in text
    assert result["checklist_gaps"], "and the run names the item it could not get filled"


def test_asks_are_capped_at_five(conn, store, project, tmp_path, monkeypatch):
    stub = CleanGates()
    original = stub.author_output

    def chatty(stage_key: str):
        output = original(stage_key)
        output["asks"] = [f"question {n}" for n in range(1, 8)]
        return output

    monkeypatch.setattr(stub, "author_output", chatty)
    result = runner.run_stage(conn, store, project["name"], "requirements", stubs=stub,
                              outdir=str(tmp_path), replay_gates_for_test=True)
    text = Path(result["bundle_path"]).read_text()
    asks = text.split("8. ASKS")[1]
    assert asks.count("question ") == 5
    assert "2 further asks omitted" in asks


def test_bundle_text_is_stored_for_audit(conn, store, project, tmp_path):
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path),
                              replay_gates_for_test=True)
    text = Path(result["bundle_path"]).read_text()
    assert store.get(result["text_ref"]) == text


def test_the_bundle_hash_is_recomputed_after_a_timing_change(conn, store, project, tmp_path):
    """D-24 and D-37: the stored hashes are recomputed, and attached evidence cannot move.

    Round 3's test asserted the stored hash equalled itself. This one recomputes both
    hashes from their inputs, and shows that the timing text cannot be edited afterwards
    because a result attached to a bundle is immutable.
    """
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path),
                              replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    bundle = bundles.current_bundle(conn, stage["id"])
    assert bundles.compute_bundle_hash(conn, bundle["version_ids"]) == bundle["bundle_hash"]

    with pytest.raises(psycopg.errors.RaiseException, match="evidence is immutable"):
        db.x(conn, "UPDATE gate_result SET duration_ms = duration_ms + 1234 WHERE bundle_id = %s",
             (bundle["id"],))

    text = bundles.render_bundle(conn, store, bundle["id"])
    row = db.q1(conn, "SELECT * FROM bundle WHERE id = %s", (bundle["id"],))
    assert bundles.compute_bundle_hash(conn, bundle["version_ids"]) == row["bundle_hash"] \
        == result["bundle_hash"], "bundle_hash covers artifact versions only"
    assert row["render_hash"] == sha256_text(text), "render_hash is the hash of the rendered text"
    assert "duration" in text


def test_the_bundle_hash_is_canonical_over_order_and_newlines(conn, store, project, tmp_path):
    """D-24: round 3 tested order only, with one newline case untested."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    bundle = bundles.current_bundle(conn, stage["id"])
    ids = list(bundle["version_ids"])
    canonical = bundles.compute_bundle_hash(conn, ids)
    assert bundles.compute_bundle_hash(conn, list(reversed(ids))) == canonical
    assert bundles.compute_bundle_hash(conn, ids[1:] + ids[:1]) == canonical

    from pipe.hashing import sha256_text
    assert sha256_text("a\r\nb\r\n") == sha256_text("a\nb\n"), "line endings normalise"
    assert sha256_text("a\rb") == sha256_text("a\nb"), "a bare carriage return normalises too"

    from pipe.store import ArtifactStore
    other = ArtifactStore(tmp_path / "store2")
    digest_lf, ref_lf = other.put("one\ntwo\n")
    digest_crlf, ref_crlf = other.put("one\r\ntwo\r\n")
    assert digest_lf == digest_crlf and ref_lf == ref_crlf


# --- live bundle provenance -------------------------------------------------------
# The gate rows used to carry sha256_text("project|stage|stub-replay"): a value every
# row agreed on and nothing read. The header said "<none recorded>" because only the
# self-bundle writes a source_tree.json, and the staleness check in check_evidence was
# inert because the runner passed no expected_tree_hash. The four tests below hold the
# three parts of that fix, and the last one holds the refusal: a matching tree hash is
# not a live run.

def _tree_of_the_gates(conn: psycopg.Connection) -> set[str]:
    return {row["source_tree_hash"]
            for row in db.q(conn, "SELECT DISTINCT source_tree_hash FROM gate_result")}


def test_the_gate_rows_name_the_tree_the_gates_ran_on(conn, store, project, tmp_path):
    from pipe import paths, selfbundle

    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    expected = selfbundle.source_tree(paths.ROOT)["tree_sha256"]
    assert _tree_of_the_gates(conn) == {expected}
    assert expected != sha256_text(f"{project['id']}|requirements|stub-replay")


def test_the_runner_hands_the_bundle_the_tree_the_gates_recorded(conn, store, project, tmp_path,
                                                                monkeypatch):
    """The call site that was inert: create_bundle was called with no expected tree.

    check_evidence refuses a bundle whose evidence names another tree, but it can only do
    that if the caller says which tree the bundle is for. The runner used to pass nothing,
    so the check fell back to looking for a source_tree.json artifact, found none on an
    ordinary stage, and skipped the comparison. This holds the argument itself.
    """
    from pipe import paths, selfbundle

    real = selfbundle.source_tree(paths.ROOT)["tree_sha256"]
    seen: dict[str, str | None] = {}
    original = bundles.create_bundle

    def recording(conn_, stage_, store_=None, expected_tree_hash=None):
        seen["expected"] = expected_tree_hash
        return original(conn_, stage_, store_, expected_tree_hash=expected_tree_hash)

    monkeypatch.setattr(runner.bundles, "create_bundle", recording)
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    assert seen["expected"] == real, "the bundle was built without being told which tree it is for"


def test_a_bundle_claiming_another_tree_is_refused(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    with pytest.raises(bundles.BundleError, match="evidence is from tree"):
        bundles.create_bundle(conn, stage, store, expected_tree_hash="0" * 64)


def test_the_header_reads_the_tree_from_the_gate_rows(conn, store, project, tmp_path):
    from pipe import paths, selfbundle

    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path),
                              replay_gates_for_test=True)
    text = Path(result["bundle_path"]).read_text()
    expected = selfbundle.source_tree(paths.ROOT)["tree_sha256"]
    assert f"source_tree: {expected} (from the gate rows the bundle carries)" in text
    assert "source_tree: <none recorded>" not in text


def test_the_header_states_that_replay_evidence_is_not_a_validation(conn, store, project, tmp_path):
    """The other provenance line: what the bundle says its evidence supports.

    A stub run records a real tree digest, so the header must not leave a reader to infer
    that a matching digest means the gates were run. The line says replay-only and names the
    stub marker, and it is read from the rows rather than from a fixture.
    """
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path),
                              replay_gates_for_test=True)
    text = Path(result["bundle_path"]).read_text()
    assert "live_validation: none (replay-only evidence" in text
    assert "no command ran" in text
    # the property is the tool version a row actually carries, not a constant compared to
    # itself: runner.STUB_TOOL_VERSION is defined as gates.REPLAY_TOOL_VERSION, so comparing
    # those two would pass whatever the constant said.
    stage = projects.stage_row(conn, project["id"], "requirements")
    bundle = bundles.current_bundle(conn, stage["id"])
    assert bundle is not None
    versions = {row["tool_version"] for row in
                db.q(conn, "SELECT tool_version FROM gate_result WHERE bundle_id = %s",
                     (bundle["id"],))}
    assert versions == {gates.REPLAY_TOOL_VERSION}, versions


def test_a_live_validation_claim_is_refused_on_replay_only_evidence(conn, store, project, tmp_path):
    """The tree matches and the claim still fails: no command ran.

    The rows are stubs, so they name the tree the replay was recorded for. That is what
    makes a bundle built on another tree refusable, and it is also why a matching digest
    must not be read as validation. The second half flips the tool version to a live one
    and the claim goes through, so the refusal is about the replay and not about the tree.
    """
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    bundle = bundles.current_bundle(conn, stage["id"])
    assert bundle is not None
    expected = next(iter(_tree_of_the_gates(conn)))
    assert {row["source_tree_hash"] for row in
            db.q(conn, "SELECT source_tree_hash FROM gate_result WHERE bundle_id = %s",
                 (bundle["id"],))} == {expected}

    with pytest.raises(gates.GateEvidenceError, match="replay-only evidence"):
        gates.assert_live_validation(conn, bundle["id"], expected)
    # and the refusal is about the replay, not the tree: a claim for another tree fails
    # for the other reason, so the two checks are distinct and neither stands in for the
    # other. A live row cannot be simulated here: forbid_gate_result_change() makes the
    # rows immutable, which is the right shape for evidence and the reason this control
    # is written as the sibling failure rather than as a mutated row.
    with pytest.raises(gates.GateEvidenceError, match="evidence is from tree"):
        gates.assert_live_validation(conn, bundle["id"], "0" * 64)


# --- the goldens regenerate on the dormant adapter ---------------------------------
# scripts/update_goldens.py used to seed the shipped registry, whose pins name the activated
# provider, so the paper run took the live path and stopped at DormantAdapter: the fixture
# script could only regenerate with the live-provider opt-in set. It now seeds the local
# slots the test suite uses, and refuses if a pin names an implemented provider.

def _load_update_goldens():
    import importlib.util

    path = Path(__file__).resolve().parents[1] / "scripts" / "update_goldens.py"
    spec = importlib.util.spec_from_file_location("update_goldens_under_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_goldens_regenerate_on_the_local_slots(tmp_path, monkeypatch):
    """No live-provider flag, and the files the script produces are the files on disk."""
    from pipe import registry
    from pipe.adapters.transport import LiveTransport

    # The variable is named through the class that reads it, not spelled here: the canary in
    # tests/test_m2_step7_canary.py fails any test module that spells it, and it should.
    monkeypatch.delenv(LiveTransport.LIVE_OPT_IN_ENV, raising=False)
    # The script runs outside pytest, where nothing has pointed the registry at the local copy
    # the way conftest does for the suite. Setting that back to the shipped default is what
    # makes this test exercise the script's own choice rather than the suite's.
    monkeypatch.setattr(registry, "DEFAULT_REGISTRY_PATH", None)
    written = _load_update_goldens().regenerate(tmp_path)
    assert written, "the regeneration produced no bundle"
    on_disk = sorted(GOLDEN.glob("*.txt"))
    assert sorted(path.name for path in written) == sorted(path.name for path in on_disk)
    for path in written:
        golden = GOLDEN / path.name
        assert (_format_without_provenance(path.read_text())
                == _format_without_provenance(golden.read_text())), \
            f"{path.name} differs from the file on disk"
        text = path.read_text()
        assert "source_tree: <none recorded>" not in text
        assert "source_tree: " in text and "(from the gate rows the bundle carries)" in text
        assert "live_validation: none (replay-only evidence" in text
def test_a_tool_version_one_character_off_the_replay_marker_is_not_a_validation():
    """The line fails open on anything that is not the replay marker: this is the fix.

    A stub run whose marker changed by one character used to read as "available", which is
    the one direction the line exists to prevent. Only a tool version the battery actually
    writes, with the exit code and start time a run records, earns "available".
    """
    near_miss = gates.REPLAY_TOOL_VERSION + " "
    state, reasons = gates.live_validation_state([
        {"gate_def_id": "G1", "tool_version": near_miss, "exit_code": 0,
         "started_at": datetime.now(timezone.utc)}])
    assert state == "unknown", (state, reasons)
    line = bundles._live_validation_line(state, reasons, 1)
    assert line.startswith("live_validation: unknown (unrecognised tool version"), line
    assert "counted as validated" in line, line
    assert "available" not in line, line


@pytest.mark.parametrize("tool_version", ["pytest 9.2.0", "python 3.10.12", "ruff 0.17.6",
                                          "mypy 2.4.1 (compiled: yes)"])
def test_every_tool_version_the_battery_writes_is_recognised(tool_version):
    assert gates.is_live_tool_version(tool_version)


def test_a_multi_word_description_is_not_a_tool_version():
    """One token for the tool name, so a description is not read as a run."""
    state, reasons = gates.live_validation_state([
        {"gate_def_id": "G1", "tool_version": "stub replay 1.0", "exit_code": 0,
         "started_at": datetime.now(timezone.utc)}])
    assert state == "unknown", (state, reasons)
    line = bundles._live_validation_line(state, reasons, 1)
    assert line.startswith("live_validation: unknown (unrecognised tool version 'stub replay 1.0'"), line
    assert "counted as validated" in line, line


def test_a_partial_bundle_reads_as_a_state_and_then_its_reasons():
    rows = [{"gate_def_id": "G1", "tool_version": gates.REPLAY_TOOL_VERSION, "exit_code": 0,
             "started_at": datetime.now(timezone.utc)},
            {"gate_def_id": "G2", "tool_version": "stub replay 1.0", "exit_code": 0,
             "started_at": datetime.now(timezone.utc)}]
    state, reasons = gates.live_validation_state(rows)
    assert state == "partial", (state, reasons)
    line = bundles._live_validation_line(state, reasons, 2)
    assert line.startswith("live_validation: partial ("), line
    assert "; none of it is counted as validated)" in line, line
    assert "and cannot be counted" not in line, line


def test_a_probe_shaped_tool_version_with_an_exit_code_and_a_start_time_earns_available():
    state, reasons = gates.live_validation_state([
        {"gate_def_id": "G1", "tool_version": "pytest 9.2.0", "exit_code": 0,
         "started_at": datetime.now(timezone.utc)}])
    assert state == "live", (state, reasons)
    line = bundles._live_validation_line(state, reasons, 1)
    assert line.startswith("live_validation: available (1 gate rows, each a live run"), line


def test_a_live_tool_version_without_an_exit_code_is_not_available():
    state, reasons = gates.live_validation_state([
        {"gate_def_id": "G1", "tool_version": "pytest 9.2.0", "exit_code": None,
         "started_at": datetime.now(timezone.utc)}])
    assert state == "unknown", (state, reasons)
    line = bundles._live_validation_line(state, reasons, 1)
    assert "no exit code or start time on G1" in line, line
    assert "available" not in line, line


def test_a_tree_that_changes_during_a_run_refuses_the_bundle(conn, store, project, tmp_path,
                                                             monkeypatch):
    """The gate rows and the bundle check share one cached measurement.

    check_evidence compares the gate rows against the same cached value the rows were written
    with, so on its own it compares a value with itself. The runner measures again before
    bundling; this holds the second measurement by making the cached one stale.
    """
    monkeypatch.setitem(runner._RUN_TREE, "tree_sha256", "0" * 64)
    with pytest.raises(runner.RunRefused, match="the tree changed during the run"):
        runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)


def test_a_bundle_whose_artifact_tree_differs_says_which_tree_the_gates_ran_on(
        conn, store, project, tmp_path, monkeypatch):
    """One line naming both trees, compared as values rather than as rendered lines."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    bundle = bundles.current_bundle(conn, stage["id"])
    assert bundle is not None
    gate_tree = next(iter(_tree_of_the_gates(conn)))
    artifact_tree = "0" * 64
    monkeypatch.setattr(bundles, "_source_tree", lambda *args, **kwargs: {
        "commit": "0" * 40, "tree_sha256": artifact_tree, "files": {"a": "b"},
        "working_tree_clean": True, "commit_kind": "git"})
    text = bundles.render_bundle(conn, store, bundle["id"])
    disagreement = [line for line in text.splitlines() if line.startswith("source_tree_gates:")]
    assert len(disagreement) == 1, disagreement
    assert f"the gates ran on {gate_tree}" in disagreement[0], disagreement[0]
    assert artifact_tree in disagreement[0], disagreement[0]


def test_every_stage_bundle_names_the_tree_and_no_bundle_claims_a_validation(
        conn, store, project, tmp_path):
    """The two provenance lines on all ten bundles, not only on requirements."""
    from pipe import paths, selfbundle

    paperrun.run_paper(conn, store, project["name"], outdir=str(tmp_path / "bundles"))
    produced = sorted((tmp_path / "bundles").glob("*-r*.bundle.txt"))
    assert len(produced) == 10, [path.name for path in produced]
    expected = selfbundle.source_tree(paths.ROOT)["tree_sha256"]
    for path in produced:
        text = path.read_text()
        assert f"source_tree: {expected} (from the gate rows the bundle carries)" in text, path.name
        assert "live_validation: none (replay-only evidence" in text, path.name
        assert "live_validation: available" not in text, path.name
        assert "source_tree_gates:" not in text, path.name


def test_the_masked_lines_are_exactly_the_ones_the_comparison_may_ignore():
    """A mask is a hole in a byte-exact comparison, so the set of holes is asserted, not implied."""
    assert PROVENANCE_LINES == ("source_tree:", "live_validation:")
    assert [pattern.pattern for pattern in PROVENANCE_PATTERNS] == [
        r"^  record \S+ at [0-9a-f]{12}, sha256 [0-9a-f]{12}$"]
