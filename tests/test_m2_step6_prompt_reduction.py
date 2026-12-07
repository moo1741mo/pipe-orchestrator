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


def test_the_pack_hash_is_taken_over_the_serialised_input_not_the_item_list(conn, store,
                                                                           project) -> None:
    from pipe.hashing import sha256_text
    catalog, stage, upstream = _setup(conn, project)
    text, packed = prompt.packed_author_prompt(conn, store, project=project, stage=stage,
                                               catalog=catalog, upstream_versions=upstream,
                                               budget=100000)
    assert packed.pack_hash == sha256_text(text), "the hash names the bytes the adapter would get"
    assert packed.record["input_sha256"] == packed.pack_hash
    reduced_text, reduced = prompt.packed_author_prompt(
        conn, store, project=project, stage=stage, catalog=catalog,
        upstream_versions=upstream, budget=max(1, len(text) // 4 // 6))
    assert reduced.pack_hash == sha256_text(reduced_text)
    assert reduced.pack_hash != packed.pack_hash, "a reduced input never shares the full one's hash"


def test_the_summarisation_rung_runs_through_the_ladder_in_the_prompt_build(conn, store, project,
                                                                           monkeypatch) -> None:
    """A large P2 input, so the summarisation rung is reachable and is the rung that fits it."""
    catalog, stage, _upstream = _setup(conn, project)
    monkeypatch.setattr(prompt, "_render_inputs", lambda store, versions: "y" * 8000)  # 2000 tokens
    full, full_pack = prompt.packed_author_prompt(conn, store, project=project, stage=stage,
                                                  catalog=catalog, upstream_versions=[],
                                                  budget=100000)
    seen: list[str] = []

    def summarise(item):
        seen.append(item.key)
        return item.text  # a lazy summariser, so the ladder's budget has to bite

    text, packed = prompt.packed_author_prompt(
        conn, store, project=project, stage=stage, catalog=catalog, upstream_versions=[],
        budget=600, summarise=summarise)
    assert seen == ["p2-inputs"], "the rung runs through the ladder, on the P2 item only"
    assert packed.record["summarised"] == ["p2-inputs"]
    assert packed.record["removed"], "P3 went first"
    assert len(text) < len(full)
    assert "You are the" in text and "Do not edit protected paths" in text
    assert "yyyy" in text, "the summarised input is still in the prompt, not dropped"
    assert text.count("omitted: the context was reduced") >= 1, "the catalog gave way, as the ladder says"
