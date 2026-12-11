"""M2 step 6: the seven faults injected as adapter failures, through the routed call and the author.

The direct classification tests prove the taxonomy. These prove the path: a real adapter object
raising each fault reaches failures.apply through routed_call, and the author path reaches the same
boundary. Each fault asserts its own row, and the two faults that must never publish assert that no
artifact version exists.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
import wire_harness

from pipe import activation, db, execution, projects, routed_call, runner
from pipe.adapters.base import MalformedResponse, Request, TransportError
from pipe.failures import ContextOverflow
from pipe.quota import QuotaExhausted

RESET = datetime(2026, 12, 8, 0, 0, tzinfo=timezone.utc)
PROMPT = "ROLE\nYou are a stage author. Answer only in the given schema.\n"
REQUEST = Request(
    model_id="gemini-test-v1",
    system_prompt="You are a stage author. Answer only in the given schema.",
    context='{"prd": "a synthetic requirements document"}',
    response_schema={"type": "object", "properties": {"summary": {"type": "string"}},
                     "required": ["summary"], "additionalProperties": False},
    max_output_tokens=64,
)


class FailingAdapter:
    """A real adapter object whose call raises one fault. Nothing dials."""

    def __init__(self, error_factory) -> None:
        self.error_factory = error_factory
        self.calls = 0

    def call(self, request):
        self.calls += 1
        raise self.error_factory()


FAULTS = {
    "rate_limit": {"error": lambda: TransportError("429", status=429, resets_at=RESET),
                   "status": "parked", "state": "waiting_capacity", "retries": 0,
                   "resets_at": RESET},
    "daily_quota": {"error": lambda: QuotaExhausted("empty", window_kind="day", resets_at=RESET),
                    "status": "parked", "state": "waiting_capacity", "retries": 0,
                    "resets_at": RESET},
    "five_hundred_burst": {"error": lambda: TransportError("503", status=503),
                           "status": "provider_error", "state": "authoring", "retries": 1},
    "timeout": {"error": lambda: TransportError("read timed out"), "status": "ambiguous",
                "state": "waiting_reconciliation", "retries": 0},
    "malformed_output": {"error": lambda: MalformedResponse("not json"),
                         "status": "invalid_output", "state": "authoring", "retries": 0},
    "context_overflow": {"error": lambda: ContextOverflow("did not fit"),
                         "status": "context_overflow", "state": "authoring", "retries": 0},
}


def _attempt(conn, project):
    stage = projects.stage_row(conn, project["id"], "requirements")
    db.x(conn, "UPDATE stage SET state = 'authoring' WHERE id = %s", (stage["id"],))
    stage = projects.stage_row(conn, project["id"], "requirements")
    attempt_id = "00000000-0000-0000-0000-00000000f001"
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES (%s, %s, 1, 0, 'author', 'T1', 'local-stub', 'stub-author-v1', 'p', 'i', %s, 'parked')
        """, (attempt_id, stage["id"], attempt_id))
    return stage, db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))


def _authorize_gemini(conn, monkeypatch):
    db.x(conn, "INSERT INTO provider (id, name, allowed_data_classes, terms_url, status) "
               "VALUES ('gemini', 'Gemini', '{synthetic,public}', 'https://example.invalid', 'proposed') "
               "ON CONFLICT (id) DO NOTHING")
    from conftest import seed_stand_in_terms
    seed_stand_in_terms(conn, "gemini")
    from types import SimpleNamespace
    monkeypatch.setattr("pipe.usability.activation_mod.require_activated",
                        lambda root, provider_id: SimpleNamespace(provider=provider_id))
    db.x(conn, "INSERT INTO model_registry (id, tier, provider_id, model_id, family, context_tokens, "
               "supports_json_schema, capabilities, enabled, checked_on, terms_reference, "
               "terms_source, terms_checked_on) VALUES "
               "('gemini-test-v1', 'T1', 'gemini', 'gemini-test-v1', 'gemini', 32000, true, "
               "'{json_schema}', true, '2026-12-07', 'the clause as this test read it', "
               " 'https://example.invalid/model-terms', CURRENT_DATE) "
               "ON CONFLICT (id) DO NOTHING")
    db.x(conn, "UPDATE stage_model_pin SET primary_model_id = 'gemini-test-v1', "
               "pinned_on = '2026-12-07', record_path = 'docs/00-m0-decisions/02-provider-terms.md', "
               " basis = 'this test moves the pin to gemini-test-v1 on the same provider, as a model change' "
               "WHERE stage_key = 'requirements' AND role = 'author'")
    synthetic = activation.Activation(provider="gemini", activated_on="2026-12-07",
                                      record_path="synthetic-test-record", record_sha256="0" * 64,
                                      decision_quote="synthetic", commit="0" * 40)
    monkeypatch.setattr(routed_call, "authorization_for", lambda provider_id: synthetic)


@pytest.mark.parametrize("fault", sorted(FAULTS))
def test_each_fault_reaches_classification_through_the_routed_call(conn, project, monkeypatch,
                                                                  fault) -> None:
    spec = FAULTS[fault]
    _authorize_gemini(conn, monkeypatch)
    _, attempt = _attempt(conn, project)
    adapter = FailingAdapter(spec["error"])
    wire_harness.install(monkeypatch, adapter=adapter)
    with pytest.raises(routed_call.CallFailed):
        execution.run(conn, attempt=attempt, stage_key="requirements", role="author",
                      project=project, prompt_text=PROMPT)
    assert adapter.calls == 1, "the adapter was called exactly once"
    row = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt["id"],))
    assert row["status"] == spec["status"]
    after = projects.stage_row(conn, project["id"], "requirements")
    assert after["state"] == spec["state"]
    assert row["retry_count"] == spec["retries"]
    if spec.get("resets_at"):
        assert after["next_attempt_at"] == spec["resets_at"]
    if fault in ("malformed_output", "context_overflow"):
        assert db.scalar(conn, "SELECT count(*) FROM artifact_version") == 0


@pytest.mark.parametrize("fault", sorted(FAULTS))
def test_each_fault_reaches_classification_through_the_author_path(conn, store, project, tmp_path,
                                                                 monkeypatch, fault) -> None:
    from pipe.stubs import StubAgents
    spec = FAULTS[fault]
    stub = StubAgents()

    def failing(stage_key: str):
        raise spec["error"]()

    monkeypatch.setattr(stub, "author_output", failing)
    with pytest.raises(runner.RunRefused):
        runner.run_stage(conn, store, project["name"], "requirements", stubs=stub,
                         outdir=str(tmp_path))
    row = db.q1(conn, "SELECT * FROM attempt WHERE kind = 'author'")
    assert row["status"] == spec["status"], "the attempt carries the fault's own status"
    assert row["retry_count"] == spec["retries"], "applied once, not twice"
    after = projects.stage_row(conn, project["id"], "requirements")
    assert after["state"] == spec["state"]
    if fault in ("malformed_output", "context_overflow"):
        assert db.scalar(conn, "SELECT count(*) FROM artifact_version") == 0


def test_a_full_outage_reaches_waiting_provider_through_the_routed_call(conn, project,
                                                                      monkeypatch) -> None:
    """The seventh fault: the burst does not stop. Four calls, then the stage waits."""
    _authorize_gemini(conn, monkeypatch)
    stage, attempt = _attempt(conn, project)
    adapter = FailingAdapter(lambda: TransportError("503", status=503))
    wire_harness.install(monkeypatch, adapter=adapter)
    for call_number in range(1, 5):
        with pytest.raises(routed_call.CallFailed):
            execution.run(conn, attempt=attempt, stage_key="requirements", role="author",
                          project=project, prompt_text=PROMPT)
        attempt = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt["id"],))
        stage = projects.stage_row(conn, project["id"], "requirements")
        if call_number < 4:
            assert stage["state"] != "waiting_provider", "a retry is still available"
    assert adapter.calls == 4, "the initial call plus three retries"
    assert attempt["retry_count"] == 3
    assert stage["state"] == "waiting_provider"
    assert "retry bound" in stage["waiting_reason"]


def test_a_full_outage_reaches_waiting_provider_through_the_author_path(conn, store, project,
                                                                      tmp_path, monkeypatch) -> None:
    from pipe.stubs import StubAgents
    stub = StubAgents()

    def failing(stage_key: str):
        raise TransportError("503", status=503)

    monkeypatch.setattr(stub, "author_output", failing)
    for call_number in range(1, 5):
        with pytest.raises(runner.RunRefused):
            runner.run_stage(conn, store, project["name"], "requirements", stubs=stub,
                             outdir=str(tmp_path))
        stage = projects.stage_row(conn, project["id"], "requirements")
        if call_number < 4:
            assert stage["state"] != "waiting_provider"
    row = db.q1(conn, "SELECT * FROM attempt WHERE kind = 'author'")
    assert row["retry_count"] == 3, "four calls, counted on the row"
    assert stage["state"] == "waiting_provider"
