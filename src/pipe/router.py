"""Routing: which adapter serves a stage, and under whose authority.

This module is orchestration. It names no provider, imports no provider module, and holds
no URL, key or body shape. It asks the adapter package for an adapter by the key the model
registry gives it, and it refuses to ask at all unless the activation names that same
provider. Empty the adapter registry and this module still imports and still resolves a
route; it simply has no adapter to hand back.
"""
from __future__ import annotations

from typing import Any

from . import adapters


class RoutingRefused(RuntimeError):
    """No adapter may serve this call, and the reason is not "try another provider"."""


def adapter_key(model_row: dict[str, Any]) -> str:
    """The provider key comes from the pinned model's registry row, never from a default."""
    key = str(model_row.get("provider_id") or "").strip()
    if not key:
        raise RoutingRefused("the pinned model has no provider in the registry")
    return key


def adapter_for(model_row: dict[str, Any], activation: Any) -> Any:
    """The adapter for the pinned model's provider, or a refusal.

    There is no fallback here and no scoring: one pin, one model, one provider, and that
    provider must be the activated one. The adapter comes back dormant: selecting a provider is
    not a way to obtain a live adapter, because this function attaches no transport and takes
    none from its caller.
    """
    key = adapter_key(model_row)
    if activation is None:
        raise RoutingRefused(f"no provider is activated, so {key!r} cannot be routed to")
    if getattr(activation, "provider", None) != key:
        raise RoutingRefused(
            f"the pinned model's provider {key!r} is not the activated provider "
            f"{getattr(activation, 'provider', None)!r}")
    return adapters.build(key, activation=activation)
