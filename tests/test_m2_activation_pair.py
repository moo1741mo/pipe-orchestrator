"""Two activations, and the rules that only make sense once there are two.

The allowlist holds groq (record 11) and openrouter (record 14). Both are the owner's recorded
decisions, and the stage pins name openrouter for every stage, so groq's models are activated and
unpinned. Three properties follow, and none of them can be held by a tree with a single entry:

- The router never treats a second activated provider as a candidate. A model row naming groq,
  routed with the openrouter activation, is refused and the refusal names both, because "another
  provider is activated" is not "this call may go there".
- A pin naming a provider that is dormant refuses. Gemini is the dormant provider in this tree:
  implemented, no registry row, not activated.
- Deactivation is visible. Every stage pin's provider must be activated, checked pin by pin, so a
  quiet removal from the allowlist fails a test that names the pin and the provider it lost.
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from pipe import activation, pins, router

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "fixtures" / "registry.json"


def _activation_for(provider: str) -> SimpleNamespace:
    return SimpleNamespace(provider=provider)


def _registry() -> dict:
    return json.loads(REGISTRY.read_text(encoding="utf-8"))


def _pinned_providers() -> list[tuple[str, str, str]]:
    """(stage, role, provider) for every seeded pin, provider taken from the model's row."""
    data = _registry()
    model_provider = {row["id"]: row["provider_id"] for row in data["models"]}
    out = []
    for stage, roles in data["stage_pins"].items():
        for role, pin in roles.items():
            out.append((stage, role, model_provider[pin["model_id"]]))
    return out


def test_the_allowlist_holds_both_of_the_owners_recorded_activations() -> None:
    """The state this file exists for, asserted rather than assumed."""
    live = activation.activated(ROOT)
    assert set(live) >= {"groq", "openrouter"}, (
        f"the allowlist no longer holds both recorded activations: {sorted(live)}")


def test_the_router_does_not_treat_the_second_activated_provider_as_a_candidate() -> None:
    live = activation.activated(ROOT)
    assert "groq" in live and "openrouter" in live, (
        "this test needs two activations; with one it would prove something weaker")
    with pytest.raises(router.RoutingRefused) as refused:
        router.adapter_for({"id": "groq-gpt-oss-120b", "provider_id": "groq"},
                           _activation_for("openrouter"))
    message = str(refused.value)
    assert "groq" in message and "openrouter" in message, (
        f"the refusal must name the provider asked for and the activated one: {message}")


def test_a_pin_naming_a_dormant_provider_refuses(conn, project) -> None:
    with pytest.raises(pins.PinRefused):
        pins.assert_runnable(conn, stage_key="requirements", role="author",
                             activation=_activation_for("gemini"), project=project)


def test_every_stage_pins_a_provider_that_is_activated() -> None:
    """A quiet removal from the allowlist fails here, naming the pin and what it lost."""
    live = activation.activated(ROOT)
    missing = [(stage, role, provider)
               for stage, role, provider in _pinned_providers() if provider not in live]
    assert not missing, (
        "these stage pins name a provider that is not activated any more, so the stage could not "
        f"run: {missing}")


def test_that_check_bites_when_the_allowlist_loses_an_entry(monkeypatch) -> None:
    """With the allowlist emptied, the same check reports every pin as unrunnable."""
    monkeypatch.setattr(activation, "activated", lambda root: {})
    live = activation.activated(ROOT)
    missing = [(stage, role, provider)
               for stage, role, provider in _pinned_providers() if provider not in live]
    assert missing, "the check passed with nothing activated, so it is not reading the allowlist"
    assert {provider for _, _, provider in missing} == {
        provider for _, _, provider in _pinned_providers()}
