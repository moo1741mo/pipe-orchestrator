"""The terms gate: a provider may be activated only on a terms record that is present, complete,
fresh and reviewed by the owner (M2 plan section 3, rule 2).

The table in docs/00-m0-decisions/02-provider-terms.md is the record. This module decides whether
a row of it is usable today: a missing row is refused, a draft without the owner's review is
refused, a row older than the freshness window is refused, and a row missing any of the fields the
activation depends on is refused. Nothing here re-reads the terms; it reads the record of the read.
"""
from __future__ import annotations

import hashlib
import subprocess
from datetime import date
from typing import Any

import psycopg

from . import db, paths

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


def latest(conn: psycopg.Connection, provider_id: str) -> dict[str, Any] | None:
    """The newest row for a provider, superseded or not, for a caller that has to say which."""
    return db.q1(
        conn,
        "SELECT * FROM provider_terms WHERE provider_id = %s "
        "ORDER BY reviewed_on DESC, id DESC LIMIT 1",
        (provider_id,),
    )


def _record_at(root: Any, commit: str, path: str) -> str | None:
    """The record's bytes as committed, or None when that commit does not carry the path."""
    result = subprocess.run(
        ["git", "-C", str(root), "show", f"{commit}:{path}"],
        capture_output=True, text=True)
    if result.returncode != 0:
        return None
    return result.stdout


def binding(path: str, root: Any = None) -> tuple[str, str]:
    """(commit, sha256) for a committed record, so a seeded row is bound to what it cites."""
    root = root or paths.ROOT
    commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                            capture_output=True, text=True, check=True).stdout.strip()
    text = _record_at(root, commit, path)
    if text is None:
        raise TermsRefused(f"the seed cannot bind {path!r}: commit {commit[:12]} does not carry it")
    return commit, hashlib.sha256(text.encode("utf-8")).hexdigest()


def drift(row: dict[str, Any], root: Any = None) -> str | None:
    """A reason when the record no longer matches the row's binding, or None when it does.

    Two questions, both answered from the committed tree rather than from the working copy: does the
    record at the row's commit hash to the row's sha256, and is that the commit the row names. A
    record edited after the row was written breaks this loudly instead of quietly widening it.
    """
    root = root or paths.ROOT
    text = _record_at(root, row["record_commit"], row["record_path"])
    if text is None:
        return (f"the terms row for {row['provider_id']!r} names {row['record_path']} in commit "
                f"{row['record_commit'][:12]}, and that commit does not carry it")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if digest != row["record_sha256"]:
        return (f"the terms row for {row['provider_id']!r} expects {row['record_path']} to hash to "
                f"{row['record_sha256']}, and at commit {row['record_commit'][:12]} it hashes to "
                f"{digest}; the record changed after the row was written")
    return None


def _classes(value: Any) -> list[str]:
    """A data-class list, whether psycopg handed back a list or a Postgres array literal."""
    if isinstance(value, str):
        return sorted(part for part in value.strip("{}").split(",") if part)
    return sorted(value)


def class_mismatch(conn: psycopg.Connection, provider_id: str,
                   row: dict[str, Any]) -> str | None:
    """A reason when the terms row and the provider row disagree about the data classes."""
    provider = db.q1(conn, "SELECT allowed_data_classes FROM provider WHERE id = %s",
                     (provider_id,))
    if provider is None:
        return (f"there is no provider row for {provider_id!r}, so nothing names the data classes "
                "the boundary would allow")
    terms_classes = _classes(row["allowed_data_classes"])
    provider_classes = _classes(provider["allowed_data_classes"])
    if terms_classes != provider_classes:
        return (f"the terms row for {provider_id!r} allows {terms_classes} and the provider row "
                f"allows {provider_classes}; the provider row is the boundary, so the two must agree")
    return None


def assert_usable(conn: psycopg.Connection, provider_id: str, *, on: date,
                  root: Any = None) -> dict[str, Any]:
    """The row that makes this provider usable on ``on``, or a refusal saying which way it fails.

    The refusals are distinct because the remedies are: a missing row is somebody writing one, an
    incomplete row is somebody finishing it, a draft is the owner reviewing it, a stale or future
    date is somebody reading the terms again, a superseded row is a replacement, drift is the record
    and the row disagreeing, and a class mismatch is the two rows disagreeing about the boundary.
    """
    row = current(conn, provider_id)
    if row is None:
        newest = latest(conn, provider_id)
        if newest is None:
            raise TermsRefused(
                f"no terms review is recorded for {provider_id!r}; a provider is not activated on "
                "terms nobody wrote down")
        if newest["superseded_on"] is not None:
            if newest["superseded_on"] > on:
                raise TermsRefused(
                    f"the terms row for {provider_id!r} is superseded on "
                    f"{newest['superseded_on'].isoformat()}, which is after {on.isoformat()}")
            raise TermsRefused(
                f"every terms row for {provider_id!r} is superseded, most recently on "
                f"{newest['superseded_on'].isoformat()}, and nothing replaced it")
        raise TermsRefused(
            f"the terms row for {provider_id!r} is not current and no replacement names why")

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
    if age < 0:
        raise TermsRefused(
            f"the terms for {provider_id!r} are recorded as read on {row['reviewed_on'].isoformat()}"
            f", which is after {on.isoformat()}; a date in the future is malformed, not fresh")

    reason = drift(row, root)
    if reason:
        raise TermsRefused(reason)
    reason = class_mismatch(conn, provider_id, row)
    if reason:
        raise TermsRefused(reason)
    return row
