"""The row state: a narrow dump, a manifest that names what it is, and a loader that refuses.

The refusal is the point. A state file that can be loaded against any tree is a state file that lets
a row quote a run it did not read, which is the defect this file exists to make impossible.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import m2_row_state  # noqa: E402 - the script under test, imported by path


def test_the_dump_names_its_run_its_commit_and_its_tree(conn, dsn, tmp_path) -> None:
    """A real dump of a real database: the manifest is what makes it citable."""
    from pipe import selfbundle

    manifest = m2_row_state.dump(dsn=dsn, out_dir=tmp_path, run_id="48962415105",
                                 commit="e08752bc686a3c20434e9010aed05e5ed8777976")
    assert manifest["tree_sha256"] == selfbundle.source_tree(ROOT)["tree_sha256"]
    assert manifest["run_id"] == "48962415105"
    assert manifest["commit"].startswith("e08752b")
    assert manifest["tables"] == list(m2_row_state.TABLES)
    on_disk = json.loads((tmp_path / m2_row_state.MANIFEST_FILE).read_text(encoding="utf-8"))
    assert on_disk == manifest
    state = (tmp_path / m2_row_state.STATE_FILE).read_text(encoding="utf-8")
    # The registry is seeded by the fixture, so a real dump of this database has rows in it and
    # the file names the tables the six builders read rather than a whole-database dump.
    assert manifest["rows"] > 0
    for table in ("provider", "stage_model_pin", "quota_tolerance"):
        assert f"INSERT INTO public.{table} " in state, table
    for absent in ("prompt_version", "review_round"):
        assert absent not in state, f"{absent} is not one of the tables a row reads"


def test_the_loader_refuses_a_state_from_another_tree(conn, dsn, tmp_path) -> None:
    m2_row_state.dump(dsn=dsn, out_dir=tmp_path, run_id="1", commit="a" * 40)
    with pytest.raises(m2_row_state.RowStateRefused, match="this bundle is tree"):
        m2_row_state.load(dsn=dsn, state_dir=tmp_path, expect_tree_hash="b" * 64)


def test_the_loader_refuses_a_manifest_that_names_no_run(dsn, tmp_path) -> None:
    (tmp_path / m2_row_state.STATE_FILE).write_text("", encoding="utf-8")
    (tmp_path / m2_row_state.MANIFEST_FILE).write_text(json.dumps({
        "schema_version": m2_row_state.SCHEMA_VERSION, "run_id": "", "commit": "c" * 40,
        "tree_sha256": "d" * 64, "tables": list(m2_row_state.TABLES),
        "file": m2_row_state.STATE_FILE, "rows": 0}), encoding="utf-8")
    with pytest.raises(m2_row_state.RowStateRefused, match="names no run"):
        m2_row_state.load(dsn=dsn, state_dir=tmp_path, expect_tree_hash="d" * 64)


def test_the_loader_refuses_a_missing_manifest(dsn, tmp_path) -> None:
    with pytest.raises(m2_row_state.RowStateRefused, match="no row state manifest"):
        m2_row_state.load(dsn=dsn, state_dir=tmp_path, expect_tree_hash="d" * 64)
