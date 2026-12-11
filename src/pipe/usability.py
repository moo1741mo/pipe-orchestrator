"""One question, asked at the moment a provider is about to be used: may this call go out?

Two gates answer it and they answer different halves, so they stay separate functions with separate
exception types:

- ``terms`` answers "did a person read the current terms, are they fresh, is the row complete, and
  does the row still match the record it cites". It needs the database.
- ``activation`` answers "did the owner decide this provider may be used, and is the record still
  the record it was". It reads the committed tree and takes no connection.

Neither substitutes for the other: a fresh terms row does not activate anything, and an activation
entry does not make a terms row readable. This module is the one entry point that runs both, in that
order, because the terms answer is about the material that would leave the building and it is the
one a client asks about first.

It is called on every call rather than once per process: a terms reading goes stale on a date, and a
process that cached the answer yesterday would keep dialling on it today.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import psycopg

from . import activation as activation_mod
from . import paths
from . import terms as terms_mod


@dataclass(frozen=True)
class Usable:
    provider_id: str
    terms: dict[str, Any]
    activation: Any


def require_usable(conn: psycopg.Connection, provider_id: str, *, on: date,
                   activation: Any = None, root: Path | None = None) -> Usable:
    """The terms row and the activation, or the refusal of whichever gate refused first.

    ``activation`` is the authority the caller already resolved on this call's path. Passing it
    keeps the question asked once, at the boundary that answers it, rather than twice through two
    lookups; when it is absent this resolves it, for a caller that has no resolved authority yet.
    """
    row = terms_mod.assert_usable(conn, provider_id, on=on, root=root)
    live = (activation if activation is not None
            else activation_mod.require_activated(root or paths.ROOT, provider_id))
    named = getattr(live, "provider", None)
    if named is not None and named != provider_id:
        raise activation_mod.ActivationRefused(
            f"the resolved activation is for {named!r} and this call is for {provider_id!r}")
    return Usable(provider_id=provider_id, terms=row, activation=live)
