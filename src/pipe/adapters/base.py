"""The one contract every provider adapter implements (M2 step 2).

Orchestration sees this module and nothing provider-specific. An adapter does three
things and only three: turn a request into the exact bytes it will send, turn a raw
response into a ``Response`` or a refusal, and refuse to dial when its provider is not
activated.

The context pack hash is the sha256 of those exact bytes. It is computed from the body the
transport is handed, not from the request object it was built from, so what the hash covers
is what was sent.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

# Every request this build sends names itself. Cloudflare, in front of api.groq.com among
# others, answers HTTP 403 "error code: 1010" to a request that carries Python's default
# User-Agent, so the wire carries this one instead. A per-adapter extra_headers value wins.
USER_AGENT = "pipe-orchestrator/0.1"


class AdapterError(RuntimeError):
    """Base class: every refusal an adapter makes is one of these."""


class DormantAdapter(AdapterError):
    """The provider is not activated, so this adapter may not open a transport or dial."""


class MalformedResponse(AdapterError):
    """The provider answered with something that is not the response the contract expects."""


class ImpossibleUsage(AdapterError):
    """The provider reported usage that cannot be true; the answer is not trusted."""


class TransportError(AdapterError):
    """The call did not produce a usable HTTP response.

    ``status`` is the HTTP status when there was one. It is what separates a provider that is out
    (5xx) from a call that may have run (no status at all), so it is a field rather than a word in
    the message.
    """

    def __init__(self, message: str, *, status: int | None = None,
                 resets_at: Any = None) -> None:
        super().__init__(message)
        self.status = status
        # a 429 may name when the window resets (Retry-After, or the provider's own header); with
        # none the refusal is a capacity_unknown hold rather than a park at a made-up time
        self.resets_at = resets_at


@dataclass(frozen=True)
class PreparedRequest:
    """The exact request: the URL, the headers and the body bytes that go on the wire."""

    url: str
    headers: dict[str, str]
    body: bytes

    @property
    def context_pack_hash(self) -> str:
        return hashlib.sha256(self.body).hexdigest()

    def body_json(self) -> Any:
        return json.loads(self.body.decode("utf-8"))


@dataclass(frozen=True)
class Usage:
    """Reported usage, in the three states that must stay distinct.

    ``valid`` carries both counts; ``missing`` means the provider said nothing about usage;
    ``impossible`` is never returned, because the adapter refuses the answer instead. The
    counts are ``None`` unless the state is ``valid``, so a missing report can never be read
    as a zero that reconciles.
    """

    status: str
    input_tokens: int | None = None
    output_tokens: int | None = None

    VALID = "valid"
    MISSING = "missing"
    IMPOSSIBLE = "impossible"

    def __post_init__(self) -> None:
        if self.status not in {self.VALID, self.MISSING, self.IMPOSSIBLE}:
            raise ValueError(f"unknown usage status {self.status!r}")
        if self.status == self.VALID and (self.input_tokens is None or self.output_tokens is None):
            raise ValueError("valid usage needs both counts")
        if self.status != self.VALID and (self.input_tokens is not None or self.output_tokens is not None):
            raise ValueError("usage that is not valid cannot carry counts")


@dataclass(frozen=True)
class Response:
    """A parsed answer: the text, the parsed payload, the usage, and what was sent."""

    text: str
    parsed: dict[str, Any] | None
    usage: Usage
    provider_request_id: str | None
    context_pack_hash: str
    raw: str
    finish_reason: str | None = None


def require_object(text: str, *, what: str = "response") -> dict[str, Any]:
    """The parsed JSON object, or a refusal. Text that is not a JSON object is never accepted."""
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise MalformedResponse(f"{what} is not JSON: {exc.msg} at {exc.pos}") from exc
    if not isinstance(value, dict):
        raise MalformedResponse(f"{what} is JSON but not an object")
    return value


def usage_from(
    block: dict[str, Any] | None,
    *,
    input_key: str,
    output_key: str,
    total_key: str | None = None,
) -> Usage:
    """Classify a usage block: absent, impossible, or valid.

    Absent means the provider said nothing. Impossible means it said something that cannot
    be true: a count that is not a whole number, a negative count, or a total that is less
    than its parts.
    """
    if block is None:
        return Usage(status=Usage.MISSING)
    if not isinstance(block, dict):
        raise ImpossibleUsage("the usage block is not an object")
    if input_key not in block or output_key not in block:
        return Usage(status=Usage.MISSING)
    values = []
    for key in (input_key, output_key):
        value = block[key]
        if not isinstance(value, int) or isinstance(value, bool):
            raise ImpossibleUsage(f"usage {key}={value!r} is not a whole number")
        if value < 0:
            raise ImpossibleUsage(f"usage {key}={value} is negative")
        values.append(value)
    if total_key is not None and total_key in block:
        total = block[total_key]
        if not isinstance(total, int) or isinstance(total, bool):
            raise ImpossibleUsage(f"usage {total_key}={total!r} is not a whole number")
        if total < sum(values):
            raise ImpossibleUsage(
                f"usage {total_key}={total} is less than its parts ({sum(values)})")
    return Usage(status=Usage.VALID, input_tokens=values[0], output_tokens=values[1])


@dataclass
class Adapter:
    """Base adapter. Subclasses supply the provider's wire shape and its credentials.

    ``transport`` is None on every adapter ``adapters.build`` returns. It is set in exactly one
    place in the production tree, ``pipe.execution``, and the value set there is a transport that
    demanded an activation and a quota reservation to exist. There is no parameter on this class
    or on any builder that takes a transport or a factory for one.
    """

    provider_key: str = ""
    transport: Any = None

    def prepare(self, request: Request) -> PreparedRequest:  # pragma: no cover - overridden
        raise NotImplementedError

    def parse(self, prepared: PreparedRequest, status: int, raw: str) -> Response:
        raise NotImplementedError

    def call(self, request: Request) -> Response:
        """Send one request, or refuse without dialling.

        The transport is checked before the request is even built, so a dormant adapter does
        not read credentials, does not serialise a prompt, and has nothing to send.
        """
        transport = self.transport
        if transport is None:
            raise DormantAdapter(
                f"{self.provider_key or 'this adapter'} has no transport: it is not activated, "
                "and an adapter that is not activated does not dial")
        prepared = self.prepare(request)
        status, raw = transport.post(prepared)
        return self.parse(prepared, status, raw)


@dataclass(frozen=True)
class Request:
    """What orchestration asks for: a system prompt, the context, and the schema to answer in."""

    model_id: str
    system_prompt: str
    context: str
    response_schema: dict[str, Any]
    max_output_tokens: int = 1024
    temperature: float = 0.0
    schema_name: str = "stage_output"
