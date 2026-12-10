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
from pipe.store import ArtifactStore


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
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))

    author = [call for call in seen if "defects" not in call]
    assert len(author) == 1
    sent = author[0]["prompt_text"]
    assert new_words in sent, "the request the author is called with must contain the changed brief"
    assert "SYNTHETIC TEST BRIEF: a members-and-records" not in sent, "the old words must be gone"
    bundle = next(tmp_path.glob("requirements-r1.bundle.txt")).read_text()
    assert f"brief intake v2 sha256={_sha(new_words)}" in bundle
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
        runner.run_stage(conn, store, bare["name"], "requirements", outdir=str(tmp_path))
    assert seen == [], "no call may be made for a stage that has no brief"


def test_briefs_are_append_only(conn, store, project) -> None:
    import psycopg

    with pytest.raises(psycopg.errors.RaiseException):
        conn.execute("UPDATE project_brief SET content_hash = 'x'")
