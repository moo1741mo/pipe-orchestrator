"""M2 step 5: the authorization is settled before a transport exists.

A stage may execute with no live provider; a provider may not execute without authorization. These
tests prove the order through the production entry point: the decision is written against the
attempt, a refusal raises, and no transport is constructed and no provider call is made on the
refusing paths. The positive path substitutes the authorization resolver, so no synthetic
authorization is ever passed into a production function.
"""
from __future__ import annotations

import ast
import inspect
import json
from datetime import datetime
from pathlib import Path

import pytest

from pipe import activation, adapters, db, paths, projects, routed_call, runner
from pipe.adapters.base import Request
from pipe.adapters.transport import FixtureTransport
from pipe.ids import stable_id

ROOT = Path(__file__).resolve().parents[1]
REQUEST = Request(
    model_id="test-model-v1",
    system_prompt="You are a stage author. Answer only in the given schema.",
    context='{"prd": "a synthetic requirements document"}',
    response_schema={"type": "object", "properties": {"summary": {"type": "string"}},
                     "required": ["summary"], "additionalProperties": False},
    max_output_tokens=256,
)
AUTHORIZATION_PARAMETERS = {"activation", "authorisation", "authorization", "act", "auth"}


def _attempt(conn, project) -> dict:
    stage = projects.stage_row(conn, project["id"], "requirements")
    attempt_id = stable_id("attempt", project["id"], "boundary", str(datetime.now()))
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES (%s, %s, 1, 0, 'author', 'T1', 'local-stub', 'stub-author-v1', 'p', 'i', %s, 'parked')
        """, (attempt_id, stage["id"], attempt_id))
    return db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))


class _Spy:
    """A transport that records every construction and every dial."""

    def __init__(self, responses=None):
        self.responses = responses or {}
        self.calls = []

    def post(self, prepared):
        self.calls.append(prepared)
        for prefix, answer in self.responses.items():
            if prepared.url.startswith(prefix):
                return answer
        raise AssertionError(f"the spy was dialled with no recorded answer for {prepared.url}")


def _wrong_provider_authorization() -> activation.Activation:
    return activation.Activation(provider="gemini", activated_on="2026-12-07",
                                 record_path="docs/00-m0-decisions/09-owner-decisions-2026-12-07.md",
                                 record_sha256="0" * 64, decision_quote="q", commit="deadbeef")


def test_a_stub_stage_executes_with_the_allowlist_empty(conn, store, project, tmp_path) -> None:
    """The stage path is allowed to run without a live provider, and the allowlist stays empty."""
    assert activation.entries_at(paths.ROOT) == [], "the real allowlist is empty in this tree"
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))
    assert result["state"] == "in_review"
    assert activation.entries_at(paths.ROOT) == []


def test_a_routed_call_with_no_activation_refuses_before_construction(conn, project) -> None:
    attempt = _attempt(conn, project)
    built: list = []
    dialled = _Spy()

    def factory(authorization):
        built.append(authorization)
        return dialled

    with pytest.raises(routed_call.CallRefused, match="refused before any transport was constructed"):
        routed_call.execute(conn, attempt=attempt, stage_key="requirements", role="author",
                            project=project, request=REQUEST, transport_factory=factory)
    assert built == [], "no transport was constructed"
    assert dialled.calls == [], "no provider call was made"
    decision = db.q1(conn, "SELECT * FROM routing_decision WHERE attempt_id = %s", (attempt["id"],))
    assert decision["decision"] == "refused"
    assert "no provider is activated" in decision["reason"]


def test_a_missing_activation_entry_is_refused_by_the_allowlist_itself() -> None:
    with pytest.raises(activation.ActivationRefused):
        activation.require_activated(paths.ROOT, "gemini")


def test_an_authorization_for_another_provider_refuses_before_construction(
        conn, project, monkeypatch) -> None:
    """The resolver is substituted, not the production function: nothing is passed in."""
    attempt = _attempt(conn, project)
    built: list = []
    monkeypatch.setattr(routed_call, "authorization_for",
                        lambda provider_id: _wrong_provider_authorization())

    def factory(authorization):
        built.append(authorization)
        return _Spy()

    with pytest.raises(routed_call.CallRefused, match="refused before any transport was constructed"):
        routed_call.execute(conn, attempt=attempt, stage_key="requirements", role="author",
                            project=project, request=REQUEST, transport_factory=factory)
    assert built == []
    decision = db.q1(conn, "SELECT * FROM routing_decision WHERE attempt_id = %s", (attempt["id"],))
    assert decision["decision"] == "refused"
    assert "the pin names 'local-stub'" in decision["reason"]


def test_the_authorized_path_dials_once_in_an_isolated_synthetic_configuration(
        conn, project, monkeypatch) -> None:
    """The only positive path: the resolver is substituted in this test, nothing else.

    The real allowlist is never written, and no authorization is handed to a production function.
    """
    db.x(conn, "INSERT INTO provider (id, name, allowed_data_classes, terms_url, status) "
               "VALUES ('gemini', 'Gemini', '{synthetic,public}', 'https://example.invalid', 'proposed') "
               "ON CONFLICT (id) DO NOTHING")
    db.x(conn, "INSERT INTO model_registry (id, tier, provider_id, model_id, family, context_tokens, "
               "supports_json_schema, capabilities, enabled, checked_on) VALUES "
               "('gemini-test-v1', 'T1', 'gemini', 'gemini-test-v1', 'gemini', 32000, true, "
               "'{json_schema}', true, '2026-12-07') ON CONFLICT (id) DO NOTHING")
    db.x(conn, "UPDATE stage_model_pin SET primary_model_id = 'gemini-test-v1', pinned_on = '2026-12-07' "
               "WHERE stage_key = 'requirements' AND role = 'author'")
    attempt = _attempt(conn, project)
    synthetic = activation.Activation(provider="gemini", activated_on="2026-12-07",
                                      record_path="synthetic-test-record", record_sha256="0" * 64,
                                      decision_quote="synthetic", commit="0" * 40)
    monkeypatch.setattr(routed_call, "authorization_for", lambda provider_id: synthetic)
    case = json.loads((paths.fixtures_dir() / "adapters" / "gemini.json").read_text())["cases"]["valid"]
    url = adapters.build("gemini", transport=FixtureTransport({})).prepare(REQUEST).url
    spy = _Spy({url: (case["status"], json.dumps(case["body"]))})
    constructed: list = []

    def factory(authorization):
        constructed.append(authorization)
        return spy

    outcome = routed_call.execute(conn, attempt=attempt, stage_key="requirements", role="author",
                                  project=project, request=REQUEST, transport_factory=factory)
    assert len(constructed) == 1, "the authorized path constructs exactly one transport"
    assert len(spy.calls) == 1, "and dials exactly once"
    assert outcome["decision"]["decision"] == "allowed"
    assert outcome["response"].usage is not None


def test_no_production_callable_accepts_a_caller_supplied_authorization() -> None:
    """The property, stated as a property rather than one case at a time.

    Every function defined in pipe.routed_call is inspected: none may take an authorization from
    its caller. Only one function in the module constructs a transport, and it is that same
    ``execute``, so there is no second door into transport construction.
    """
    module = inspect.getmodule(routed_call)
    functions = {name: member for name, member in inspect.getmembers(module, inspect.isfunction)
                 if member.__module__ == module.__name__}
    assert functions, "the module defines functions to inspect"
    for name, function in functions.items():
        parameters = set(inspect.signature(function).parameters)
        assert not (parameters & AUTHORIZATION_PARAMETERS), \
            f"{name} accepts a caller-supplied authorization: {parameters & AUTHORIZATION_PARAMETERS}"

    source = Path(routed_call.__file__).read_text()
    tree = ast.parse(source)
    constructing = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            names = {child.id for child in ast.walk(node) if isinstance(child, ast.Name)}
            attrs = {child.attr for child in ast.walk(node) if isinstance(child, ast.Attribute)}
            if {"LiveTransport"} & names or "factory" in names or "adapter_for" in attrs:
                constructing.append(node.name)
    assert constructing == ["execute"], constructing


def test_the_production_entry_point_cannot_be_handed_an_authorization(conn, project) -> None:
    parameters = set(inspect.signature(routed_call.execute).parameters)
    assert not (parameters & AUTHORIZATION_PARAMETERS), parameters
    attempt = _attempt(conn, project)
    with pytest.raises(TypeError):
        routed_call.execute(conn, attempt=attempt, stage_key="requirements", role="author",
                            project=project, request=REQUEST, activation=object())
