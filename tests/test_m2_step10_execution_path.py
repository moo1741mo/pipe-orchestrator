"""M2 step 10: the single execution path, its reservation, and its deactivation lifecycle.

These tests are about the invariant ck65 set rather than about a plan: there is no
production-reachable provider invocation that can bypass activation, quota reservation and
accounting. They prove it at the two objects that could carry one: the transport refuses to exist
without a reservation minted by the quota module, it refuses to dial once the activation it was
built on has been withdrawn, and the execution path settles what it reserved whether the call
answered or raised.

Nothing here dials: ``_send`` is patched in the transport module, and the activation the transport
re-proves at ``post`` comes from a throwaway git repository, so the committed allowlist of this tree
is never written.
"""
from __future__ import annotations

import ast
import hashlib
import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import wire_harness

from pipe import activation, adapters, bundles, db, execution, paths, projects, quota, runner
from pipe.adapters import transport as transport_mod
from pipe.adapters.base import Request, TransportError, WireAnswer
from pipe.adapters.transport import DormantAdapter, LiveTransport, PreparedRequest
from pipe.ids import stable_id


@pytest.fixture(autouse=True)
def _live_path_opted_in(monkeypatch):
    """These tests are about the live path, so they are the ones that opt in.

    ``LiveTransport`` refuses to exist unless the process set PIPE_ALLOW_LIVE_PROVIDER=1, which is
    what makes an accidental live call impossible rather than unlikely. Nothing here dials: the
    transport's own send is patched, so the flag permits the object and no request leaves.
    """
    monkeypatch.setenv("PIPE_ALLOW_LIVE_PROVIDER", "1")

ROOT = Path(__file__).resolve().parents[1]
REQUEST = Request(
    model_id="gemini-test-v1",
    system_prompt="You are a stage author. Answer only in the given schema.",
    context='{"prd": "a synthetic requirements document"}',
    response_schema={"type": "object", "properties": {"summary": {"type": "string"}},
                     "required": ["summary"], "additionalProperties": False},
    max_output_tokens=64,
)
PROMPT = "ROLE\nYou are a stage author. Answer only in the given schema.\n"
PREPARED = PreparedRequest("https://example.invalid/v1/chat", {"content-type": "application/json"},
                           b'{"model": "m"}')
QUOTE = "I authorise the pipeline to use this provider for synthetic work"


# --- an activation that lives in a throwaway repository ----------------------

def _git(root: Path, *args: str) -> None:
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def _activated_repo(tmp_path: Path, provider: str = "groq") -> Path:
    root = tmp_path / "repo"
    (root / "fixtures").mkdir(parents=True)
    (root / "docs").mkdir()
    record = root / "docs" / "decision.md"
    record.write_text(f"# owner decision\n\n{QUOTE}\n", encoding="utf-8")
    digest = hashlib.sha256(record.read_text(encoding="utf-8").encode("utf-8")).hexdigest()
    entry = {"provider": provider, "activated_on": "2026-12-08",
             "record_path": "docs/decision.md", "record_sha256": digest, "decision_quote": QUOTE}
    (root / "fixtures" / "provider_activation.json").write_text(
        json.dumps({"entries": [entry]}, indent=2), encoding="utf-8")
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "canary@example.invalid")
    _git(root, "config", "user.name", "canary")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "activate")
    return root


def _deactivate(root: Path) -> None:
    (root / "fixtures" / "provider_activation.json").write_text(
        json.dumps({"entries": []}), encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "deactivate")


def _pin_to_gemini(conn) -> None:
    """A registry row that is active, so the attempt trigger allows the attempt to exist.

    Active in the registry is not activated: the allowlist in this tree stays empty, and that is
    the check these tests exercise. The two are different records on purpose.
    """
    db.x(conn, "INSERT INTO provider (id, name, allowed_data_classes, terms_url, status) "
               "VALUES ('gemini', 'Gemini', '{synthetic,public}', 'https://example.invalid', 'active') "
               "ON CONFLICT (id) DO UPDATE SET status = 'active'")
    db.x(conn, "INSERT INTO model_registry (id, tier, provider_id, model_id, family, context_tokens, "
               "supports_json_schema, capabilities, enabled, checked_on, terms_reference, "
               "terms_source, terms_checked_on) VALUES "
               "('gemini-test-v1', 'T1', 'gemini', 'gemini-test-v1', 'gemini', 32000, true, "
               "'{json_schema}', true, '2026-12-07', 'the clause as this test read it', "
               " 'https://example.invalid/model-terms', CURRENT_DATE) "
               "ON CONFLICT (id) DO NOTHING")
    from conftest import seed_stand_in_terms
    seed_stand_in_terms(conn, "gemini")
    db.x(conn, "UPDATE stage_model_pin SET primary_model_id = 'gemini-test-v1', "
               "pinned_on = '2026-12-07', record_path = 'docs/00-m0-decisions/02-provider-terms.md', "
               " basis = 'this test moves the pin to gemini-test-v1 on the same provider, as a model change' "
               "WHERE stage_key = 'requirements' AND role = 'author'")


def _provider_row(conn, provider_id: str) -> None:
    """A registry row, because a reservation is written against the provider it spends."""
    db.x(conn, "INSERT INTO provider (id, name, allowed_data_classes, terms_url, status) "
               "VALUES (%s, %s, '{synthetic,public}', 'https://example.invalid', 'proposed') "
               "ON CONFLICT (id) DO NOTHING", (provider_id, provider_id))


def _attempt(conn, project) -> dict:
    stage = projects.stage_row(conn, project["id"], "requirements")
    db.x(conn, "UPDATE stage SET state = 'authoring' WHERE id = %s", (stage["id"],))
    attempt_id = stable_id("attempt", project["id"], "step10", str(datetime.now()))
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES (%s, %s, 1, 0, 'author', 'T1', 'local-stub', 'stub-author-v1', 'p', 'i', %s, 'parked')
        """, (attempt_id, stage["id"], attempt_id))
    return db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))


def _activation(provider: str = "groq") -> activation.Activation:
    return activation.Activation(provider=provider, activated_on="2026-12-08",
                                 record_path="docs/decision.md", record_sha256="0" * 64,
                                 decision_quote=QUOTE, commit="0" * 40)


class _Sends:
    """Every call ``_send`` would have made, and the answer it gives instead of dialling."""

    def __init__(self, status: int = 200, body: str = '{"ok": true}') -> None:
        self.sent: list[PreparedRequest] = []
        self.status = status
        self.body = body

    def __call__(self, prepared: PreparedRequest, timeout_seconds: float) -> WireAnswer:
        self.sent.append(prepared)
        return WireAnswer(self.status, self.body)


# --- the transport refuses what it cannot prove ------------------------------

def test_a_live_transport_refuses_without_a_reservation() -> None:
    with pytest.raises(DormantAdapter, match="quota reservation"):
        LiveTransport(activation=_activation("groq"))


def test_a_caller_cannot_mint_its_own_reservation() -> None:
    """The reservation carries a token only the quota module holds, so a hand-made one is refused."""
    with pytest.raises(quota.QuotaRefused, match=r"minted by quota\.reserve"):
        quota.Reservation(provider_id="groq", model_id="m", tokens_in=1, tokens_out=1,
                          reserved_at=datetime.now(timezone.utc))


def test_a_reservation_for_one_provider_does_not_authorise_another(conn) -> None:
    _pin_to_gemini(conn)
    reserved = quota.reserve(conn, provider_id="gemini", model_id="gemini-test-v1",
                             tokens_in=10, tokens_out=10)
    with pytest.raises(DormantAdapter, match="does not authorise another provider"):
        LiveTransport(activation=_activation("groq"), reservation=reserved)


def test_a_transport_dials_with_its_reservation_and_not_again_after_close(conn, monkeypatch,
                                                                        tmp_path) -> None:
    _provider_row(conn, "groq")
    root = _activated_repo(tmp_path, "groq")
    monkeypatch.setattr(paths, "ROOT", root)
    held = activation.require_activated(root, "groq")
    reserved = quota.reserve(conn, provider_id="groq", model_id="groq-model",
                             tokens_in=10, tokens_out=10)
    sends = _Sends()
    monkeypatch.setattr(transport_mod, "_send", sends)
    # bound to the request's origin: an unbound transport for a network provider does not exist,
    # and nothing here dials because _send is patched
    live = LiveTransport(activation=held, reservation=reserved, endpoint=PREPARED.url)
    assert live.post(PREPARED) == WireAnswer(200, '{"ok": true}')
    assert len(sends.sent) == 1
    live.close()
    with pytest.raises(DormantAdapter, match="settled and closed"):
        live.post(PREPARED)
    assert len(sends.sent) == 1, "one reservation does not fund a second call"


def test_a_withdrawn_activation_stops_a_transport_that_already_exists(conn, monkeypatch,
                                                                     tmp_path) -> None:
    """The lifecycle ck65 asked for: deactivate, then try to use the transport already built."""
    _provider_row(conn, "groq")
    root = _activated_repo(tmp_path, "groq")
    monkeypatch.setattr(paths, "ROOT", root)
    held = activation.require_activated(root, "groq")
    reserved = quota.reserve(conn, provider_id="groq", model_id="groq-model",
                             tokens_in=10, tokens_out=10)
    sends = _Sends()
    monkeypatch.setattr(transport_mod, "_send", sends)
    live = LiveTransport(activation=held, reservation=reserved, endpoint=PREPARED.url)
    assert live.post(PREPARED).status == 200

    _deactivate(root)

    with pytest.raises(DormantAdapter, match="no longer activated"):
        live.post(PREPARED)
    assert len(sends.sent) == 1, "the second call was refused before anything was sent"
    with pytest.raises(activation.ActivationRefused):
        activation.require_activated(root, "groq")


# --- the path reserves before it dials, and settles what it reserved ---------

def test_an_exhausted_window_stops_the_call_before_any_transport(conn, project,
                                                                monkeypatch) -> None:
    _pin_to_gemini(conn)
    attempt = _attempt(conn, project)
    db.x(conn, "INSERT INTO quota_state (provider_id, model_id, window_kind, used, reserved, "
               "\"limit\", resets_at) VALUES ('gemini', 'gemini-test-v1', 'minute', 0, 0, 1, %s)",
         (datetime.now(timezone.utc) + timedelta(hours=1),))
    wire, built = wire_harness.install(monkeypatch)
    monkeypatch.setattr("pipe.routed_call.authorization_for", lambda provider_id: _activation("gemini"))

    from pipe import routed_call
    with pytest.raises(routed_call.CallFailed) as failed:
        execution.run(conn, attempt=attempt, stage_key="requirements", role="author",
                      project=project, prompt_text=PROMPT)
    assert failed.value.outcome["answer"].error_class == "quota_exhausted"
    assert built == [], "no adapter was built for a call that could not reserve"
    assert wire.calls == [], "and nothing was dialled"


def test_a_failed_call_releases_its_reservation_and_records_no_usage(conn, project,
                                                                    monkeypatch) -> None:
    _pin_to_gemini(conn)
    attempt = _attempt(conn, project)

    class Failing:
        def call(self, request):
            raise TransportError("503", status=503)

    wire_harness.install(monkeypatch, adapter=Failing())
    monkeypatch.setattr("pipe.routed_call.authorization_for", lambda provider_id: _activation("gemini"))

    from pipe import routed_call
    with pytest.raises(routed_call.CallFailed):
        execution.run(conn, attempt=attempt, stage_key="requirements", role="author",
                      project=project, prompt_text=PROMPT)
    state = db.q(conn, "SELECT * FROM quota_state WHERE provider_id = 'gemini'")
    assert state, "the reservation was taken"
    assert all(row["reserved"] == 0 for row in state), "and released"
    assert all(row["used"] == 0 for row in state), "with nothing credited"
    row = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt["id"],))
    assert (row["tokens_in"] or 0) == 0 and (row["tokens_out"] or 0) == 0, \
        "nothing was credited to the attempt by a call that never answered"
    settled = [event["type"] for event in db.q(
        conn, "SELECT type FROM event_log WHERE type IN ('call.settled', 'call.released')")]
    assert settled == ["call.released"], "the path recorded a release, not a settlement"


def test_a_call_that_reports_no_usage_fails_the_attempt_and_parks_the_stage(
        conn, store, project, tmp_path, monkeypatch) -> None:
    """The recorded decision is a hard failure, not a note (docs/m2-reconciliation.md section 4).

    A call whose provider reported no usage cannot be reconciled, so the attempt fails with
    reconciliation_unmeasured, the stage goes to waiting_reconciliation rather than carrying on, and
    the bundle names the call instead of counting it. This is the planted negative for that rule:
    without the check the call is recorded unavailable and the stage keeps authoring.
    """
    _pin_to_gemini(conn)
    attempt = _attempt(conn, project)
    # A well-formed completion with no usageMetadata at all: the answer parses, so nothing but the
    # reconciliation rule can stop it.
    answer = {"candidates": [{"content": {"parts": [{"text": "{\"summary\": \"ok\"}"}]},
                              "finishReason": "STOP"}], "responseId": "no-usage"}
    wire, _built = wire_harness.install(monkeypatch, answers={
        "https://generativelanguage.googleapis.com/": (200, json.dumps(answer))})
    monkeypatch.setattr("pipe.routed_call.authorization_for", lambda provider_id: _activation("gemini"))

    from pipe import routed_call
    with pytest.raises(routed_call.CallFailed) as caught:
        execution.run(conn, attempt=attempt, stage_key="requirements", role="author",
                      project=project, prompt_text=PROMPT)
    assert caught.value.outcome["answer"].error_class == "reconciliation_unmeasured"
    row = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt["id"],))
    assert row["status"] == "ambiguous", row
    assert row["error_class"] == "reconciliation_unmeasured", row
    assert row["usage_available"] is False, "the attempt says nothing was measured"
    stage = db.q1(conn, "SELECT * FROM stage WHERE id = %s", (attempt["stage_id"],))
    assert stage["state"] == "waiting_reconciliation", (
        "the stage waits on a decision rather than authoring on an unmeasured call")
    block = "\n".join(bundles._reconciliation_section(conn, project))
    assert f"call {attempt['id']} (requirements)" in block, block
    assert "the provider reported no usage" in block
    assert len(wire.calls) == 1, "the call happened once and was not retried"


def test_a_stub_call_builds_no_adapter_and_reserves_nothing(conn, store, project, tmp_path,
                                                           monkeypatch) -> None:
    def refuse(*args, **kwargs):
        raise AssertionError("the stub path constructed a live transport")

    monkeypatch.setattr(execution, "LiveTransport", refuse)
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path),
                              replay_gates_for_test=True)
    assert result["state"] == "in_review"
    assert db.q(conn, "SELECT * FROM quota_state") == [], "a stub reserved capacity"


def test_a_pin_on_an_implemented_provider_with_no_activation_stops_the_run(
        conn, store, project, tmp_path, monkeypatch) -> None:
    _pin_to_gemini(conn)
    wire, built = wire_harness.install(monkeypatch)
    with pytest.raises(runner.RunRefused, match="refused before any transport was constructed"):
        runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    assert built == [] and wire.calls == []


def test_a_provider_this_build_does_not_ship_can_be_driven_through_the_path_in_process(
        conn, project,
                                                                     monkeypatch) -> None:
    """What this proves, and what it does not.

    It proves the execution path has no provider in it: the key below appears nowhere in src/, the
    path serves it because the pin names it and the key is in the implemented set, and the
    reservation, the transport and the settlement are the same ones every call gets.

    It does not prove the row property, and ck66 is right that it cannot: it adds the key to
    ``adapters.IMPLEMENTED`` inside this process, which is a mutation of a production object, so it
    shows that the path can be driven with an extra adapter registered in-process, not that a
    provider can be switched by changing registry and activation data alone. The row property is
    shown in ``tests/test_m2_step10_provider_rows.py``, with two shipped providers and no mutation.
    """
    _pin_to_gemini(conn)
    db.x(conn, "INSERT INTO provider (id, name, allowed_data_classes, terms_url, status) "
               "VALUES ('free-second', 'Second free provider', '{synthetic,public}', "
               "'https://example.invalid', 'active') ON CONFLICT (id) DO NOTHING")
    from conftest import seed_stand_in_terms
    seed_stand_in_terms(conn, "free-second")
    db.x(conn, "INSERT INTO model_registry (id, tier, provider_id, model_id, family, context_tokens, "
               "supports_json_schema, capabilities, enabled, checked_on, terms_reference, "
               "terms_source, terms_checked_on) VALUES "
               "('free-second-v1', 'T1', 'free-second', 'free-second-v1', 'openai-shape', 32000, true, "
               "'{json_schema}', true, '2026-12-08', 'the clause as this test read it', "
               " 'https://example.invalid/model-terms', CURRENT_DATE) "
               "ON CONFLICT (id) DO NOTHING")
    db.x(conn, "UPDATE stage_model_pin SET primary_model_id = 'free-second-v1', "
               "pinned_on = '2026-12-08', record_path = 'docs/00-m0-decisions/02-provider-terms.md', "
               " basis = 'this test moves the pin to free-second-v1 on the same provider, as a model change' "
               "WHERE stage_key = 'requirements' AND role = 'author'")
    monkeypatch.setattr(adapters, "IMPLEMENTED",
                        {**adapters.IMPLEMENTED, "free-second": adapters.GeminiAdapter})
    monkeypatch.setattr("pipe.routed_call.authorization_for", lambda provider_id: _activation("free-second"))
    answer = {"candidates": [{"content": {"parts": [{"text": "{\"summary\": \"ok\"}"}]},
                              "finishReason": "STOP"}],
              "usageMetadata": {"promptTokenCount": 11, "candidatesTokenCount": 7,
                                "totalTokenCount": 18},
              "responseId": "second-provider"}
    wire, _built = wire_harness.install(monkeypatch, answers={
        "https://generativelanguage.googleapis.com/": (200, json.dumps(answer))})
    attempt = _attempt(conn, project)

    outcome = execution.run(conn, attempt=attempt, stage_key="requirements", role="author",
                            project=project, prompt_text=PROMPT)
    assert outcome["decision"]["decision"] == "allowed"
    assert outcome["serving_provider_id"] == "free-second"
    assert outcome["tokens_in"] == 11 and outcome["tokens_out"] == 7
    assert len(wire.calls) == 1
    state = db.q(conn, "SELECT * FROM quota_state WHERE provider_id = 'free-second'")
    assert state and all(row["reserved"] == 0 for row in state), "and it was settled like any other"
    source = "".join(path.read_text(encoding="utf-8")
                     for path in (ROOT / "src" / "pipe").rglob("*.py"))
    assert "free-second" not in source, "the execution path knows no provider by name"


def test_the_reasoning_a_call_reported_is_stored_beside_the_headroom_it_assumed(
        conn, project, monkeypatch) -> None:
    """R9-11 end to end: the detail is read, stored on the attempt, and the headroom the call was
    asked for is on the same row, so the assumption can be checked against the observation."""
    db.x(conn, "INSERT INTO provider (id, name, allowed_data_classes, terms_url, status) "
               "VALUES ('groq', 'Groq', '{synthetic,public}', 'https://example.invalid', 'active') "
               "ON CONFLICT (id) DO NOTHING")
    db.x(conn, "INSERT INTO model_registry (id, tier, provider_id, model_id, family, context_tokens, "
               "supports_json_schema, capabilities, enabled, checked_on, terms_reference, "
               "terms_source, terms_checked_on) VALUES "
               "('groq-oss-v1', 'T1', 'groq', 'openai/gpt-oss-120b-headroom', 'openai-shape', 32000, true, "
               "'{json_schema}', true, '2026-12-08', 'the clause as this test read it', "
               " 'https://example.invalid/model-terms', CURRENT_DATE) "
               "ON CONFLICT (id) DO NOTHING")
    db.x(conn, "UPDATE stage_model_pin SET primary_model_id = 'groq-oss-v1', "
               "pinned_on = '2026-12-08', record_path = 'docs/00-m0-decisions/02-provider-terms.md', "
               " basis = 'this test moves the pin to groq-oss-v1 on the same provider, as a model change' "
               "WHERE stage_key = 'requirements' AND role = 'author'")
    attempt = _attempt(conn, project)
    answer = {"id": "chatcmpl-1",
              "choices": [{"message": {"content": "{\"summary\": \"ok\"}"},
                           "finish_reason": "stop"}],
              "usage": {"prompt_tokens": 11, "completion_tokens": 900, "total_tokens": 911,
                        "completion_tokens_details": {"reasoning_tokens": 300}}}
    wire, _built = wire_harness.install(
        monkeypatch,
        answers={"https://api.groq.com/openai/v1/chat/completions": (200, json.dumps(answer))})
    monkeypatch.setattr("pipe.routed_call.authorization_for", lambda provider_id: _activation("groq"))

    outcome = execution.run(conn, attempt=attempt, stage_key="requirements", role="author",
                            project=project, prompt_text=PROMPT, max_output_tokens=1024)
    assert outcome["reasoning_tokens"] == 300
    assert len(wire.calls) == 1
    row = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt["id"],))
    assert row["reasoning_tokens"] == 300, "what the provider reported is stored on the attempt"
    assert row["reasoning_headroom"] >= row["reasoning_tokens"], (
        "the headroom the call was asked for covers the reasoning it turned out to spend: a "
        "headroom under the observed reasoning would have cut a 1024-token answer")
    assert json.loads(wire.calls[0].body)["max_completion_tokens"] == 1024 + row["reasoning_headroom"], (
        "and the request asked for the answer the stage wanted plus exactly that headroom")


def test_the_runner_holds_no_route_of_its_own() -> None:
    """Mechanically: the runner names no transport, no adapter builder and no quota call."""
    source = (ROOT / "src" / "pipe" / "runner.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    named = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    assert "LiveTransport" not in named
    assert "reserve" not in named and "settle" not in named
    called = {node.func.attr for node in ast.walk(tree)
              if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)}
    assert "run" in called, "the runner calls the execution path"
    assert "call_classified" not in called, "and classifies nothing of its own"


BROWSER_WORKER_SCRIPT = '''import json, sys
from pathlib import Path

args = sys.argv[1:]
out = Path(args[args.index("--out") + 1])
answer = Path(SIDECAR).read_text()
if MODE == "good":
    out.write_text(json.dumps({"text": answer, "complete": True,
                               "page_text": "ChatGPT said: here is the stage answer"}))
else:
    out.write_text(json.dumps({"text": "Sure, here is a poem about the sea.", "complete": True,
                               "page_text": "ChatGPT said: Sure, here is a poem about the sea."}))
'''


def _install_browser_worker(monkeypatch, tmp_path, *, mode: str = "good"):
    """A fake worker that answers in the requirements stage's shape, or refuses to answer in it."""
    from pipe.stubs import StubAgents

    sidecar = tmp_path / "browser-answer.json"
    sidecar.write_text(json.dumps(StubAgents().author_output("requirements")), encoding="utf-8")
    script = tmp_path / "fake-browser-worker"
    script.write_text(BROWSER_WORKER_SCRIPT.replace("SIDECAR", repr(str(sidecar)))
                      .replace("MODE", repr(mode)))
    monkeypatch.setenv("PIPE_BROWSER_WORKER", str(script))
    return script


def test_a_stage_can_be_served_by_the_browser_worker(conn, store, project, tmp_path,
                                                     monkeypatch) -> None:
    """The stage path reaches the worker, and what it records is neither live nor a stub."""
    _install_browser_worker(monkeypatch, tmp_path)

    def refuse(*args, **kwargs):
        raise AssertionError("the browser route constructed a live transport")

    monkeypatch.setattr(execution, "LiveTransport", refuse)
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path),
                              serve_with="browser", replay_gates_for_test=True)
    assert result["state"] == "in_review", "the browser answer did not carry the stage forward"
    assert db.q(conn, "SELECT * FROM quota_state") == [], (
        "the browser route reserved provider capacity for a call that spends nothing")
    # The attempt this asserts about is the author attempt that served the stage, and it is named rather than
    # implied by write order: since the critic pass runs after the attempt it judges, the newest ok attempt is
    # the critic row, which is served by the stub because a critic pass is one. Selecting by kind keeps both
    # assertions below exactly as they were and makes the query say which attempt it is about.
    row = db.q1(conn, "SELECT serving_transport, serving_model_id, serving_provider_id, status "
                      "FROM attempt WHERE status = 'ok' AND kind = 'author' "
                      "ORDER BY started_at DESC LIMIT 1")
    assert row["serving_transport"] == "browser", (
        "a browser-served stage recorded as live would claim an activation and a reservation "
        "that never existed, and as stub would claim the answer was a fixture")
    assert row["serving_provider_id"] == "browser-chat"


def test_the_browser_route_refuses_client_material(conn, store, project, tmp_path,
                                                   monkeypatch) -> None:
    """A confidential project never reaches the page, whatever the run asked for."""
    _install_browser_worker(monkeypatch, tmp_path)
    # project.data_class is immutable in the database, so the guard is exercised where it lives:
    # the route refuses the class it is handed, and no run can hand it another one.
    attempt = {"id": "attempt-not-written", "stage_id": "stage-not-written",
               "provider_id": None, "model_id": None}
    with pytest.raises(execution.routed_call.CallRefused, match="consumer chat page"):
        execution.run_browser(conn, attempt=attempt, stage_key="requirements",
                              project={**project, "data_class": "confidential"},
                              prompt_text="ROLE: author", serve_with="browser")


def test_a_page_that_does_not_answer_in_the_requested_shape_fails_the_stage(
        conn, store, project, tmp_path, monkeypatch) -> None:
    """Not the requested JSON is a failed stage, not a stub that passes and not a quiet retry."""
    _install_browser_worker(monkeypatch, tmp_path, mode="not_json")
    with pytest.raises(runner.RunRefused):
        runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path),
                         serve_with="browser", replay_gates_for_test=True)
    logged = db.q(conn, "SELECT payload_json FROM event_log WHERE type = 'call.failed_detail' "
                        "ORDER BY ts DESC LIMIT 3")
    said = " ".join(json.dumps(row["payload_json"]) for row in logged)
    assert "poem" in said or "not JSON" in said, (
        "the failure has to carry what the page actually said, or there is nothing to read: "
        f"{said[:400]}")
    row = db.q1(conn, "SELECT status FROM attempt ORDER BY started_at DESC LIMIT 1")
    assert row["status"] != "ok", "a page that did not answer the question completed the attempt"
