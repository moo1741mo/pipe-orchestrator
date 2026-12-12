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


def test_the_seeded_terms_rows_carry_only_a_review_that_names_its_record(conn) -> None:
    """A review in the seed is a pointer at a record in this tree, or it is not a review.

    The owner delegated approvals to the reviewer on 12 December 2026, so groq and openrouter now
    carry a recorded review and the three local slots carry none. What this refuses is the shape a
    fabricated review takes: a reference to a document that is not in the tree, a date with no
    reference, or a reference with no date. It is the successor to the assertion that the seed
    carries no review at all, which held while no review existed.
    """
    rows = db.q(conn, "SELECT provider_id, owner_review_ref, owner_reviewed_on FROM provider_terms "
                      "WHERE superseded_on IS NULL ORDER BY provider_id")
    assert rows, "no terms rows are seeded at all, so the gate has nothing to refuse"
    reviewed = sorted(row["provider_id"] for row in rows if row["owner_review_ref"])
    assert reviewed == ["groq", "openrouter"], (
        f"the rows carrying a recorded review are {reviewed}, and the review of 12 December 2026 "
        "covers groq and openrouter")
    for row in rows:
        if not row["owner_review_ref"]:
            assert row["owner_reviewed_on"] is None, (
                f"{row['provider_id']} carries a review date with no record behind it")
            continue
        assert row["owner_review_ref"] == "docs/00-m0-decisions/15-terms-review-2026-12-12.md", (
            f"{row['provider_id']} cites {row['owner_review_ref']}, which is not the recorded review")
        assert str(row["owner_reviewed_on"]) == "2026-12-12", row
    local = [row["provider_id"] for row in rows if row["provider_id"].startswith("local-")]
    assert local, "no local provider row is seeded, so the claim below would be vacuous"
    assert not any(row["owner_review_ref"] for row in rows if row["provider_id"] in local), (
        "a local slot carries a review; the local providers are stubs and nothing reviewed them")



def test_a_row_with_no_recorded_review_is_refused_as_a_draft_and_the_refusal_names_it(conn) -> None:
    """The draft branch is still refused, and the refusal still names the provider.

    The rows now carry a review, so this strips the review from the row itself rather than relying
    on the seed to leave it out: the gate's draft refusal has to be provable on a tree where every
    activated provider is reviewed, or the branch would stop being exercised the day the review
    landed.
    """
    for entry in _entries():
        provider = entry["provider"]
        row = db.q1(conn, "SELECT owner_review_ref, owner_reviewed_on FROM provider_terms "
                          "WHERE provider_id = %s AND superseded_on IS NULL", (provider,))
        db.x(conn, "UPDATE provider_terms SET owner_review_ref = NULL, owner_reviewed_on = NULL "
                   "WHERE provider_id = %s AND superseded_on IS NULL", (provider,))
        try:
            with pytest.raises(terms.TermsRefused) as refused:
                usability.require_usable(conn, provider, on=date.today())
        finally:
            db.x(conn, "UPDATE provider_terms SET owner_review_ref = %s, owner_reviewed_on = %s "
                       "WHERE provider_id = %s AND superseded_on IS NULL",
                 (row["owner_review_ref"], row["owner_reviewed_on"], provider))
        message = str(refused.value)
        assert provider in message, f"the refusal for {provider} does not name it: {message}"
        assert "is a draft" in message, (
            f"{provider} is refused for a reason other than the missing review: {message}")
        assert "a builder reading terms is not the owner reviewing them" in message



def test_the_stand_in_cannot_be_reached_from_the_production_path() -> None:
    """The stand-in is a test fixture or it is a defect. Three conditions, asserted here.

    It lives under tests/, it is constructed nowhere but the conftest fixture, and the production
    seed writes only a review the fixture names a record for. If any of these stops holding, a test
    is quietly pretending the owner reviewed something. The third condition used to be "the seed
    carries no review fields at all"; it is now the sharper form, because a review exists and what
    has to be refused is one with no record behind it.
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
    reviewed = [row for row in seed["rows"] if row.get("owner_review_ref")]
    assert reviewed, "no row carries a review, so this proves nothing about one"
    for row in seed["rows"]:
        ref = row.get("owner_review_ref")
        if not ref:
            assert row.get("owner_reviewed_on") is None, (
                f"{row['provider']} carries a review date with no reference to a record")
            continue
        assert (ROOT / str(ref)).is_file(), (
            f"{row['provider']} cites {ref}, which is not in this tree")
        assert str(row.get("owner_reviewed_on") or "") == "2026-12-12", (
            f"{row['provider']} cites a review with no date, or one from before the delegation")


@pytest.mark.no_stand_in_terms
@pytest.mark.no_stand_in_terms
def test_the_production_path_refuses_the_row_the_stand_in_satisfies(conn) -> None:
    """The same provider, the same gate, two states: no recorded review refuses, a review passes."""
    from conftest import seed_stand_in_terms

    provider = _entries()[0]["provider"]
    # The row as the review left it passes, and it is the production row that does it.
    assert usability.require_usable(conn, provider, on=date.today()).provider_id == provider
    reviewed = db.q1(conn, "SELECT owner_review_ref FROM provider_terms "
                           "WHERE provider_id = %s AND superseded_on IS NULL", (provider,))
    assert reviewed["owner_review_ref"] == "docs/00-m0-decisions/15-terms-review-2026-12-12.md", (
        "the row passes on the recorded review, not on the stand-in")
    # Strip the review from the same row and the gate refuses it as a draft: the two states, on the
    # same provider and the same gate, so the passing half cannot be the stand-in in disguise.
    db.x(conn, "UPDATE provider_terms SET owner_review_ref = NULL, owner_reviewed_on = NULL "
               "WHERE provider_id = %s AND superseded_on IS NULL", (provider,))
    with pytest.raises(terms.TermsRefused, match="is a draft"):
        usability.require_usable(conn, provider, on=date.today())
    # And the stand-in still satisfies the gate, which is what it is for: a test that needs a
    # reviewed row without writing one into production data.
    db.x(conn, "UPDATE provider_terms SET superseded_on = %s "
               "WHERE provider_id = %s AND superseded_on IS NULL", (date(2026, 12, 11), provider))
    seed_stand_in_terms(conn, provider)
    assert usability.require_usable(conn, provider, on=date.today()).provider_id == provider
