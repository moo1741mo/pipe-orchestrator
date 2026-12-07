"""The adapter package: three implementations behind one contract, and nothing else.

Orchestration imports this package, never a provider module. ``build`` returns an adapter
whose transport is None unless an activation for that exact provider is passed, which is
what makes a dormant provider unable to dial rather than merely unselected.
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


def build(provider_key: str, *, activation: Any = None, transport: Any = None,
          live: bool = False) -> Adapter:
    """The adapter for one provider, with a transport only if it is activated.

    ``activation`` is the object ``pipe.activation`` returns for an allowlist entry that
    validated. It must name this provider; an activation for another provider does not
    authorise this adapter. With no activation the adapter is built with no transport, so
    it refuses to dial. ``transport`` is for the fixture tests; ``live`` asks for a real
    transport, which itself refuses to exist without the activation.
    """
    if provider_key not in IMPLEMENTED:
        raise AdapterError(f"no adapter is implemented for {provider_key!r}; "
                           f"implemented: {implemented()}")
    adapter = IMPLEMENTED[provider_key]()
    if transport is not None:
        adapter.transport = transport
        return adapter
    if activation is None:
        return adapter
    if getattr(activation, "provider", None) != provider_key:
        raise AdapterError(
            f"an activation for {getattr(activation, 'provider', None)!r} does not authorise "
            f"the {provider_key!r} adapter")
    if live:
        adapter.transport = LiveTransport(activation=activation)
    return adapter


__all__ = [
    "Adapter", "AdapterError", "DormantAdapter", "FixtureTransport", "ImpossibleUsage",
    "LiveTransport", "MalformedResponse", "PreparedRequest", "Request", "Response",
    "TransportError", "Usage", "build", "fixture_answers", "implemented",
]
