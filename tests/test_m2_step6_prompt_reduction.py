"""M2 step 6: the author prompt built through the reduction ladder."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipe.failures import ContextOverflow

from pipe import projects, prompt

ROOT = Path(__file__).resolve().parents[1]


def _setup(conn, project):
    catalog = json.loads((ROOT / "fixtures" / "catalog.json").read_text())
    stage = projects.stage_row(conn, project["id"], "requirements")
    return catalog, stage, []


def test_a_generous_budget_reproduces_the_prompt_exactly(conn, store, project) -> None:
    catalog, stage, upstream = _setup(conn, project)
    expected = prompt.build_author_prompt(conn, store, project=project, stage=stage,
                                          catalog=catalog, upstream_versions=upstream)
    text, packed = prompt.packed_author_prompt(conn, store, project=project, stage=stage,
                                               catalog=catalog, upstream_versions=upstream,
                                               budget=100000)
    assert text == expected, "with room to spare the ladder changes nothing"
    assert packed.reduced is False
    assert packed.record["removed"] == []


def test_a_tight_budget_drops_the_catalog_and_says_so_in_the_text(conn, store, project) -> None:
    catalog, stage, upstream = _setup(conn, project)
    full = prompt.build_author_prompt(conn, store, project=project, stage=stage, catalog=catalog,
                                      upstream_versions=upstream)
    text, packed = prompt.packed_author_prompt(conn, store, project=project, stage=stage,
                                               catalog=catalog, upstream_versions=upstream,
                                               budget=max(1, len(full) // 4 // 6))
    assert packed.reduced is True
    assert packed.record["removed"] or packed.record["summarised"]
    assert "omitted: the context was reduced to fit" in text
    assert "You are the" in text, "the instructions are never reduced away"
    assert len(text) < len(full)


def test_a_budget_smaller_than_the_protected_content_refuses_instead_of_truncating(
        conn, store, project) -> None:
    catalog, stage, upstream = _setup(conn, project)
    with pytest.raises(ContextOverflow, match="does not fit"):
        prompt.packed_author_prompt(conn, store, project=project, stage=stage, catalog=catalog,
                                    upstream_versions=upstream, budget=1)


def test_the_instructions_are_outside_the_pack_and_always_present(conn, store, project) -> None:
    catalog, stage, upstream = _setup(conn, project)
    full = prompt.build_author_prompt(conn, store, project=project, stage=stage, catalog=catalog,
                                      upstream_versions=upstream)
    text, packed = prompt.packed_author_prompt(conn, store, project=project, stage=stage,
                                               catalog=catalog, upstream_versions=upstream,
                                               budget=max(1, len(full) // 4 // 6))
    assert packed.reduced is True
    assert "You are the" in text
    assert "Do not edit protected paths" in text
    assert packed.record["pack_hash"], "a reduced prompt still carries its pack identity"
