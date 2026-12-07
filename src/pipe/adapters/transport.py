"""Transports: where an adapter's bytes actually go.

There are two, and the difference is the point. ``FixtureTransport`` replays recorded
responses and is the only transport the test suite uses. ``LiveTransport`` opens a real
HTTP call, and it cannot be constructed without the activation that authorises it: with no
activation there is no transport object, so a dormant adapter has nothing to dial.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from .base import DormantAdapter, PreparedRequest, TransportError


@dataclass
class FixtureTransport:
    """Replay one recorded answer per URL prefix. No sockets, no keys, no network."""

    responses: dict[str, tuple[int, str]] = field(default_factory=dict)
    calls: list[PreparedRequest] = field(default_factory=list)

    def post(self, prepared: PreparedRequest) -> tuple[int, str]:
        self.calls.append(prepared)
        for prefix, answer in self.responses.items():
            if prepared.url.startswith(prefix):
                return answer
        raise TransportError(f"no recorded response for {prepared.url}")


@dataclass
class LiveTransport:
    """A real HTTP call, constructible only with an activation for its own provider.

    The activation is the object ``pipe.activation`` returns after it has proved the
    committed allowlist entry and the owner's record. Passing anything else, or nothing,
    raises: this class is not a place where an unactivated provider can quietly dial.
    """

    activation: Any = None
    timeout_seconds: float = 30.0

    def __post_init__(self) -> None:
        if self.activation is None or not getattr(self.activation, "commit", None):
            raise DormantAdapter(
                "a live transport needs an activation proved against the committed allowlist; "
                "none was given, so this provider stays dormant")
        self.provider_key = getattr(self.activation, "provider", "")

    def post(self, prepared: PreparedRequest) -> tuple[int, str]:
        request = urllib.request.Request(
            prepared.url, data=prepared.body, headers=prepared.headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as answer:
                return answer.status, answer.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode("utf-8", "replace")
        except urllib.error.URLError as error:
            raise TransportError(f"the call did not reach {prepared.url}: {error.reason}") from error


def fixture_answers(path: str) -> dict[str, tuple[int, str]]:
    """Load a recorded pair file: ``{"answers": {"<url prefix>": {"status": 200, "body": ...}}}``."""
    with open(path, encoding="utf-8") as handle:
        data = json.loads(handle.read())
    answers: dict[str, tuple[int, str]] = {}
    for prefix, answer in data["answers"].items():
        body = answer["body"]
        text = body if isinstance(body, str) else json.dumps(body)
        answers[prefix] = (int(answer["status"]), text)
    return answers
