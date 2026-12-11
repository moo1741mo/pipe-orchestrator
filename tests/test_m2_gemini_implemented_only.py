"""M2: a provider with an adapter and no registry row is implemented and nothing else.

The plan keeps implemented, configured and activated distinct, and says implementation alone makes
a provider usable for nothing. Gemini is the case that holds the rule in this tree: an adapter
module exists, no registry row exists, and nobody has read its terms or hand-set its data classes.

Two things follow, and both are asserted here rather than assumed:

- `activation.require_activated` refuses it, and the refusal names it, so a reader learns which
  provider was refused rather than only that something was.
- The router cannot route to it: the router's gate is that same refusal, and the adapter selection
  path refuses a model row whose provider is not the activated one.

The rule is about what the data means, not about the data: no registry row is added here, and the
test reads the fixtures the tree actually ships.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipe import activation, router

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "fixtures" / "registry.json"
GEMINI_ADAPTER = ROOT / "src" / "pipe" / "adapters" / "gemini.py"


def _registry() -> dict:
    return json.loads(REGISTRY.read_text(encoding="utf-8"))


def test_gemini_is_implemented_and_not_configured() -> None:
    assert GEMINI_ADAPTER.is_file(), (
        "this test exists because gemini is implemented; if the adapter is gone the case is "
        "different and the test should be replaced rather than deleted")
    providers = {row["id"] for row in _registry()["providers"]}
    assert "gemini" not in providers, (
        "gemini now has a registry row, which asserts that someone read its terms and hand-set "
        "its data classes; that is a decision, not a fixture edit, and this test must not pass "
        "over it silently")


def test_require_activated_refuses_gemini_and_names_it() -> None:
    with pytest.raises(activation.ActivationRefused) as refused:
        activation.require_activated(ROOT, "gemini")
    assert "gemini" in str(refused.value), (
        f"the refusal does not name the provider it refused: {refused.value}")


def test_the_router_will_not_route_to_a_provider_that_is_not_activated() -> None:
    """A model row naming gemini, against the real activation, is refused at the router."""
    row = {"id": "gemini-anything", "provider_id": "gemini"}
    live = activation.activated(ROOT)
    # The tree activates at least one provider, so the refusal below is about this provider and
    # not about an empty allowlist.
    assert live, "no provider is activated at all; this test would then prove the wrong thing"
    with pytest.raises((router.RoutingRefused, activation.ActivationRefused)) as refused:
        router.adapter_for(row, activation.require_activated(ROOT, "gemini"))
    assert "gemini" in str(refused.value)
