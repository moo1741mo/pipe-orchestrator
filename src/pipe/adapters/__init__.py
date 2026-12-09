"""The adapter package: three implementations behind one contract, and nothing else.

Orchestration imports this package, never a provider module. ``build`` returns a dormant
adapter: it never attaches a transport and it takes no transport from its caller. The only
code that gives an adapter a transport is ``pipe.execution``, the single authorized execution
path, and the only transport that reaches a provider is a ``LiveTransport``, which refuses to
exist without a quota reservation. There is therefore no second authorized route into a live
call, and no production-reachable way to hand one in.
"""
from __future__ import annotations

from typing import Any

from .base import (
    Adapter,
    AdapterError,
    DormantAdapter,
    ImpossibleUsage,
    MalformedResponse,
    PreparedRequest,
    Request,
    Response,
    TransportError,
    TruncatedCompletion,
    Usage,
)
from .gemini import GeminiAdapter
from .groq import GroqAdapter
from .openrouter import OpenRouterAdapter
from .transport import FixtureTransport, LiveTransport, fixture_answers

IMPLEMENTED: dict[str, type[Adapter]] = {
    "gemini": GeminiAdapter,
    "groq": GroqAdapter,
    "openrouter": OpenRouterAdapter,
}


def implemented() -> list[str]:
    return sorted(IMPLEMENTED)


def build(provider_key: str, *, activation: Any = None) -> Adapter:
    """The adapter for one provider. The adapter returned is always dormant.

    ``activation`` is the object ``pipe.activation`` returns for an allowlist entry that
    validated, and it must name this provider; an activation for another provider does not
    authorise this adapter. What this function will not do is construct a transport, with or
    without an activation: activation is permission to use a provider, and permission is not a
    reservation. The transport is attached by ``pipe.execution``, after the reservation exists,
    and the transport itself refuses to exist without one.
    """
    if provider_key not in IMPLEMENTED:
        raise AdapterError(f"no adapter is implemented for {provider_key!r}; "
                           f"implemented: {implemented()}")
    adapter = IMPLEMENTED[provider_key]()
    if activation is None:
        return adapter
    if getattr(activation, "provider", None) != provider_key:
        raise AdapterError(
            f"an activation for {getattr(activation, 'provider', None)!r} does not authorise "
            f"the {provider_key!r} adapter")
    return adapter


__all__ = [
    "Adapter", "AdapterError", "DormantAdapter", "FixtureTransport", "ImpossibleUsage",
    "LiveTransport", "MalformedResponse", "PreparedRequest", "Request", "Response",
    "TransportError", "TruncatedCompletion", "Usage", "build", "fixture_answers",
    "implemented",
]
