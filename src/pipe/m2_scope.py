"""Read the milestone's provider-neutral fixture-only review policy."""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import activation
from .hashing import sha256_text

PATH = 'fixtures/m2_c02_scope.json'


class ScopeError(ValueError):
    """Malformed or missing milestone policy cannot be used as a review scope."""


def load(root: Path, *, commit: str | None = None) -> tuple[dict[str, str], str]:
    try:
        text = activation.record_at(root, commit, PATH) if commit else (root / PATH).read_text(encoding='utf-8')
        data = json.loads(text)
    except (activation.ActivationRefused, OSError, ValueError) as exc:
        raise ScopeError('C02 scope policy is not readable') from exc
    fields = {'provider_id', 'approval_token', 'guard_test', 'first_live_use'}
    if (not isinstance(data, dict) or data.keys() != fields
            or any(not isinstance(v, str) or not v.strip() or v != v.strip() for v in data.values())):
        raise ScopeError('C02 scope policy fields are missing or malformed')
    if (not re.fullmatch(r'[a-z][a-z0-9-]*', data['provider_id'])
            or data['approval_token'] != f"scope:C02-{data['provider_id']}-fixture-only"):
        raise ScopeError('C02 scope approval token does not match the configured provider')
    return {key: str(data[key]) for key in fields}, sha256_text(text)
