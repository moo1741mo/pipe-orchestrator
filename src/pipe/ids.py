"""Deterministic row identifiers.

Every row the orchestrator creates gets an id derived from its natural key, not a
random UUID. Two consequences matter:

* A repeated run over the same inputs produces the same ids, so a paper run over
  the golden project is byte-for-byte reproducible. That is what lets the bundle
  writer be tested against golden files (M1 definition of done).
* An idempotency key collision shows up as a primary-key violation instead of a
  silent duplicate.
"""
from __future__ import annotations

import uuid

_NAMESPACE = uuid.UUID("6f2a1c7e-3b7d-5a1e-9c4f-2d8b6a0e5c31")


def stable_id(*parts: object) -> str:
    """Return a deterministic UUID string for a natural key."""
    key = "|".join(str(p) for p in parts)
    return str(uuid.uuid5(_NAMESPACE, key))
