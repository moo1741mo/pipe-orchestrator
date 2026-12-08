"""Provider eligibility at the attempt boundary (M2 step 9).

Registry presence is not activation, and configured is not eligible. This module is the one place
that answers "may an attempt name this provider at all", and it is called where an attempt is
completed, not where a route is chosen: a router bug, another caller or a future fallback must
not be able to produce a valid attempt that says a dormant provider served it.

The router keeps its own check. It is no longer the guarantee, because a guarantee that lives in
candidate selection disappears the moment something else selects candidates.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import psycopg

from . import activation as activation_mod
from . import db, paths


class ProviderNotEligible(RuntimeError):
    """This provider may not be named by an attempt that served a call."""


def _default_resolver(provider_id: str) -> Any:
    return activation_mod.require_activated(paths.ROOT, provider_id)


def require_eligible(conn: psycopg.Connection, provider_id: str, *,
                     resolver: Callable[[str], Any] | None = None) -> Any:
    """The activation for this provider, or a refusal that says which check failed.

    ``resolver`` exists so a test can substitute an authorization fixture. Nothing in production
    passes one, so the committed allowlist and the owner's record remain the only authority.
    """
    if not str(provider_id or "").strip():
        raise ProviderNotEligible("an attempt that served a call must name the provider that served it")
    row = db.q1(conn, "SELECT id FROM provider WHERE id = %s", (provider_id,))
    if row is None:
        raise ProviderNotEligible(
            f"provider {provider_id!r} has no registry row, so no attempt may name it as serving")
    try:
        return (resolver or _default_resolver)(provider_id)
    except activation_mod.ActivationRefused as refusal:
        raise ProviderNotEligible(
            f"provider {provider_id!r} is in the registry but is not activated: {refusal}") from None
