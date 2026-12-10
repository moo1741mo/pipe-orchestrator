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
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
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
    """The provider answered with something that is not the response the contract expects.

    It carries the usage the response reported, because an unusable body is still a billed call.
    """

    def __init__(self, message: str, usage: "Usage | None" = None) -> None:
        self.usage = usage
        super().__init__(message)


# The words providers use for "the completion stopped at the budget". A cut answer is not evidence
# about the model's output format: the model was still writing when the budget ran out, so the body
# is a prefix of something that may well have parsed.
TRUNCATION_REASONS = frozenset({"length", "max_tokens", "MAX_TOKENS"})


class TruncatedCompletion(MalformedResponse):
    """The completion was cut at the budget, so its body proves nothing about the format.

    It is a MalformedResponse subclass so that every path already prepared to handle an unusable
    answer still handles this one, and a class of its own so the taxonomy can tell them apart: a
    truncated answer is not repaired, because a repair call would be cut at the same budget.
    """

    def __init__(self, finish_reason: str, usage: "Usage | None" = None) -> None:
        self.finish_reason = finish_reason
        # R9-12: the usage on a cut call is the best measurement of what the stage needed, so the
        # adapters parse it before they raise and the exception carries it rather than dropping it.
        super().__init__(f"the completion stopped at the budget (finish_reason {finish_reason!r})",
                         usage=usage)


def require_complete(finish_reason: Any, *, what: str = "answer",
                     usage: Usage | None = None) -> None:
    """Refuse an answer the provider itself says it stopped writing, keeping the usage it reported."""
    if isinstance(finish_reason, str) and finish_reason in TRUNCATION_REASONS:
        raise TruncatedCompletion(finish_reason, usage=usage)


class ImpossibleUsage(AdapterError):
    """The provider reported usage that cannot be true; the answer is not trusted."""


class TransportError(AdapterError):
    """The call did not produce a usable HTTP response.

    ``status`` is the HTTP status when there was one. It is what separates a provider that is out
    (5xx) from a call that may have run (no status at all), so it is a field rather than a word in
    the message.

    ``retry_after`` is what the provider asked us to wait, in seconds, when its answer carried
    Retry-After. ``provider_code`` is the provider's own error code when the body names one:
    Cloudflare reports a banned browser signature as HTTP 403 with code 1010 in the body, and
    without the code that 403 is indistinguishable from a refused credential. ``ceiling`` is the
    per-request token limit a 413 names. ``phase`` is "connect" only where the failure proves
    nothing was sent (the connection was refused, the name did not resolve), "read" where no answer
    arrived in time, and "unknown" for every other socket error, which stays ambiguous.
    """

    def __init__(self, message: str, *, status: int | None = None,
                 resets_at: Any = None, retry_after: float | None = None,
                 provider_code: Any = None, ceiling: int | None = None,
                 minute_limit: int | None = None, day_limit: int | None = None,
                 phase: str | None = None, service_tier: str | None = None,
                 window_kind: str | None = None, window_limit: int | None = None,
                 window_requested: int | None = None) -> None:
        super().__init__(message)
        self.status = status
        # a 429 may name when the window resets (Retry-After, or the provider's own header); with
        # none the refusal is a capacity_unknown hold rather than a park at a made-up time
        self.resets_at = resets_at
        self.retry_after = retry_after
        self.provider_code = provider_code
        self.ceiling = ceiling
        self.minute_limit = minute_limit
        self.day_limit = day_limit
        self.phase = phase
        # A per-minute window, when the refusal is about one: which window, its budget, the size of
        # the request it refused, and the service tier whose budget it is. The tier is the provider's
        # billing class, not this project's model tier.
        self.service_tier = service_tier
        self.window_kind = window_kind
        self.window_limit = window_limit
        self.window_requested = window_requested


class RedirectRefused(TransportError):
    """The provider answered with a redirect, and this transport is bound to one destination.

    A redirect is a second destination nobody named, so the refusal is not followed. It is a
    TransportError so the routing layer classifies it rather than letting it escape as a traceback,
    and its phase is "read": a 302 is an answer, so the bytes left the process and the first host
    may have read them. That is why the classifier holds it for reconciliation instead of retrying.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message, phase="read")


@dataclass(frozen=True)
class WireAnswer:
    """What came back off the wire: the status, the body text, and the response headers.

    The headers are here because two failure policies are decided by them rather than by the body:
    Retry-After is when a 429's window reopens, and a Cloudflare 1010 is a 403 whose body names the
    code. A transport that dropped them would leave both policies guessing.
    """

    status: int
    raw: str
    headers: dict[str, str] = field(default_factory=dict)

    def header(self, name: str) -> str | None:
        wanted = name.lower()
        for key, value in self.headers.items():
            if key.lower() == wanted:
                return value
        return None


_CODE_KEYS = ("code", "error_code", "type")
_CEILING_KEYS = ("limit", "max_tokens", "max_completion_tokens", "max_output_tokens", "ceiling")


def _first_code(value: Any) -> Any:
    """The first error code inside ``value``: a dict, a list of dicts, or nothing."""
    if isinstance(value, dict):
        for key in _CODE_KEYS:
            if value.get(key) is not None:
                return value[key]
        return None
    if isinstance(value, list):
        for item in value:
            code = _first_code(item)
            if code is not None:
                return code
    return None


def _parse_json_object(raw: str) -> Any:
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return None


# The one body shape that is a code and nothing else: Cloudflare answers a banned browser signature
# on this route with 17 bytes of text/plain, "error code: 1010" and a newline. It is matched against
# the whole body and only under text/plain, so it stays a body-shaped exception to the rule that
# nothing reads a code out of a sentence. Every other body still has to be structured.
_TEXT_PLAIN_CODE = re.compile(r"error code: (\d{3,4})\s*")

# The per-minute ceilings live inside a sentence because the provider puts them there: a 413 says
# "on tokens per minute (TPM): Limit 8000, Requested 10888", a 429 says "on requests per minute
# (RPM): Limit 30, Used 30". The number after "Limit" is the ceiling; the number after "Requested"
# is what grew and is never the ceiling.
_PER_MINUTE_LIMIT = re.compile(r"per minute \([A-Z]+\): Limit (\d+)")

# The same sentence carries the size of the request that was refused and the tier it was served on:
# "service tier `on_demand` on tokens per minute (TPM): Limit 8000, Requested 10888". The number
# after "Limit" is the window's budget and the number after "Requested" is the request, so the two
# can be compared; a 429's "Used" is how much of the window is already spent and is not the request.
_PER_MINUTE_WINDOW = re.compile(
    r"on (tokens|requests) per minute \([A-Z]+\): Limit (\d+)(?:, (?:Requested|Used) (\d+))?")
_SERVICE_TIER = re.compile(r"service tier `([A-Za-z0-9_]+)`")
_WINDOW_KINDS = {"tokens": "tokens_per_minute", "requests": "requests_per_minute"}


def provider_error_code(raw: str, content_type: str | None = None) -> Any:
    """The provider's own error code from its error body, or None.

    Read from the shapes the providers actually send: ``{"error": {"code": ...}}``,
    ``{"error": [{"code": 1010, ...}]}`` and a top-level ``code``. The only non-JSON form is the
    whole-body ``error code: <number>`` that arrives as text/plain, which is checked only when the
    response says it is text/plain.
    """
    if content_type and content_type.split(";")[0].strip().lower() == "text/plain":
        match = _TEXT_PLAIN_CODE.fullmatch(raw.strip())
        if match:
            return int(match.group(1))
    data = _parse_json_object(raw)
    if not isinstance(data, dict):
        return None
    code = _first_code(data.get("error"))
    if code is None:
        code = _first_code(data.get("errors"))
    if code is None:
        code = _first_code(data)
    return code


def _error_message(raw: str) -> str:
    """The provider's own sentence, when its body carries one."""
    data = _parse_json_object(raw)
    if isinstance(data, dict):
        error = data.get("error")
        if isinstance(error, dict) and isinstance(error.get("message"), str):
            return str(error["message"])
    return ""


def per_minute_window(raw: str) -> tuple[str, int, int | None] | None:
    """The per-minute window a refusal names: its kind, its budget, and the size that was refused.

    ``tokens_per_minute`` is a budget of tokens and ``requests_per_minute`` a count of calls; they
    are different windows and the same word "limit" covers both, so the kind travels with the number.
    The third value is the request the provider refused, when the body names one, and it is never
    the budget: a request at or under the budget was refused because the window was already partly
    spent, and a request over the budget cannot be made to fit by any wait.
    """
    match = _PER_MINUTE_WINDOW.search(_error_message(raw))
    if match is None:
        return None
    requested = int(match.group(3)) if match.group(3) is not None else None
    return _WINDOW_KINDS[match.group(1)], int(match.group(2)), requested


def service_tier(raw: str) -> str | None:
    """The service tier the provider says it served the call on, when the body names one.

    ``on_demand`` is the tier the captures name. It is part of a window's key and not a detail of
    the wording: a per-minute budget belongs to a model on a tier, and a refusal on one tier says
    nothing about the budget on another.
    """
    match = _SERVICE_TIER.search(_error_message(raw))
    return match.group(1) if match is not None else None


def minute_request_limit(raw: str) -> int | None:
    """The per-minute ceiling named in an error body, when the body names one.

    This is the number the provider says it applies per minute, taken from the sentence that names
    it. It is deliberately not read from ``x-ratelimit-limit-requests``, which on this route carries
    the per-day budget of 1000 and is wrong for a per-minute policy by a factor of thirty.
    """
    window = per_minute_window(raw)
    return window[1] if window is not None else None


def day_request_limit(header: str | None) -> int | None:
    """The per-day request budget from ``x-ratelimit-limit-requests``.

    The header carries the day's budget, not the minute's: on this route it says 1000 while the
    body says the per-minute ceiling is 30. They are two different windows and both are needed, so
    they are read from where each one actually lives.
    """
    if not header:
        return None
    try:
        return int(header.strip())
    except ValueError:
        return None


def request_ceiling(raw: str) -> int | None:
    """The per-request token ceiling a 413's body names, when it names one as a number.

    Two forms, both observed: a JSON key such as ``limit``, and a number stated as a per-request
    maximum in the body. The tightest stated limit wins, because a request has to fit the smallest
    ceiling the provider states. A 413 that names no number returns None, and nothing is shrunk on a
    guess.

    The per-minute sentence is deliberately not read here. A window's budget is a rate, not a size:
    reading it as a per-request ceiling shrank a request that was never too large and left the thing
    that was full, the window, untouched. A refusal about the window is classified as one, and its
    budget is what a request has to fit.
    """
    found: list[int] = []

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                if key in _CEILING_KEYS and isinstance(item, int) and not isinstance(item, bool):
                    found.append(item)
                else:
                    walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(_parse_json_object(raw))
    return min(found) if found else None


def retry_after_seconds(value: str | None) -> float | None:
    """Retry-After as a number of seconds: delta-seconds, or an HTTP-date."""
    if not value:
        return None
    text = value.strip()
    try:
        return max(float(text), 0.0)
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max((when - datetime.now(timezone.utc)).total_seconds(), 0.0)


def http_error(provider: str, answer: WireAnswer) -> TransportError:
    """Turn a provider's error response into the refusal the policies classify.

    One function, so a 403 carrying Cloudflare's 1010 keeps the code whichever adapter read the
    response, and a 429 carries Retry-After whichever provider sent it.
    """
    content_type = answer.header("content-type")
    code = provider_error_code(answer.raw, content_type)
    suffix = f" [provider code {code}]" if code is not None else ""
    window = per_minute_window(answer.raw)
    return TransportError(f"{provider}: HTTP {answer.status}{suffix}: {answer.raw[:400]}",
                          status=answer.status, provider_code=code,
                          ceiling=request_ceiling(answer.raw),
                          minute_limit=window[1] if window is not None else None,
                          day_limit=day_request_limit(answer.header("x-ratelimit-limit-requests")),
                          retry_after=retry_after_seconds(answer.header("retry-after")),
                          service_tier=service_tier(answer.raw),
                          window_kind=window[0] if window is not None else None,
                          window_limit=window[1] if window is not None else None,
                          window_requested=window[2] if window is not None else None)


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
    # how much of the completion the provider says went to thinking, when it says so at all: a
    # detail of the output count, never a fourth budget, so it can never exceed it
    reasoning_tokens: int | None = None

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
        if self.reasoning_tokens is not None:
            if self.status != self.VALID:
                raise ValueError("usage that is not valid cannot carry a reasoning count")
            if self.reasoning_tokens < 0:
                raise ValueError("reasoning tokens cannot be negative")
            if self.output_tokens is not None and self.reasoning_tokens > self.output_tokens:
                raise ValueError(
                    f"reasoning tokens ({self.reasoning_tokens}) cannot exceed the completion they "
                    f"are part of ({self.output_tokens})")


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


def reasoning_tokens_from(block: dict[str, Any] | None, *, details_key: str,
                          reasoning_key: str) -> int | None:
    """The reasoning tokens a provider reports, or None when it does not report any.

    Absent is not zero: a provider that says nothing about thinking leaves the field unknown, and a
    call that records a zero there would claim a measurement nobody made.
    """
    if not isinstance(block, dict):
        return None
    details = block.get(details_key)
    if not isinstance(details, dict):
        return None
    value = details.get(reasoning_key)
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool):
        raise ImpossibleUsage(f"usage {reasoning_key}={value!r} is not a whole number")
    if value < 0:
        raise ImpossibleUsage(f"usage {reasoning_key}={value} is negative")
    return value


@dataclass
class Adapter:
    """Base adapter. Subclasses supply the provider's wire shape and its credentials.

    ``transport`` is None on every adapter ``adapters.build`` returns. It is set in exactly one
    place in the production tree, ``pipe.execution``, and the value set there is a transport that
    demanded an activation and a quota reservation to exist. There is no parameter on this class
    or on any builder that takes a transport or a factory for one.

    An adapter may not reach a provider by spawning a process. A spawned worker is a way around
    the transport boundary, and that boundary is where activation and quota live: the transport is
    the only object that demands both before it can exist, so an adapter that can spend money has
    to be dialled through it. ``pipe.adapters.browser`` spawns a worker, and that is allowed only
    because that worker cannot spend - no API key, no metered call, nothing to bill. Any adapter
    added later that could spend must not take that shape, however convenient it looks.
    """

    provider_key: str = ""
    transport: Any = None

    def prepare(self, request: Request) -> PreparedRequest:  # pragma: no cover - overridden
        raise NotImplementedError

    def parse(self, prepared: PreparedRequest, answer: WireAnswer) -> Response:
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
        return self.parse(prepared, transport.post(prepared))


@dataclass(frozen=True)
class Request:
    """What orchestration asks for: a system prompt, the context, and the schema to answer in."""

    model_id: str
    system_prompt: str
    context: str
    response_schema: dict[str, Any]
    max_output_tokens: int = 1024
    temperature: float = 0.0
    reasoning_effort: str | None = None
    schema_name: str = "stage_output"
