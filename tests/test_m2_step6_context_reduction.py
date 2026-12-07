"""M2 step 6: the context reduction ladder, its pack hash and its reduction record."""
from __future__ import annotations

import pytest

from pipe import context
from pipe.failures import ContextOverflow


def _items(*sizes):
    return [context.Item(key=f"{p}-{n}", priority=p, text="x" * (size * 4))
            for n, (p, size) in enumerate(sizes)]


def test_the_pack_hash_covers_the_items_and_is_kept_alongside_the_input_hash() -> None:
    items = _items(("P0", 10), ("P1", 10))
    packed = context.pack(items, budget=1000)
    assert packed.record["items_hash"] == packed.record["pack_hash"]
    assert packed.pack_hash == context.pack_hash(items)


def test_a_pack_that_fits_is_untouched_and_not_marked_reduced() -> None:
    items = _items(("P0", 10), ("P1", 10), ("P3", 10))
    packed = context.pack(items, budget=100)
    assert packed.reduced is False
    assert packed.record["removed"] == [] and packed.record["summarised"] == []
    assert [i.key for i in packed.items] == [i.key for i in items]
    assert packed.pack_hash == context.pack_hash(items)


def test_p3_goes_first_and_protected_content_is_byte_identical() -> None:
    items = _items(("P0", 10), ("P1", 10), ("P2", 10), ("P3", 10))
    packed = context.pack(items, budget=35)
    assert packed.reduced is True
    assert packed.record["removed"] == ["P3-3"]
    assert [i.key for i in packed.items if i.priority == "P3"] == []
    before = {i.key: i.text for i in items}
    for item in packed.items:
        if item.priority in context.PROTECTED:
            assert item.text == before[item.key], "P0 and P1 are byte-identical after reduction"


def test_p2_goes_only_when_dropping_p3_was_not_enough() -> None:
    items = _items(("P0", 10), ("P1", 10), ("P2", 10), ("P2", 10), ("P3", 10))
    packed = context.pack(items, budget=25)
    assert packed.record["removed"] == ["P2-2", "P2-3", "P3-4"]
    assert packed.tokens <= 25


def test_p2_is_summarised_within_its_own_budget_before_it_is_dropped() -> None:
    items = _items(("P0", 10), ("P1", 10), ("P2", 10))
    original = items[2]
    packed = context.pack(items, budget=28, summarise=lambda item: item.text)  # a lazy summariser
    assert packed.record["summarised"] == ["P2-2"]
    assert packed.record["removed"] == [], "the rung summarises before anything is dropped"
    assert packed.tokens <= 28
    summarised = next(i.text for i in packed.items if i.priority == "P2")
    assert len(summarised) == context.summarise_budget(original) * 4, (
        "the ladder enforces the budget rather than trusting the summariser")
    assert context.summarise_budget(original) == max(1, int(original.tokens * 0.25))


def test_a_reduced_pack_cannot_be_mistaken_for_a_full_one() -> None:
    items = _items(("P0", 10), ("P1", 10), ("P2", 10), ("P3", 10))
    full = context.pack(items, budget=100)
    reduced = context.pack(items, budget=35)
    assert full.pack_hash != reduced.pack_hash
    assert full.record["reduced"] is False and reduced.record["reduced"] is True
    assert reduced.record["removed"] and not full.record["removed"]


def test_protected_content_is_never_dropped_and_the_pack_refuses_instead() -> None:
    items = _items(("P0", 10), ("P1", 10), ("P3", 10))
    with pytest.raises(ContextOverflow) as raised:
        context.pack(items, budget=15)
    assert raised.value.reduced is True
    assert "does not fit" in str(raised.value)


def test_the_record_names_what_was_kept_so_a_reader_can_check_the_protection() -> None:
    items = _items(("P0", 10), ("P1", 10), ("P2", 10), ("P3", 10))
    packed = context.pack(items, budget=35)
    assert packed.record["kept_protected"] == ["P0-0", "P1-1"]
    assert packed.record["tokens"] == packed.tokens
