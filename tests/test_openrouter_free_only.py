"""The free-only boundary for the OpenRouter route.

Record 14 binds the pipeline to OpenRouter's free endpoints: he asked for the free models and has
refused spending, so a paid id reaching a call is the one way this route could spend his money.
Two things can put a paid id into a call: a model row whose id is not a free endpoint, and a
fallback array naming one. A fallback is used when the pinned endpoint is rate limited, which is
exactly when nobody is watching, so the check has to be structural and it has to cover the
fallbacks, not only the pins.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = json.loads((ROOT / "fixtures" / "registry.json").read_text(encoding="utf-8"))

FREE_SUFFIX = ":free"


def _openrouter_model_ids() -> set[str]:
    return {
        row["id"]
        for row in REGISTRY["models"]
        if row.get("provider_id") == "openrouter"
    }


def test_every_openrouter_model_row_is_a_free_endpoint() -> None:
    rows = [row for row in REGISTRY["models"] if row.get("provider_id") == "openrouter"]
    assert rows, "the OpenRouter route has no model rows; the free-only guard would pass vacuously"
    paid = sorted(row["id"] for row in rows if not row["model_id"].endswith(FREE_SUFFIX))
    assert not paid, f"OpenRouter model rows that are not free endpoints: {paid}"


def test_no_stage_pin_falls_back_to_a_paid_model() -> None:
    openrouter_rows = _openrouter_model_ids()
    offenders: list[str] = []
    for stage, pins in REGISTRY["stage_pins"].items():
        for role, pin in pins.items():
            if pin.get("model_id") not in openrouter_rows:
                continue
            for fallback in pin.get("fallbacks", []):
                row = next((m for m in REGISTRY["models"] if m["id"] == fallback), None)
                assert row is not None, f"{stage}/{role} names fallback {fallback}, which has no model row"
                if not row["model_id"].endswith(FREE_SUFFIX):
                    offenders.append(f"{stage}/{role} -> {fallback} ({row['model_id']})")
    assert not offenders, f"stage pins that fall back to a paid model: {offenders}"


def test_the_pinned_route_is_openrouter() -> None:
    """If a pin drifts back to a paid provider the free-only guard above stops covering it."""
    openrouter_rows = _openrouter_model_ids()
    strays = sorted(
        f"{stage}/{role} -> {pin.get('model_id')}"
        for stage, pins in REGISTRY["stage_pins"].items()
        for role, pin in pins.items()
        if pin.get("model_id") not in openrouter_rows
    )
    assert not strays, f"stage pins that are not on the OpenRouter free route: {strays}"


def test_the_critic_runs_on_a_different_family_from_the_author() -> None:
    """A critic on the author's own family is not a second opinion, and the database refuses it.

    The refusal is a trigger (check_critic_family), so a pin that puts both roles on one family
    fails at review time, after the stage has already been paid for. This catches it at the pin.
    """
    families = {row["id"]: row["family"] for row in REGISTRY["models"]}
    same: list[str] = []
    for stage, pins in REGISTRY["stage_pins"].items():
        author, critic = pins.get("author"), pins.get("critic")
        if not author or not critic:
            continue
        if families.get(author["model_id"]) == families.get(critic["model_id"]):
            same.append(f"{stage}: both on {families.get(author['model_id'])}")
    assert not same, f"stages whose critic shares the author's family: {same}"
