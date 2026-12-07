"""M2 step 6, R4-3: a reduced run carries its record and cannot be mistaken for a full one."""
from __future__ import annotations

import json
from pathlib import Path

from pipe import db, hashing, projects, prompt, runner

ROOT = Path(__file__).resolve().parents[1]


def _catalog() -> dict:
    return json.loads((ROOT / "fixtures" / "catalog.json").read_text())


def _author_attempt(conn, project):
    return db.q1(
        conn,
        """
        SELECT a.* FROM attempt a JOIN stage s ON s.id = a.stage_id
         WHERE s.project_id = %s AND a.kind = 'author'
         ORDER BY a.started_at DESC LIMIT 1
        """,
        (project["id"],),
    )


def _set_window(conn, tokens: int | None) -> None:
    db.x(conn, "UPDATE model_registry SET context_tokens = %s WHERE provider_id = 'local-stub' "
               "AND model_id = 'stub-author-v1'", (tokens,))


def test_a_reduced_run_is_marked_and_cannot_be_mistaken_for_a_full_one(conn, store, project,
                                                                      tmp_path) -> None:
    stage = projects.stage_row(conn, project["id"], "requirements")
    full_text = prompt.build_author_prompt(conn, store, project=project, stage=stage,
                                           catalog=_catalog(), upstream_versions=[])
    full_hash = hashing.sha256_text(full_text)

    _set_window(conn, 400)  # a budget of 300 tokens: enough for the protected content, not the rest
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))

    attempt = _author_attempt(conn, project)
    record = attempt["reduction_record"]
    if isinstance(record, str):
        record = json.loads(record)
    assert record is not None, "a reduced run always carries its record"
    assert record["reduced"] is True
    assert attempt["pack_hash"] == record["pack_hash"]
    assert attempt["prompt_hash"] != full_hash, "the reduced prompt is a different input"
    assert record["removed"] or record["summarised"], "the record names what gave way"

    bundle = next(tmp_path.glob("requirements-r1.bundle.txt")).read_text()
    assert "--- context reduction ---" in bundle
    assert "reduced=yes" in bundle
    assert record["pack_hash"][:12] in bundle


def test_a_full_run_says_so_and_carries_no_reduction(conn, store, project, tmp_path) -> None:
    stage = projects.stage_row(conn, project["id"], "requirements")
    full_text = prompt.build_author_prompt(conn, store, project=project, stage=stage,
                                           catalog=_catalog(), upstream_versions=[])
    _set_window(conn, 100000)
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))

    attempt = _author_attempt(conn, project)
    record = attempt["reduction_record"]
    if isinstance(record, str):
        record = json.loads(record)
    assert record is not None and record["reduced"] is False
    assert attempt["prompt_hash"] == hashing.sha256_text(full_text), "nothing was reduced"
    bundle = next(tmp_path.glob("requirements-r1.bundle.txt")).read_text()
    assert "reduced=no" in bundle
    assert "omitted: the context was reduced" not in bundle


def test_no_window_means_no_budget_and_the_prompt_is_built_whole(conn, store, project,
                                                                tmp_path) -> None:
    _set_window(conn, None)
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))
    attempt = _author_attempt(conn, project)
    assert attempt["pack_hash"] is None and attempt["reduction_record"] is None
