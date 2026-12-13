"""M2 step 6, R8-2: transport failures are classified at the routed-call boundary, applied once.

These tests prove the boundary itself: a known failure becomes a written answer exactly once, an
unexpected error is left alone, ambiguity survives the catch, and the author path reaches the same
boundary. They are not the adapter-injected chaos tests, which drive each of the seven faults
through a real adapter.
"""
from __future__ import annotations

import pytest
import wire_harness

from pipe import db, execution, projects, routed_call, runner
from pipe.adapters.base import TransportError
from pipe.quota import QuotaExhausted

PROMPT = "ROLE\nYou are a stage author. Answer only in the given schema.\n"


def _stage_and_attempt(conn, project) -> tuple[dict, dict]:
    stage = projects.stage_row(conn, project["id"], "requirements")
    db.x(conn, "UPDATE stage SET state = 'authoring' WHERE id = %s", (stage["id"],))
    stage = projects.stage_row(conn, project["id"], "requirements")
    attempt_id = "00000000-0000-0000-0000-00000000e001"
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES (%s, %s, 1, 0, 'author', 'T1', 'local-stub', 'stub-author-v1', 'p', 'i', %s, 'parked')
        """, (attempt_id, stage["id"], attempt_id))
    return stage, db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))


def test_a_known_transport_failure_is_classified_and_applied_once(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)

    def call():
        raise TransportError("upstream 503", status=503)

    with pytest.raises(routed_call.CallFailed) as failed:
        routed_call.call_classified(conn, attempt=attempt, stage=stage, call=call)
    assert isinstance(failed.value.__cause__, TransportError), "the original error is chained"
    assert failed.value.__cause__.status == 503, "and its HTTP status is preserved"
    row = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt["id"],))
    assert row["error_class"] == "provider_unavailable"
    assert row["retry_count"] == 1, "applied exactly once"
    after = projects.stage_row(conn, project["id"], "requirements")
    assert after["state"] == "authoring", "a retry is available, so the stage is not parked"


def test_an_unexpected_error_is_not_turned_into_a_provider_failure(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)

    def call():
        raise ValueError("a bug in the caller")

    with pytest.raises(ValueError):
        routed_call.call_classified(conn, attempt=attempt, stage=stage, call=call)
    row = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt["id"],))
    assert row["error_class"] is None, "a programming error is not a provider failure"
    assert row["retry_count"] == 0


def test_a_timeout_stays_ambiguous_at_the_boundary(conn, project) -> None:
    stage, attempt = _stage_and_attempt(conn, project)

    def call():
        raise TransportError("read timed out")

    with pytest.raises(routed_call.CallFailed):
        routed_call.call_classified(conn, attempt=attempt, stage=stage, call=call)
    row = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt["id"],))
    assert row["status"] == "ambiguous"
    assert row["retry_count"] == 0, "a timeout is not a retry because it was caught here"
    after = projects.stage_row(conn, project["id"], "requirements")
    assert after["state"] == "waiting_reconciliation"
    assert after["next_attempt_at"] is None


def test_a_quota_refusal_keeps_the_reset_it_names(conn, project) -> None:
    from datetime import datetime, timezone
    stage, attempt = _stage_and_attempt(conn, project)
    reset = datetime(2026, 12, 8, 0, 0, tzinfo=timezone.utc)

    def call():
        raise QuotaExhausted("no room", window_kind="day", resets_at=reset)

    with pytest.raises(routed_call.CallFailed):
        routed_call.call_classified(conn, attempt=attempt, stage=stage, call=call)
    after = projects.stage_row(conn, project["id"], "requirements")
    assert after["state"] == "waiting_capacity"
    assert after["next_attempt_at"] == reset


def test_the_execution_path_classifies_a_failing_adapter_after_the_decision_is_recorded(
        conn, project, monkeypatch) -> None:
    from pipe import activation
    _, attempt = _stage_and_attempt(conn, project)
    db.x(conn, "INSERT INTO provider (id, name, allowed_data_classes, terms_url, status) "
               "VALUES ('gemini', 'Gemini', '{synthetic,public}', 'https://example.invalid', 'proposed') "
               "ON CONFLICT (id) DO NOTHING")
    # This provider is created here, after the suite fixture ran, so the use-time gate has no
    # reviewed terms row to read. The row below is the test-only stand-in: its review reference says
    # in words that no owner reviewed anything.
    from conftest import seed_stand_in_terms
    seed_stand_in_terms(conn, "gemini", terms_url="https://example.invalid",
                        allowed_data_classes=("synthetic", "public"))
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

    class FailingAdapter:
        def call(self, request):
            raise TransportError("gemini: HTTP 503: upstream unavailable", status=503)

    wire_harness.install(monkeypatch, adapter=FailingAdapter())
    with pytest.raises(routed_call.CallFailed):
        execution.run(conn, attempt=attempt, stage_key="requirements", role="author",
                      project=project, prompt_text=PROMPT)
    decision = db.q1(conn, "SELECT * FROM routing_decision WHERE attempt_id = %s", (attempt["id"],))
    assert decision is not None, "the decision was written before the transport existed"
    assert decision["decision"] == "allowed"
    row = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt["id"],))
    assert row["error_class"] == "provider_unavailable"
    assert row["retry_count"] == 1


def test_the_author_path_reaches_the_boundary_and_applies_once(conn, store, project, tmp_path,
                                                              monkeypatch) -> None:
    from pipe.stubs import StubAgents
    stub = StubAgents()

    def failing(stage_key: str):
        raise TransportError("upstream 503", status=503)

    monkeypatch.setattr(stub, "author_output", failing)
    with pytest.raises(runner.RunRefused, match="bounded retry"):
        runner.run_stage(conn, store, project["name"], "requirements", stubs=stub,
                         outdir=str(tmp_path), replay_gates_for_test=True)
    row = db.q1(conn, "SELECT * FROM attempt WHERE kind = 'author'")
    assert row["error_class"] == "provider_unavailable"
    assert row["retry_count"] == 1, "the runner did not apply the same failure a second time"
    after = projects.stage_row(conn, project["id"], "requirements")
    assert after["state"] == "authoring", "a retry is available"
    assert "provider" in (after["waiting_reason"] or "")
    assert db.scalar(conn, "SELECT count(*) FROM artifact_version") == 0


def test_a_refusal_that_names_the_ceilings_teaches_the_reservation(conn, project) -> None:
    """The wiring, not the arithmetic: a 429 through this boundary records the provider's own
    ceilings, so the next attempt is refused locally instead of spending a call to be told again."""
    stage, attempt = _stage_and_attempt(conn, project)

    def call():
        raise TransportError("rate limited", status=429, retry_after=2.0,
                             minute_limit=30, day_limit=1000)

    with pytest.raises(routed_call.CallFailed):
        routed_call.call_classified(conn, attempt=attempt, stage=stage, call=call)
    limits = {row["window_kind"]: row["limit"] for row in db.q(
        conn, "SELECT * FROM quota_state WHERE provider_id = %s AND model_id = %s",
        (attempt["provider_id"], attempt["model_id"]))}
    assert limits.get("minute_requests") == 30, limits
    assert limits.get("day_requests") == 1000, limits
