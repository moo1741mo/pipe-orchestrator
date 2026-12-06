"""Hashing helpers: content hashes, canonical JSON hashes and finding fingerprints."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any


def sha256_text(text: str) -> str:
    """Hash text content, normalising line endings so the same file hashes the same."""
    normalised = text.replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest()


def canonical_hash(obj: Any) -> str:
    """Hash a JSON-able object through a canonical encoding (sorted keys, no spaces)."""
    payload = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


_LINE_SUFFIX = re.compile(r":\d+(?::\d+)?$")
_WHITESPACE = re.compile(r"\s+")


def normalise_location(location: str) -> str:
    """Drop line and column numbers so a finding keeps its fingerprint when code moves."""
    return _LINE_SUFFIX.sub("", location.strip())


def normalise_message(message: str) -> str:
    """Collapse whitespace, lower-case and drop trailing punctuation from a message."""
    text = _WHITESPACE.sub(" ", message.strip().lower())
    return text.rstrip(" .;:")


def finding_fingerprint(rule_id: str, location: str, message: str) -> str:
    """Fingerprint = rule + normalised location + normalised message (plan section 2.6).

    Stable round over round, so the bundle can show which findings are fixed, which
    persist and which are new.
    """
    key = "|".join([rule_id, normalise_location(location), normalise_message(message)])
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]
