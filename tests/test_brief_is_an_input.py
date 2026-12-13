"""A stage's brief is a versioned input that reaches the model, and a stage without one refuses.

The defect this pins: a design brief written into the catalog row was refused at seed time, the
database kept the old text, and a live design run was spent on a prompt that never contained the
new words. A changed header would not have shown it. These tests look at the request the author
call is made with, and at the hash the bundle records for that same text.
"""
from __future__ import annotations

import hashlib

import pytest

from pipe import execution, projects, runner


def _watch(monkeypatch):
    seen: list[dict] = []
    real = execution.run

    def spy(conn, **kwargs):
        seen.append(kwargs)
        return real(conn, **kwargs)

    monkeypatch.setattr(execution, "run", spy)
    return seen


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_the_author_request_carries_the_changed_brief_and_the_bundle_records_its_hash(
        conn, store, project, tmp_path, monkeypatch) -> None:
    new_words = "SYNTHETIC TEST BRIEF v2: a quiet, dense, premium-feeling members app."
    projects.register_brief(conn, store, project["id"], "intake", new_words, actor="test")
    seen = _watch(monkeypatch)
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)

    author = [call for call in seen if "defects" not in call]
    assert len(author) == 1
    sent = author[0]["prompt_text"]
    assert new_words in sent, "the request the author is called with must contain the changed brief"
    assert "SYNTHETIC TEST BRIEF: a members-and-records" not in sent, "the old words must be gone"
    bundle = next(tmp_path.glob("requirements-r1.bundle.txt")).read_text()
    assert f"input_brief_used: intake v2 sha256={_sha(new_words)}" in bundle
    assert f"sha256 {_sha(new_words)}" in sent, "the hash recorded is the hash of the sent words"


def test_a_different_brief_is_a_different_input_hash(conn, store, project, tmp_path) -> None:
    first = runner._input_bundle_hash([], projects.latest_brief(conn, store, project["id"], "intake"))
    projects.register_brief(conn, store, project["id"], "intake", "other words", actor="test")
    second = runner._input_bundle_hash([], projects.latest_brief(conn, store, project["id"], "intake"))
    assert first != second


def test_a_stage_without_its_brief_refuses_and_does_not_fall_back(conn, store, seeded, tmp_path,
                                                                 monkeypatch) -> None:
    bare = projects.create_project(seeded, name="no-brief", data_class="synthetic",
                                   frontend_pack_id="frontend-react", backend_pack_id="backend-node")
    seen = _watch(monkeypatch)
    with pytest.raises(runner.RunRefused, match="needs a intake brief"):
        runner.run_stage(conn, store, bare["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    assert seen == [], "no call may be made for a stage that has no brief"


def test_briefs_are_append_only(conn, store, project) -> None:
    import psycopg

    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("UPDATE project_brief SET content_hash = 'x'")


def test_a_repair_is_made_against_the_same_brief_revision_as_the_author(
        conn, store, project, tmp_path, monkeypatch) -> None:
    from pipe import review

    first = projects.latest_brief(conn, store, project["id"], "intake")
    seen = _watch(monkeypatch)
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    review.record_review(
        conn, store, stage, verdict="fail",
        defects=[{"id": "D1", "severity": "blocker", "location": "requirements/prd.json",
                  "description": "no deletion story", "required_fix": "add a deletion story"}])
    # a newer revision is registered between the author call and the repair call
    later = "SYNTHETIC TEST BRIEF v2: words the author never saw."
    projects.register_brief(conn, store, project["id"], "intake", later, actor="test")
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)

    author = [c for c in seen if "defects" not in c]
    repair = [c for c in seen if "repairing a rejected submission" in c["prompt_text"]]
    assert len(author) == 1 and repair, "one author call and at least one repair call"
    assert first["text"] in author[0]["prompt_text"]
    for call in repair:
        assert first["text"] in call["prompt_text"], "the repair carries the author's revision"
        assert later not in call["prompt_text"], "and not the revision registered after it"
        assert f"sha256 {first['content_hash']}" in call["prompt_text"]


def test_the_bundle_prints_the_exact_brief_next_to_its_hash(conn, store, project, tmp_path) -> None:
    words = "SYNTHETIC TEST BRIEF v2: line one.\nLine two with a matrix | a | b |"
    projects.register_brief(conn, store, project["id"], "intake", words, actor="test")
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    bundle = next(tmp_path.glob("requirements-r1.bundle.txt")).read_text()
    marker = f"--- input brief intake v2 | sha256={_sha(words)} ---\n"
    assert marker in bundle
    printed = bundle.split(marker, 1)[1].split("\n--- end input brief ---", 1)[0]
    assert printed == words, "the printed text is the registered text, and its hash is the printed hash"
    assert _sha(printed) == _sha(words)
    # the rendered bytes are checked against the hash the run itself recorded: rebuild the attempt's
    # input hash from the printed text alone and compare it with the attempt row
    from pipe import db

    recorded = db.q1(conn, "SELECT input_bundle_hash FROM attempt WHERE kind = 'author' "
                           "ORDER BY started_at DESC LIMIT 1")["input_bundle_hash"]
    rebuilt = runner._input_bundle_hash([], {"name": "intake", "version_no": 2, "content_hash": _sha(printed)})
    assert rebuilt == recorded, "the printed bytes are the bytes the run recorded"
    assert "everything between the markers is INPUT" in bundle


def test_only_the_revision_the_run_used_is_printed(conn, store, project, tmp_path) -> None:
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path / "one"),
                     replay_gates_for_test=True)
    projects.register_brief(conn, store, project["id"], "intake", "A LATER REVISION nobody ran.",
                            actor="test")
    from pipe import bundles, db

    bundle_id = db.q1(conn, "SELECT id FROM bundle ORDER BY created_at DESC LIMIT 1")["id"]
    text = bundles.render_bundle(conn, store, bundle_id)
    assert "A LATER REVISION nobody ran." not in text, "a version the run never saw is not printed"
    assert "v2 sha256=" in text, "but it is listed by number and hash"
    assert "input_brief_used: intake v1" in text
