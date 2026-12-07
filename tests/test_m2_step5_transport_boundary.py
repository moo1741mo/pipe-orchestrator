"""M2 step 5: the authorization is settled before a transport exists.

A stage may execute with no live provider; a provider may not execute without authorization. These
tests prove the order: the decision is written against the attempt, a refusal raises, and no
transport is constructed and no provider call is made on the refusing paths. The one positive path
runs in an isolated synthetic configuration and never touches the real allowlist.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

from pipe import activation, db, paths, projects, routed_call, runner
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
        self.constructions = 0

    def post(self, prepared):
        self.calls.append(prepared)
        for prefix, answer in self.responses.items():
            if prepared.url.startswith(prefix):
                return answer
        raise AssertionError(f"the spy was dialled with no recorded answer for {prepared.url}")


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

    def factory(authorisation):
        built.append(authorisation)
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


def test_an_authorization_for_another_provider_refuses_before_construction(conn, project) -> None:
    attempt = _attempt(conn, project)
    wrong = activation.Activation(provider="gemini", activated_on="2026-12-07",
                                 record_path="docs/00-m0-decisions/09-owner-decisions-2026-12-07.md",
                                 record_sha256="0" * 64, decision_quote="q", commit="deadbeef")
    built: list = []

    def factory(authorisation):
        built.append(authorisation)
        return _Spy()

    with pytest.raises(routed_call.CallRefused, match="refused before any transport was constructed"):
        routed_call._run(conn, attempt=attempt, stage_key="requirements", role="author",
                         project=project, request=REQUEST, activation=wrong,
                         transport_factory=factory)
    assert built == []
    decision = db.q1(conn, "SELECT * FROM routing_decision WHERE attempt_id = %s", (attempt["id"],))
    assert decision["decision"] == "refused"
    assert "the pin names 'local-stub'" in decision["reason"]


def test_the_authorized_path_dials_once_in_an_isolated_synthetic_configuration(conn, project) -> None:
    """The only positive path in this file: a synthetic activation, a fixture transport, no network.

    Nothing here writes to the real allowlist, and the activation object is built in memory.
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
    case = json.loads((paths.fixtures_dir() / "adapters" / "gemini.json").read_text())["cases"]["valid"]
    body = json.dumps(case["body"])
    probe = FixtureTransport({})
    from pipe import adapters
    url = adapters.build("gemini", transport=probe).prepare(REQUEST).url
    spy = _Spy({url: (case["status"], body)})
    constructed: list = []

    def factory(authorisation):
        constructed.append(authorisation)
        return spy

    outcome = routed_call._run(conn, attempt=attempt, stage_key="requirements", role="author",
                               project=project, request=REQUEST, activation=synthetic,
                               transport_factory=factory)
    assert len(constructed) == 1, "the authorized path constructs exactly one transport"
    assert len(spy.calls) == 1, "and dials exactly once"
    assert outcome["decision"]["decision"] == "allowed"
    assert outcome["response"].usage is not None


def test_the_production_entry_point_cannot_be_handed_an_authorization(conn, project) -> None:
    """The only way a production call gets authorization is the committed allowlist.

    ``execute`` has no parameter for one, so a caller cannot pass a synthetic or stale
    authorization into the production path even by mistake.
    """
    import inspect

    parameters = set(inspect.signature(routed_call.execute).parameters)
    assert "activation" not in parameters, parameters
    assert "authorisation" not in parameters, parameters
    attempt = _attempt(conn, project)
    with pytest.raises(TypeError):
        routed_call.execute(conn, attempt=attempt, stage_key="requirements", role="author",
                            project=project, request=REQUEST, activation=object())


def test_the_internal_helper_still_refuses_without_an_authorization(conn, project) -> None:
    """The helper the production path calls refuses exactly as the production path does."""
    attempt = _attempt(conn, project)
    built: list = []

    def factory(authorisation):
        built.append(authorisation)
        return _Spy()

    with pytest.raises(routed_call.CallRefused, match="no provider is activated"):
        routed_call._run(conn, attempt=attempt, stage_key="requirements", role="author",
                         project=project, request=REQUEST, activation=None,
                         transport_factory=factory)
    assert built == []
