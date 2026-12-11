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


def test_the_stand_in_cannot_be_reached_from_the_production_path() -> None:
    """The stand-in is a test fixture or it is a defect. Three conditions, asserted here.

    It lives under tests/, it is constructed nowhere but the conftest fixture, and the production
    seed never writes a review. If any of these stops holding, a test is quietly pretending the
    owner reviewed something.
    """
    stand_in = "no owner review has happened for this provider"
    for path in sorted((ROOT / "src").rglob("*.py")):
        assert stand_in not in path.read_text(encoding="utf-8"), (
            f"{path} carries the stand-in review reference, and nothing in src/ may")
    # Assembled rather than written out, so this file does not match its own search.
    marker = "STAND_IN_REVIEW_REF" + ": str = "
    writers = [path.name for path in sorted((ROOT / "tests").rglob("*.py"))
               if marker in path.read_text(encoding="utf-8")]
    assert writers == ["conftest.py"], (
        f"the stand-in reference should be defined by conftest.py alone, and it is defined in "
        f"{writers}")
    seed = json.loads((ROOT / "fixtures" / "provider_terms.json").read_text(encoding="utf-8"))
    review_keys = sorted({key for row in seed["rows"] for key in row
                          if key.startswith("owner_review")})
    assert review_keys == [], (
        f"the seed fixture carries review fields {review_keys}, so a seed could write a review")


@pytest.mark.no_stand_in_terms
def test_the_production_path_refuses_the_row_the_stand_in_satisfies(conn) -> None:
    """The same provider, the same gate, two states: draft refuses, a recorded review passes."""
    from conftest import seed_stand_in_terms

    provider = _entries()[0]["provider"]
    with pytest.raises(terms.TermsRefused, match="is a draft"):
        usability.require_usable(conn, provider, on=date.today())
    # The stand-in writes the review the production seed leaves out, and then the gate passes.
    db.x(conn, "UPDATE provider_terms SET superseded_on = %s "
               "WHERE provider_id = %s AND superseded_on IS NULL", (date(2026, 12, 11), provider))
    seed_stand_in_terms(conn, provider)
    usable = usability.require_usable(conn, provider, on=date.today())
    assert usable.provider_id == provider
