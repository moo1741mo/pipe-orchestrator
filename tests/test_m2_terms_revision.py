"""Step 4: the terms record carries the read that was actually done, and one setting stays off.

The record in docs/00-m0-decisions/02-provider-terms.md is what a client is shown when they ask
what happens to their prompts. Two things about it are held here, and one about the code:

- The revision of 11 December 2026 is present, with the training and retention sentences quoted
  from the providers' own pages, the URLs, and the date.
- OpenRouter's prompt-logging licence (terms section 6.2) is stated with the requirement that the
  setting stays off, because opting in grants a perpetual licence over the content.
- Nothing in the tree turns prompt logging on. It is an account setting, so the honest control is
  that no code asks for it, and this test fails if any does.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "docs" / "00-m0-decisions" / "02-provider-terms.md"
REGISTRY = ROOT / "fixtures" / "registry.json"

# Literals a request or a client would have to carry to switch prompt logging or training on.
# They are matched as they would appear in code, not as prose in a document.
FORBIDDEN_LITERALS = ("prompt_logging", "prompt-logging", "log_prompts", "log-prompt",
                      "train_on", "enable_training", "training_data")


def _record() -> str:
    return RECORD.read_text(encoding="utf-8")


def test_the_record_carries_the_read_of_11_december_2026() -> None:
    text = _record()
    assert "11 December 2026" in text, "the revision is not dated, so nobody can tell when it was read"
    for url in ("https://console.groq.com/docs/legal/services-agreement",
                "https://console.groq.com/docs/your-data",
                "https://openrouter.ai/terms"):
        assert url in text, f"the revision does not name the page it read: {url}"
    # Groq's training clause, quoted as the agreement states it.
    assert "is not permitted to use Inputs or Outputs for training or fine-tuning" in text
    # OpenRouter's per-model training position, quoted.
    assert "OpenRouter has opted out of model training with the Models it uses" in text
    # The retention sentence the data page states, which the earlier table did not carry.
    assert "does not retain customer data for inference requests" in text


def test_the_record_says_the_prompt_logging_setting_must_stay_off() -> None:
    text = _record()
    assert "The setting must stay off for this project" in text, (
        "the record no longer states that prompt logging must stay off, and section 6.2 of "
        "OpenRouter's terms grants a perpetual licence over anything logged")
    assert "perpetual, irrevocable" in text, (
        "the licence the opt-in grants is not quoted, so the requirement reads as a preference")


def test_nothing_in_the_tree_turns_prompt_logging_on() -> None:
    offenders: dict[str, list[str]] = {}
    for path in sorted((ROOT / "src" / "pipe").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        found = [literal for literal in FORBIDDEN_LITERALS if literal in text]
        if found:
            offenders[str(path.relative_to(ROOT))] = found
    assert not offenders, (
        "these modules carry a literal that switches prompt logging or training on, and neither "
        f"may ever be on for this project: {offenders}")


def test_the_two_activated_providers_stay_synthetic_and_public() -> None:
    """The data classes are the part of the record a client relies on; drift here fails loudly."""
    data = json.loads(REGISTRY.read_text(encoding="utf-8"))
    classes = {row["id"]: sorted(row["allowed_data_classes"]) for row in data["providers"]}
    for provider in ("groq", "openrouter"):
        assert classes.get(provider) == ["public", "synthetic"], (
            f"{provider} no longer carries exactly synthetic and public: {classes.get(provider)}")
