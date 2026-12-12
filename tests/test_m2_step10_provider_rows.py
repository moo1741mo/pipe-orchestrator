"""M2 step 10: switching between supported providers is a row change, shown as data.

ck66's fourth correction, in its own words: the canary "adds a provider key to
adapters.IMPLEMENTED by mutating a production object inside the test process ... it does not
demonstrate that a provider can be switched by changing registry and activation data alone", and
"that test cannot be presented as proof of the row property".

So this file shows the row property the way the ruling asks for it:

* two providers that this build already supports, gemini and groq, both shipped in the adapter
  package before this test existed;
* each configured only through data: a provider row, a model registry row, a stage pin, and an
  allowlist entry committed in a throwaway repository, with the decision record it quotes;
* no mutation of adapters.IMPLEMENTED, no substitution of adapters.build or router.adapter_for,
  no change to the execution path;
* a full authorized call for each, through the same guarded path, with its own accounting.

Two substitutions remain, and they are named because the reviewer will ask: the wire (a
FixtureTransport answers instead of a socket, because the alternative is a real provider call),
and the authority resolver (routed_call.authorization_for is replaced by one that reads the
throwaway repository, because this tree's committed allowlist is empty and must stay empty until
the owner activates a provider). Neither touches provider registration, which is the thing the row
property is about.

The second claim is kept separate rather than riding on this one: adding a provider this build
does not support needs a new adapter module and a new entry in adapters.IMPLEMENTED, and that is a
test of its own below, which says so.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from pipe import activation, adapters, db, execution, projects
from pipe.adapters import FixtureTransport, GeminiAdapter, GroqAdapter
from pipe.ids import stable_id

ROOT = Path(__file__).resolve().parents[1]
PROMPT = "ROLE\nYou are a stage author. Answer only in the given schema.\n"
QUOTE = "I authorise the pipeline to use this provider for synthetic work"

GROQ_ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"
GEMINI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models"
GROQ_ANSWER = {
    "id": "chatcmpl-rows-groq",
    "choices": [{"message": {"content": "{\"summary\": \"groq\"}"}, "finish_reason": "stop"}],
    "usage": {"prompt_tokens": 13, "completion_tokens": 5, "total_tokens": 18},
}
GEMINI_ANSWER = {
    "candidates": [{"content": {"parts": [{"text": "{\"summary\": \"gemini\"}"}]},
                    "finishReason": "STOP"}],
    "usageMetadata": {"promptTokenCount": 11, "candidatesTokenCount": 7, "totalTokenCount": 18},
    "responseId": "rows-gemini",
}

PROVIDERS = {
    "groq": {"model_row": "groq-free-v1", "family": "openai-shape", "adapter": GroqAdapter,
             "endpoint": GROQ_ENDPOINT, "answer": GROQ_ANSWER, "tokens": (13, 5)},
    "gemini": {"model_row": "gemini-free-v1", "family": "gemini", "adapter": GeminiAdapter,
               "endpoint": GEMINI_ENDPOINT, "answer": GEMINI_ANSWER, "tokens": (11, 7)},
}


# --- the activation, as data, in a repository of its own --------------------

def _git(root: Path, *args: str) -> None:
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def _activated_root(tmp_path: Path, providers: tuple[str, ...]) -> Path:
    """One commit holding one allowlist entry per provider and the record each one quotes."""
    root = tmp_path / "row-property-repo"
    (root / "fixtures").mkdir(parents=True)
    (root / "docs").mkdir()
    entries = []
    for provider in providers:
        record = root / "docs" / f"decision-{provider}.md"
        record.write_text(f"# owner decision\n\n{QUOTE}\n", encoding="utf-8")
        entries.append({
            "provider": provider,
            "activated_on": "2026-12-08",
            "record_path": f"docs/decision-{provider}.md",
            "record_sha256": hashlib.sha256(record.read_text(encoding="utf-8").encode()).hexdigest(),
            "decision_quote": QUOTE,
        })
    (root / "fixtures" / "provider_activation.json").write_text(
        json.dumps({"entries": entries}, indent=2), encoding="utf-8")
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "row-property@example.invalid")
    _git(root, "config", "user.name", "row property")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "activate two providers")
    return root


def _resolver(root: Path):
    """The authority resolver, reading the throwaway repository. The only authority substitution."""
    def resolve(provider_id: str):
        try:
            return activation.require_activated(root, provider_id)
        except activation.ActivationRefused:
            return None
    return resolve


# --- the rows ---------------------------------------------------------------

def _provider_rows(conn, provider: str) -> None:
    from conftest import seed_stand_in_terms

    spec = PROVIDERS[provider]
    db.x(conn, "INSERT INTO provider (id, name, allowed_data_classes, terms_url, status) "
               "VALUES (%s, %s, '{synthetic,public}', 'https://example.invalid', 'active') "
               "ON CONFLICT (id) DO UPDATE SET status = 'active'",
         (provider, provider))
    # The use-time gate reads a reviewed terms row, and this file builds its database from nothing.
    # The row is the test-only stand-in: its review reference says in words that no owner reviewed
    # anything, and it is never reachable from the production seed.
    seed_stand_in_terms(conn, provider, terms_url="https://example.invalid",
                        allowed_data_classes=("synthetic", "public"))
    db.x(conn, "INSERT INTO model_registry (id, tier, provider_id, model_id, family, context_tokens, "
               "supports_json_schema, capabilities, enabled, checked_on, terms_reference, "
               "terms_source, terms_checked_on) VALUES "
               "(%s, 'T1', %s, %s, %s, 32000, true, '{json_schema}', true, '2026-12-08', "
               "'the clause as this test read it', 'https://example.invalid/model-terms', CURRENT_DATE) "
               "ON CONFLICT (id) DO NOTHING",
         (spec["model_row"], provider, spec["model_row"], spec["family"]))
    db.x(conn, "UPDATE stage_model_pin SET primary_model_id = %s, pinned_on = '2026-12-08', "
               "record_path = 'docs/00-m0-decisions/02-provider-terms.md', "
               " basis = 'this test moves the pin to ' || %s || ' on the same provider, as a model change' "
               "WHERE stage_key = 'requirements' AND role = 'author'",
         (spec["model_row"], spec["model_row"]))


def _attempt(conn, project, provider: str) -> dict:
    stage = projects.stage_row(conn, project["id"], "requirements")
    db.x(conn, "UPDATE stage SET state = 'authoring' WHERE id = %s", (stage["id"],))
    attempt_id = stable_id("attempt", project["id"], f"row-property-{provider}",
                           str(datetime.now()))
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES (%s, %s, 1, 0, 'author', 'T1', %s, %s, 'p', 'i', %s, 'parked')
        """, (attempt_id, stage["id"], provider, PROVIDERS[provider]["model_row"], attempt_id))
    return db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))


def _run(conn, project, provider: str, root: Path, monkeypatch) -> dict:
    """One full authorized call for one provider, with only the wire and the resolver replaced."""
    _provider_rows(conn, provider)
    spec = PROVIDERS[provider]
    wire = FixtureTransport({spec["endpoint"]: (200, json.dumps(spec["answer"]))})
    seen: list[dict] = []

    def transport(*, activation=None, reservation=None, endpoint=None, credential_env=None,
                  data_class="", timeout_seconds: float = 30.0):
        seen.append({"activation": activation, "reservation": reservation})
        return wire

    resolver = _resolver(root)
    monkeypatch.setattr("pipe.routed_call.authorization_for", resolver)
    monkeypatch.setattr("pipe.execution.LiveTransport", transport)
    attempt = _attempt(conn, project, provider)
    outcome = execution.run(conn, attempt=attempt, stage_key="requirements", role="author",
                            project=project, prompt_text=PROMPT)
    return {"outcome": outcome, "wire": wire, "seen": seen, "attempt": attempt, "spec": spec}


# --- the row property -------------------------------------------------------

@pytest.fixture
def both(conn, project, tmp_path, monkeypatch):
    """Run the same guarded path twice, once per supported provider, changing only rows."""
    root = _activated_root(tmp_path, ("groq", "gemini"))
    before = (id(adapters.IMPLEMENTED), dict(adapters.IMPLEMENTED))
    built = {provider: _run(conn, project, provider, root, monkeypatch) for provider in PROVIDERS}
    after = (id(adapters.IMPLEMENTED), dict(adapters.IMPLEMENTED))
    return {"runs": built, "before": before, "after": after}


@pytest.mark.parametrize("provider", sorted(PROVIDERS))
def test_a_supported_provider_serves_a_full_authorized_call_from_rows_alone(
        both, conn, provider: str) -> None:
    run = both["runs"][provider]
    spec = run["spec"]
    outcome = run["outcome"]
    assert outcome["decision"]["decision"] == "allowed"
    assert outcome["serving_provider_id"] == provider
    assert isinstance(outcome["adapter"], spec["adapter"]), (
        "the router built the adapter the registry row names, with the real adapters.build")
    assert (outcome["tokens_in"], outcome["tokens_out"]) == spec["tokens"]
    assert len(run["wire"].calls) == 1, "one call, and it went to one provider"
    assert run["wire"].calls[0].url.startswith(spec["endpoint"])
    assert len(run["seen"]) == 1
    reservation = run["seen"][0]["reservation"]
    assert reservation.provider_id == provider, "the reservation is bound to the provider it spends"
    assert reservation.model_id == spec["model_row"]
    assert run["seen"][0]["activation"].provider == provider, (
        "the transport was built with the activation for this provider, not another one")
    state = db.q(conn, "SELECT * FROM quota_state WHERE provider_id = %s", (provider,))
    assert state and all(row["reserved"] == 0 for row in state), "and it was settled like any other"


def test_the_two_providers_were_configured_without_touching_a_production_object(both) -> None:
    """No mutation of adapters.IMPLEMENTED, and the shipped registry is the shipped registry."""
    before_id, before_map = both["before"]
    after_id, after_map = both["after"]
    assert before_id == after_id, "the implemented map was replaced rather than read"
    assert before_map == after_map, "the implemented map was mutated"
    assert set(after_map) == {"gemini", "groq", "openrouter"}
    assert adapters.build.__module__ == "pipe.adapters", (
        "the test ran through the real builder, not a substituted one")
    from pipe import router
    assert router.adapter_for.__module__ == "pipe.router"


def test_the_two_runs_differ_only_by_the_rows_that_named_them(both) -> None:
    """Same code path, two providers: the difference is data, which is the row property."""
    groq, gemini = both["runs"]["groq"], both["runs"]["gemini"]
    assert type(groq["outcome"]["adapter"]) is not type(gemini["outcome"]["adapter"])
    assert groq["outcome"]["serving_provider_id"] != gemini["outcome"]["serving_provider_id"]
    assert groq["wire"].calls[0].url != gemini["wire"].calls[0].url
    for run in (groq, gemini):
        assert run["outcome"]["decision"]["decision"] == "allowed"
        assert run["outcome"]["serving_transport"] == "live"


def test_adding_a_provider_this_build_does_not_support_is_not_a_row_change(conn) -> None:
    """The second claim, kept separate: a new provider needs a module and an entry, not a row."""
    shipped = set(adapters.implemented())
    assert shipped == {"gemini", "groq", "openrouter"}
    db.x(conn, "INSERT INTO provider (id, name, allowed_data_classes, terms_url, status) "
               "VALUES ('unsupported', 'Unsupported', '{synthetic,public}', "
               "'https://example.invalid', 'active') ON CONFLICT (id) DO NOTHING")
    from conftest import seed_stand_in_terms
    seed_stand_in_terms(conn, "unsupported")
    with pytest.raises(adapters.AdapterError, match="no adapter is implemented"):
        adapters.build("unsupported", activation=None)
    assert "unsupported" not in adapters.implemented()
    source = "".join(path.read_text(encoding="utf-8")
                     for path in (ROOT / "src" / "pipe").rglob("*.py"))
    assert "unsupported" not in source, "the execution path knows no provider by name"
