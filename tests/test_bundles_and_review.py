"""Review bundle format (plan section 4.2) and the review/approval protocol.

The bundle writer is locked against golden files: a change in the format is a
visible diff, not a silent one. Regenerate deliberately with
``python3 scripts/update_goldens.py`` and read the diff.
"""
from __future__ import annotations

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
]


class CleanGates(StubAgents):
    """Stub whose gates always pass, so the first attempt is the candidate."""

    def gate_scenario(self, stage_key: str, index: int) -> dict:
        return {}


def _paper_run(conn, store, tmp_path) -> dict:
    return paperrun.run_paper(conn, store, "golden-synthetic", outdir=str(tmp_path / "bundles"))


def test_bundle_has_the_eight_sections_in_the_fixed_order(conn, store, project, tmp_path):
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))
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
                              outdir=str(tmp_path))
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
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))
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
                              outdir=str(tmp_path))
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
        assert path.read_text() == golden.read_text(), f"{path.name} differs from its golden file"


def test_bundle_hash_covers_the_artifact_versions(conn, store, project, tmp_path):
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))
    stage = projects.stage_row(conn, project["id"], "requirements")
    bundle = bundles.current_bundle(conn, stage["id"])
    assert bundle is not None
    assert bundle["bundle_hash"] == result["bundle_hash"]
    version_ids = list(bundle["version_ids"])
    assert bundles.compute_bundle_hash(conn, version_ids) == bundle["bundle_hash"]
    assert bundles.compute_bundle_hash(conn, version_ids[:-1]) != bundle["bundle_hash"]


def test_review_records_defects_and_the_next_round_reads_them(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))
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

    monkeypatch.setattr(stub, "author_output", blank_checklist)
    result = runner.run_stage(conn, store, project["name"], "requirements", stubs=stub,
                              outdir=str(tmp_path))
    text = Path(result["bundle_path"]).read_text()
    assert "| MISSING | evidence: - | reason: item not filled by the author" in text


def test_asks_are_capped_at_five(conn, store, project, tmp_path, monkeypatch):
    stub = CleanGates()
    original = stub.author_output

    def chatty(stage_key: str):
        output = original(stage_key)
        output["asks"] = [f"question {n}" for n in range(1, 8)]
        return output

    monkeypatch.setattr(stub, "author_output", chatty)
    result = runner.run_stage(conn, store, project["name"], "requirements", stubs=stub,
                              outdir=str(tmp_path))
    text = Path(result["bundle_path"]).read_text()
    asks = text.split("8. ASKS")[1]
    assert asks.count("question ") == 5
    assert "2 further asks omitted" in asks


def test_bundle_text_is_stored_for_audit(conn, store, project, tmp_path):
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))
    text = Path(result["bundle_path"]).read_text()
    assert store.get(result["text_ref"]) == text


def test_the_bundle_hash_is_recomputed_after_a_timing_change(conn, store, project, tmp_path):
    """D-24 and D-37: the stored hashes are recomputed, and attached evidence cannot move.

    Round 3's test asserted the stored hash equalled itself. This one recomputes both
    hashes from their inputs, and shows that the timing text cannot be edited afterwards
    because a result attached to a bundle is immutable.
    """
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))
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
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))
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
