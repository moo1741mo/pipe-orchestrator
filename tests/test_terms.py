"""M2 step 4: the terms table is a record, and activation depends on it being a reviewed one."""
from __future__ import annotations

import hashlib
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest

from pipe import db, terms
from pipe.ids import stable_id

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "00-m0-decisions" / "02-provider-terms.md"
RECORD = "docs/00-m0-decisions/02-provider-terms.md"


def _git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args],
                          capture_output=True, text=True, check=True).stdout


def _head() -> str:
    return _git("rev-parse", "HEAD").strip()


def _record_sha(commit: str, path: str = RECORD) -> str:
    return hashlib.sha256(_git("show", f"{commit}:{path}").encode("utf-8")).hexdigest()


@pytest.fixture(autouse=True)
def _providers(conn):
    for provider_id in ("gemini", "groq", "openrouter"):
        db.x(conn, "INSERT INTO provider (id, name, allowed_data_classes, terms_url, status) "
                   "VALUES (%s, %s, '{synthetic,public}', 'https://example.invalid', 'proposed') "
                   "ON CONFLICT (id) DO NOTHING", (provider_id, provider_id.title()))


def _row(conn, *, provider="groq", reviewed_on="2026-12-07", owner_review_ref=None,
         owner_reviewed_on=None, superseded_on=None, record_commit=None,
         record_sha256=None) -> str:
    row_id = stable_id("terms", provider, reviewed_on, str(superseded_on))
    # The seed writes a current row per provider, and the table allows one. A test that wants its
    # own row supersedes the seeded one first, which is the only change the table permits.
    db.x(conn, "UPDATE provider_terms SET superseded_on = %s "
               "WHERE provider_id = %s AND superseded_on IS NULL", (reviewed_on, provider))
    db.x(conn, """
        INSERT INTO provider_terms (id, provider_id, terms_url, reviewed_on, reviewed_by,
                                    allowed_data_classes, training_terms, retention_terms,
                                    quota_terms, record_path, record_commit, record_sha256,
                                    owner_review_ref, owner_reviewed_on, superseded_on)
        VALUES (%s, %s, 'https://console.groq.com/docs/legal/services-agreement', %s, 'build-side',
                '{synthetic,public}', 'no training on inputs or outputs', 'not retained by default',
                '30 RPM, 1K RPD, 8K TPM for gpt-oss-120b', %s, %s, %s, %s, %s, %s)
        """, (row_id, provider, reviewed_on, RECORD,
              record_commit if record_commit is not None else _head(),
              record_sha256 if record_sha256 is not None else _record_sha(_head()),
              owner_review_ref, owner_reviewed_on, superseded_on))
    return row_id


def test_a_provider_with_no_terms_record_is_refused(conn) -> None:
    with pytest.raises(terms.TermsRefused, match="no terms review is recorded"):
        terms.assert_usable(conn, "gemini", on=date(2026, 12, 7))
    assert terms.state(conn, "gemini") == "missing"


def test_a_current_row_missing_a_review_field_is_refused(conn) -> None:
    """Each review field missing on its own refuses activation, not only the pair together."""
    with_ref = _row(conn, owner_review_ref="telegram 72588415", owner_reviewed_on="2026-12-07")
    assert terms.state(conn, "groq") == "reviewed"
    db.x(conn, "UPDATE provider_terms SET superseded_on = '2026-12-08' WHERE id = %s", (with_ref,))
    # a review reference with no date
    _row(conn, reviewed_on="2026-12-08", owner_review_ref="telegram 72588415",
         owner_reviewed_on=None)
    assert terms.state(conn, "groq") != "reviewed"
    with pytest.raises(terms.TermsRefused):
        terms.assert_usable(conn, "groq", on=date(2026, 12, 8))
    # a date with no review reference
    db.x(conn, "UPDATE provider_terms SET superseded_on = '2026-12-09' WHERE superseded_on IS NULL")
    _row(conn, reviewed_on="2026-12-09", owner_review_ref=None, owner_reviewed_on="2026-12-09")
    assert terms.state(conn, "groq") != "reviewed"
    with pytest.raises(terms.TermsRefused):
        terms.assert_usable(conn, "groq", on=date(2026, 12, 9))


def test_a_drafted_but_unreviewed_terms_table_cannot_be_activated(conn) -> None:
    _row(conn)
    assert terms.state(conn, "groq") == "draft"
    with pytest.raises(terms.TermsRefused, match="is a draft"):
        terms.assert_usable(conn, "groq", on=date(2026, 12, 7))


def test_a_reviewed_record_inside_the_window_is_usable(conn) -> None:
    _row(conn, owner_review_ref="telegram 72123069", owner_reviewed_on="2026-12-07")
    assert terms.state(conn, "groq") == "reviewed"
    row = terms.assert_usable(conn, "groq", on=date(2026, 12, 7))
    assert row["provider_id"] == "groq"
    assert row["owner_review_ref"] == "telegram 72123069"


def test_a_stale_terms_record_is_refused_inside_the_window_rules(conn) -> None:
    old = (date(2026, 12, 7) - timedelta(days=terms.FRESHNESS_DAYS + 1)).isoformat()
    _row(conn, reviewed_on=old, owner_review_ref="telegram 72123069", owner_reviewed_on=old)
    with pytest.raises(terms.TermsRefused, match="outside the 90-day window"):
        terms.assert_usable(conn, "groq", on=date(2026, 12, 7))
    # and a record exactly at the edge still passes
    edge = (date(2026, 12, 7) - timedelta(days=terms.FRESHNESS_DAYS)).isoformat()
    _row(conn, reviewed_on=edge, owner_review_ref="telegram 72123069", owner_reviewed_on=edge,
         provider="openrouter")
    assert terms.assert_usable(conn, "openrouter", on=date(2026, 12, 7))


def test_changing_the_terms_after_review_invalidates_the_approval(conn) -> None:
    """A reviewed row stops being usable the moment a new, unreviewed row replaces it."""
    first = _row(conn, owner_review_ref="telegram 72588415", owner_reviewed_on="2026-12-07")
    assert terms.state(conn, "groq") == "reviewed"
    db.x(conn, "UPDATE provider_terms SET superseded_on = '2026-12-20' WHERE id = %s", (first,))
    _row(conn, reviewed_on="2026-12-20")
    assert terms.state(conn, "groq") == "draft"
    with pytest.raises(terms.TermsRefused, match="is a draft"):
        terms.assert_usable(conn, "groq", on=date(2026, 12, 20))


def test_only_the_current_row_counts(conn) -> None:
    _row(conn, reviewed_on="2026-06-01", superseded_on="2026-07-01")
    assert terms.state(conn, "groq") == "missing"
    with pytest.raises(terms.TermsRefused):
        terms.assert_usable(conn, "groq", on=date(2026, 12, 7))


def test_the_document_records_three_providers_their_dates_and_an_honest_review_record() -> None:
    text = DOC.read_text(encoding="utf-8")
    for url in ("https://ai.google.dev/gemini-api/terms",
                "https://console.groq.com/docs/legal/services-agreement",
                "https://openrouter.ai/terms"):
        assert url in text, url
    assert "2026-12-07" in text
    # the delegation is recorded by message and time, and its wording is marked unverified rather
    # than quoted: a quotation would read as authorization the document does not hold
    assert "72123069" in text
    assert "unverified as a verbatim record" in text
    assert "اختار انت دايما" not in text
    assert "not a review of the three providers' terms" in text
    assert "ماشي" in text and "72588415" in text
    # no invented quota figure for the text models
    assert "Unmeasured, read at step 10" in text
    # and the training position of the free tier is stated as the provider states it
    assert "Do not submit sensitive, confidential, or personal information" in text
    assert "not permitted to use Inputs or Outputs for training" in text


def test_a_review_date_in_the_future_is_malformed_rather_than_fresh(conn) -> None:
    """A date after the day of use is not a fresh read; it is a date that cannot be true yet."""
    _row(conn, reviewed_on="2026-12-20", owner_review_ref="telegram 72123069",
         owner_reviewed_on="2026-12-20")
    with pytest.raises(terms.TermsRefused, match="after 2026-12-11"):
        terms.assert_usable(conn, "groq", on=date(2026, 12, 11))


def test_every_row_superseded_and_nothing_replacing_it_is_refused(conn) -> None:
    _row(conn, reviewed_on="2026-12-07", owner_review_ref="telegram 72123069",
         owner_reviewed_on="2026-12-07", superseded_on="2026-12-09")
    with pytest.raises(terms.TermsRefused, match="nothing replaced it"):
        terms.assert_usable(conn, "groq", on=date(2026, 12, 11))


def test_a_supersede_date_after_the_day_of_use_is_refused(conn) -> None:
    # Dated after the seeded row so this is the newest row the refusal has to describe.
    _row(conn, reviewed_on="2026-12-10", owner_review_ref="telegram 72123069",
         owner_reviewed_on="2026-12-10", superseded_on="2026-12-20")
    with pytest.raises(terms.TermsRefused, match="superseded on 2026-12-20"):
        terms.assert_usable(conn, "groq", on=date(2026, 12, 11))


def test_a_record_that_no_longer_hashes_to_the_row_is_refused_and_names_both(conn) -> None:
    """The row was written against one reading of the record; the record now hashes differently."""
    # The row is written against a hash the record does not have. The table is immutable by
    # trigger, so this is how a wrong binding exists at all: written that way, not edited later.
    _row(conn, reviewed_on="2026-12-09", owner_review_ref="telegram 72123069",
         owner_reviewed_on="2026-12-09", record_sha256="0" * 64)
    with pytest.raises(terms.TermsRefused) as refused:
        terms.assert_usable(conn, "groq", on=date(2026, 12, 11))
    message = str(refused.value)
    assert "0" * 64 in message and _record_sha(_head()) in message, (
        f"the refusal must name the hash it expected and the one it found: {message}")


def test_the_seed_refuses_to_bind_a_row_to_a_record_the_commit_does_not_carry() -> None:
    """The historical fact: a seed cannot cite bytes that are not committed."""
    with pytest.raises(terms.TermsRefused, match="cannot bind"):
        terms.binding("docs/00-m0-decisions/does-not-exist.md")


def test_drift_fires_on_an_edit_made_after_the_row_was_written(tmp_path) -> None:
    """The check that could not fire before: the record on disk is not the record the row names.

    A later commit and an uncommitted edit are the same question to this check, because it hashes
    the file in the tree rather than the blob the row's commit holds. Hashing the committed blob
    compared a fixed value to itself, so it reported no drift no matter what the record said.
    """
    record = tmp_path / "docs" / "terms.md"
    record.parent.mkdir(parents=True)
    record.write_text("the terms as read\n", encoding="utf-8")
    digest = hashlib.sha256(record.read_bytes()).hexdigest()
    row = {"provider_id": "groq", "record_path": "docs/terms.md", "record_sha256": digest}
    assert terms.drift(row, root=tmp_path) is None
    record.write_text("the terms, edited after the row was written\n", encoding="utf-8")
    reason = terms.drift(row, root=tmp_path)
    assert reason is not None and digest in reason, (
        f"the refusal must name the hash the row expects: {reason}")


def test_a_record_that_is_not_in_the_tree_refuses_as_drift_not_as_missing_terms(tmp_path) -> None:
    row = {"provider_id": "groq", "record_path": "docs/absent.md", "record_sha256": "0" * 64}
    reason = terms.drift(row, root=tmp_path)
    assert reason is not None and "not in the tree" in reason


def test_a_row_whose_classes_disagree_with_the_provider_row_is_refused(conn) -> None:
    """The provider row is the boundary; a terms row that widens it is the one that matters."""
    _row(conn, reviewed_on="2026-12-09", owner_review_ref="telegram 72123069",
         owner_reviewed_on="2026-12-09")
    db.x(conn, "UPDATE provider SET allowed_data_classes = '{synthetic}' WHERE id = 'groq'")
    with pytest.raises(terms.TermsRefused) as refused:
        terms.assert_usable(conn, "groq", on=date(2026, 12, 11))
    message = str(refused.value)
    assert "synthetic" in message and "public" in message, (
        f"the refusal must name both sides of the disagreement: {message}")
