"""M2: the allowlist and the terms rows, in the state they are actually in today.

Every entry in fixtures/provider_activation.json is a provider the owner decided may be used, and
every seeded terms row for those providers is a draft, because nobody has reviewed the training
position, the retention position or the quota with him yet. The gate refuses a draft, so the honest
assertion today is that each entry is refused, by name, with that reason.

This is the test that catches the quiet failure: if someone marks the real rows reviewed without a
review having happened, the draft refusal stops firing and this fails. When his review does land,
the test flips to asserting that every entry passes, and that is the change to make then, not now.

The suite-wide stand-in fixture is switched off here, so these assertions run against the state a
freshly seeded database is actually in.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from pipe import db, terms, usability

ROOT = Path(__file__).resolve().parents[1]
ALLOWLIST = ROOT / "fixtures" / "provider_activation.json"

pytestmark = pytest.mark.no_stand_in_terms


def _entries() -> list[dict]:
    entries = json.loads(ALLOWLIST.read_text(encoding="utf-8"))["entries"]
    assert entries, "the allowlist is empty, so this test would prove nothing"
    return entries


def test_the_seeded_terms_rows_carry_no_owner_review(conn) -> None:
    """The production seed writes drafts. If that changes, it changed for a reason worth seeing."""
    rows = db.q(conn, "SELECT provider_id, owner_review_ref, owner_reviewed_on FROM provider_terms "
                      "WHERE superseded_on IS NULL ORDER BY provider_id")
    assert rows, "no terms rows are seeded at all, so the gate has nothing to refuse"
    reviewed = [row["provider_id"] for row in rows if row["owner_review_ref"]]
    assert reviewed == [], (
        f"these providers carry an owner review reference in a freshly seeded database: {reviewed}; "
        "a review is a record of the owner reading the terms, not something a seed can write")


def test_every_allowlist_entry_is_refused_as_a_draft_and_the_refusal_names_it(conn) -> None:
    for entry in _entries():
        provider = entry["provider"]
        with pytest.raises(terms.TermsRefused) as refused:
            usability.require_usable(conn, provider, on=date.today())
        message = str(refused.value)
        assert provider in message, (
            f"the refusal for {provider} does not name it: {message}")
        assert "is a draft" in message, (
            f"{provider} is refused for a reason other than the missing review, and today the "
            f"review is the only thing missing: {message}")
        assert "a builder reading terms is not the owner reviewing them" in message
