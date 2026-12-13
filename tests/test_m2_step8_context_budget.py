"""M2 step 8: the documented budget per tier, the boundary, and the refusal that names what could
not fit. P0 and P1 are protected, and a reduced pack cannot be read as a full one."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from pipe import context, db, projects, prompt, runner
from pipe.failures import ContextOverflow

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "m2-step8-context-budget.md"


def _item(key: str, priority: str, tokens: int) -> context.Item:
    return context.Item(key=key, priority=priority, text="x" * (tokens * 4))


def _documented_shares() -> dict[str, float]:
    """The per-tier shares as the document states them, so the code can be held to the document."""
    shares: dict[str, float] = {}
    for line in DOC.read_text().splitlines():
        match = re.match(r"^\| (P[0-3]) \|[^|]*\| (\d+)% \|$", line.strip())
        if match:
            shares[match.group(1)] = int(match.group(2)) / 100
    return shares


def test_the_documented_tier_budgets_are_the_ones_the_code_packs_against() -> None:
    documented = _documented_shares()
    assert documented, "the document must state a share per tier"
    assert documented == context.TIER_SHARES, (
        "docs/m2-step8-context-budget.md and TIER_SHARES disagree; the documented budget is the "
        "one the code packs against, so the two move together")
    assert abs(sum(context.TIER_SHARES.values()) - 1.0) < 1e-9, "the shares divide the whole budget"
    assert pytest.approx(0.70) == context.PROTECTED_SHARE, (
        "P0 and P1 together are the documented protected share")


def test_the_tier_allowances_scale_with_the_budget() -> None:
    allowances = context.tier_budgets(1000)
    assert allowances == {"P0": 400, "P1": 300, "P2": 200, "P3": 100}
    assert context.tier_budgets(2000) == {"P0": 800, "P1": 600, "P2": 400, "P3": 200}
    assert sum(context.tier_budgets(1000).values()) <= 1000


def test_a_pack_at_exactly_the_budget_is_not_reduced_and_keeps_protected_content_whole() -> None:
    items = [_item("P0-0", "P0", 10), _item("P1-1", "P1", 10), _item("P3-2", "P3", 10)]
    packed = context.pack(items, budget=30)
    assert packed.tokens == 30, "the pack is exactly at the boundary"
    assert packed.reduced is False, "a pack that fits is not a reduced pack"
    assert packed.record["removed"] == [] and packed.record["summarised"] == []
    kept = {item.key: item.text for item in packed.items}
    assert kept["P0-0"] == items[0].text and kept["P1-1"] == items[1].text


def test_one_token_over_the_budget_reduces_and_leaves_protected_content_byte_identical() -> None:
    items = [_item("P0-0", "P0", 10), _item("P1-1", "P1", 10), _item("P3-2", "P3", 11)]
    packed = context.pack(items, budget=30)
    assert packed.reduced is True
    assert packed.record["removed"] == ["P3-2"], "P3 gives way first"
    kept = {item.key: item.text for item in packed.items}
    assert kept["P0-0"] == items[0].text, "P0 is byte-identical after reduction"
    assert kept["P1-1"] == items[1].text, "P1 is byte-identical after reduction"
    assert packed.tokens <= 30


def test_a_pack_whose_protected_content_cannot_fit_refuses_and_names_each_item() -> None:
    items = [_item("P0-0", "P0", 20), _item("P1-1", "P1", 20), _item("P2-2", "P2", 5)]
    with pytest.raises(ContextOverflow) as raised:
        context.pack(items, budget=30, summarise=lambda item: "s")
    message = str(raised.value)
    assert "does not fit" in message
    assert "P0-0 (20 tokens)" in message and "P1-1 (20 tokens)" in message, (
        "the refusal names the protected content that could not fit, item by item")
    assert "P2-2" not in message, "a droppable item is not what the refusal names"


def test_the_refusal_carries_the_protected_facts_as_fields() -> None:
    items = [_item("P0-0", "P0", 20), _item("P1-1", "P1", 20)]
    with pytest.raises(ContextOverflow) as raised:
        context.pack(items, budget=30)
    error = raised.value
    assert error.protected_keys == ["P0-0", "P1-1"]
    assert error.protected_tokens == 40
    assert error.budget == 30
    assert error.reduced is True


def test_the_record_carries_the_budget_and_the_tier_allowances_it_was_measured_against() -> None:
    items = [_item("P0-0", "P0", 10), _item("P1-1", "P1", 10), _item("P3-2", "P3", 40)]
    packed = context.pack(items, budget=50)
    record = packed.record
    assert record["budget"] == 50
    assert record["tier_budgets"] == {"P0": 20, "P1": 15, "P2": 10, "P3": 5}
    assert record["protected_tokens"] == 20
    assert record["protected_share_used"] == pytest.approx(0.4)
    assert record["reduced"] is True and record["removed"] == ["P3-2"]


def _catalog() -> dict:
    return json.loads((ROOT / "fixtures" / "catalog.json").read_text())


def _set_window(conn, tokens: int | None) -> None:
    db.x(conn, "UPDATE model_registry SET context_tokens = %s WHERE provider_id = 'local-stub' "
               "AND model_id = 'stub-author-v1'", (tokens,))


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


def test_a_reduced_run_records_its_budget_and_the_bundle_renders_as_before(conn, store, project,
                                                                         tmp_path) -> None:
    """The step 8 fields are stored on the attempt and deliberately not rendered, so a bundle
    written before step 8 renders byte for byte as it did."""
    _set_window(conn, 400)  # a budget of 300 tokens: enough for the protected content, not the rest
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)

    attempt = _author_attempt(conn, project)
    record = attempt["reduction_record"]
    if isinstance(record, str):
        record = json.loads(record)
    assert record is not None and record["reduced"] is True
    assert record["budget"] == 300
    assert record["tier_budgets"] == {"P0": 120, "P1": 90, "P2": 60, "P3": 30}
    assert record["protected_tokens"] <= record["budget"], "protected content fitted"
    assert record["removed"] or record["summarised"], "the record names what gave way"

    bundle = next(tmp_path.glob("requirements-r1.bundle.txt")).read_text()
    assert "--- context reduction ---" in bundle
    assert "reduced=yes" in bundle
    assert record["pack_hash"][:12] in bundle
    for field in ("tier_budgets", "protected_share_used", "protected_tokens"):
        assert field not in bundle, (
            f"{field} is stored on the attempt and must not change the bundle's rendering")


def test_the_prompt_builder_carries_the_budget_into_the_record(conn, store, project) -> None:
    stage = projects.stage_row(conn, project["id"], "requirements")
    text, packed = prompt.packed_author_prompt(conn, store, project=project, stage=stage,
                                               catalog=_catalog(), upstream_versions=[],
                                               budget=100000)
    assert packed.reduced is False
    assert packed.record["budget"] == 100000
    assert packed.record["tier_budgets"]["P0"] == 40000
    assert packed.record["input_sha256"] == packed.pack_hash, "the pack hash is the sent bytes"
    assert text
