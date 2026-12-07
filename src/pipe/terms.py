"""The terms gate: a provider may be activated only on a terms record that is present, complete,
fresh and reviewed by the owner (M2 plan section 3, rule 2).

The table in docs/00-m0-decisions/02-provider-terms.md is the record. This module decides whether
a row of it is usable today: a missing row is refused, a draft without the owner's review is
refused, a row older than the freshness window is refused, and a row missing any of the fields the
activation depends on is refused. Nothing here re-reads the terms; it reads the record of the read.
"""
from __future__ import annotations

from datetime import date
from typing import Any

import psycopg

from . import db

FRESHNESS_DAYS = 90

REQUIRED_FIELDS = ("terms_url", "reviewed_on", "reviewed_by", "training_terms", "retention_terms",
                   "quota_terms", "record_path", "record_commit", "record_sha256")


class TermsRefused(RuntimeError):
    """The provider's terms record does not support activating it."""


def current(conn: psycopg.Connection, provider_id: str) -> dict[str, Any] | None:
    return db.q1(
        conn,
        "SELECT * FROM provider_terms WHERE provider_id = %s AND superseded_on IS NULL",
        (provider_id,),
    )


def state(conn: psycopg.Connection, provider_id: str) -> str:
    """``missing``, ``draft`` or ``reviewed``, for a caller that wants to say which."""
    row = current(conn, provider_id)
    if row is None:
        return "missing"
    if not row["owner_review_ref"] or not row["owner_reviewed_on"]:
        return "draft"
    return "reviewed"


def assert_usable(conn: psycopg.Connection, provider_id: str, *, on: date) -> dict[str, Any]:
    row = current(conn, provider_id)
    if row is None:
        raise TermsRefused(
            f"no terms review is recorded for {provider_id!r}; a provider is not activated on "
            "terms nobody wrote down")
    missing = [field for field in REQUIRED_FIELDS if not row[field]]
    if missing:
        raise TermsRefused(
            f"the terms record for {provider_id!r} is incomplete: {', '.join(missing)}")
    if not row["owner_review_ref"] or not row["owner_reviewed_on"]:
        raise TermsRefused(
            f"the terms table for {provider_id!r} is a draft: the owner's review is not recorded, "
            "and a builder reading terms is not the owner reviewing them")
    age = (on - row["reviewed_on"]).days
    if age > FRESHNESS_DAYS:
        raise TermsRefused(
            f"the terms for {provider_id!r} were read {age} days before {on.isoformat()}, outside "
            f"the {FRESHNESS_DAYS}-day window; read them again before activating")
    return row
