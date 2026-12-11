"""M2 step 5, kept in force by M2 step 10: authorization first, transport second.

A stage may execute with no live provider; a provider may not execute without authorization, and
since step 10 it may not execute without a quota reservation either. These tests prove the order
through the single execution path: the decision is written against the attempt, a refusal raises,
and no transport is constructed and no provider call is made on the refusing paths. The positive
path substitutes the authorization resolver and the wire, so no synthetic authorization is ever
passed into a production function.
"""
from __future__ import annotations

import ast
import http.server
import inspect
import json
import socket
import threading
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

import pytest
import wire_harness

from pipe import activation, adapters, db, execution, failures, paths, projects, quota, routed_call, runner
from pipe.adapters import transport as transport_mod
from pipe.adapters.base import PreparedRequest, RedirectRefused, Request, TransportError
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
PROMPT = "ROLE\nYou are a stage author. Answer only in the given schema.\n"
AUTHORIZATION_PARAMETERS = {"activation", "authorisation", "authorization", "act", "auth"}
SUPPLIED_MECHANISMS = {"transport", "transport_factory", "adapter", "adapter_build",
                       "reservation", "factory", "build", "wire"}


def _attempt(conn, project) -> dict:
    stage = projects.stage_row(conn, project["id"], "requirements")
    attempt_id = stable_id("attempt", project["id"], "boundary", str(datetime.now()))
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES (%s, %s, 1, 0, 'author', 'T1', 'local-stub', 'stub-author-v1', 'p', 'i', %s, 'parked')
        """, (attempt_id, stage["id"], attempt_id))
    return db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))


def _pin_to_gemini(conn) -> None:
    """An implemented provider is the only way to reach the live branch of the path."""
    db.x(conn, "INSERT INTO provider (id, name, allowed_data_classes, terms_url, status) "
               "VALUES ('gemini', 'Gemini', '{synthetic,public}', 'https://example.invalid', 'proposed') "
               "ON CONFLICT (id) DO NOTHING")
    from conftest import seed_stand_in_terms
    seed_stand_in_terms(conn, "gemini")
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


def _activation(provider: str = "gemini") -> activation.Activation:
    return activation.Activation(provider=provider, activated_on="2026-12-07",
                                 record_path="synthetic-test-record", record_sha256="0" * 64,
                                 decision_quote="synthetic", commit="0" * 40)


def test_a_stub_stage_executes_without_a_live_provider(conn, store, project, tmp_path) -> None:
    """The stage path runs without a live provider. The allowlist is whatever the owner
    committed, and the run neither adds an entry to it nor removes one."""
    allowlist = paths.ROOT / activation.ALLOWLIST_PATH
    before = activation.entries_at(paths.ROOT)
    before_text = allowlist.read_text(encoding="utf-8")
    result = runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))
    assert result["state"] == "in_review"
    assert activation.entries_at(paths.ROOT) == before, "the run touched the committed allowlist"
    assert allowlist.read_text(encoding="utf-8") == before_text, \
        "the run wrote to the allowlist in the working tree"


def test_a_live_call_with_no_activation_refuses_before_construction(conn, project,
                                                                   monkeypatch) -> None:
    _pin_to_gemini(conn)
    attempt = _attempt(conn, project)
    wire, built = wire_harness.install(monkeypatch)

    with pytest.raises(routed_call.CallRefused, match="refused before any transport was constructed"):
        execution.run(conn, attempt=attempt, stage_key="requirements", role="author",
                      project=project, prompt_text=PROMPT)
    assert built == [], "no adapter was built"
    assert wire.calls == [], "no provider call was made"
    decision = db.q1(conn, "SELECT * FROM routing_decision WHERE attempt_id = %s", (attempt["id"],))
    assert decision["decision"] == "refused"
    assert "no provider is activated" in decision["reason"]


def test_a_missing_activation_entry_is_refused_by_the_allowlist_itself() -> None:
    with pytest.raises(activation.ActivationRefused):
        activation.require_activated(paths.ROOT, "gemini")


def test_an_authorization_for_another_provider_refuses_before_construction(
        conn, project, monkeypatch) -> None:
    """The resolver is substituted, not the production function: nothing is passed in."""
    _pin_to_gemini(conn)
    attempt = _attempt(conn, project)
    wire, built = wire_harness.install(monkeypatch)
    monkeypatch.setattr(routed_call, "authorization_for", lambda provider_id: _activation("openrouter"))

    with pytest.raises(routed_call.CallRefused, match="refused before any transport was constructed"):
        execution.run(conn, attempt=attempt, stage_key="requirements", role="author",
                      project=project, prompt_text=PROMPT)
    assert built == []
    assert wire.calls == []
    decision = db.q1(conn, "SELECT * FROM routing_decision WHERE attempt_id = %s", (attempt["id"],))
    assert decision["decision"] == "refused"
    assert "names 'gemini', and the activated provider is 'openrouter'" in decision["reason"]


def test_the_authorized_path_dials_once_and_settles_its_reservation(conn, project,
                                                                   monkeypatch) -> None:
    """The only positive path: the resolver and the wire are substituted in this test, nothing else."""
    _pin_to_gemini(conn)
    # The use-time gate resolves activation too, so the substitution has to reach it as well.
    monkeypatch.setattr("pipe.usability.activation_mod.require_activated",
                        lambda root, provider_id: _activation(provider_id))
    attempt = _attempt(conn, project)
    case = json.loads((paths.fixtures_dir() / "adapters" / "gemini.json").read_text())["cases"]["valid"]
    url = adapters.build("gemini").prepare(REQUEST).url.split("/v1beta/")[0] + "/"
    wire, built = wire_harness.install(
        monkeypatch, answers={url: (case["status"], json.dumps(case["body"]))})
    monkeypatch.setattr(routed_call, "authorization_for", lambda provider_id: _activation("gemini"))

    outcome = execution.run(conn, attempt=attempt, stage_key="requirements", role="author",
                            project=project, prompt_text=PROMPT)
    assert len(built) == 1, "the authorized path builds exactly one adapter"
    assert len(wire.calls) == 1, "and dials exactly once"
    assert outcome["decision"]["decision"] == "allowed"
    assert outcome["serving_transport"] == "live"
    assert outcome["response"].usage.status == "valid"
    state = db.q(conn, "SELECT * FROM quota_state WHERE provider_id = 'gemini'")
    assert state, "the reservation was written"
    assert all(row["reserved"] == 0 for row in state), "and settled, not left holding capacity"
    tokens = [row for row in state if row["window_kind"] in quota.WINDOWS]
    assert tokens, "the token windows were the ones reserved against"
    assert all(row["used"] == outcome["tokens_in"] + outcome["tokens_out"] for row in tokens)
    requests = [row for row in state if row["window_kind"] in quota.REQUEST_WINDOWS]
    assert requests, "a request is counted in a window of its own (R9-6)"
    assert all(row["used"] == 1 for row in requests), "one dial, one request"
    row = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt["id"],))
    assert row["tokens_estimated_in"] is not None, "the estimate was recorded before the call"


def test_no_production_callable_accepts_a_caller_supplied_authorization_or_wire() -> None:
    """The property, stated as a property rather than one case at a time.

    Every function defined in pipe.execution and pipe.routed_call is inspected: none may take an
    authorization, a transport, a factory, an adapter or a reservation from its caller. That is what
    makes the single execution path a boundary rather than a convention.
    """
    for module in (execution, routed_call):
        functions = {name: member for name, member in inspect.getmembers(module, inspect.isfunction)
                     if member.__module__ == module.__name__}
        assert functions, f"{module.__name__} defines functions to inspect"
        for name, function in functions.items():
            parameters = set(inspect.signature(function).parameters)
            assert not (parameters & AUTHORIZATION_PARAMETERS), \
                f"{module.__name__}.{name} accepts a caller-supplied authorization"
            assert not (parameters & SUPPLIED_MECHANISMS), \
                f"{module.__name__}.{name} accepts a caller-supplied mechanism: " \
                f"{parameters & SUPPLIED_MECHANISMS}"


def test_the_production_entry_point_cannot_be_handed_an_authorization(conn, project) -> None:
    attempt = _attempt(conn, project)
    with pytest.raises(TypeError):
        execution.run(conn, attempt=attempt, stage_key="requirements", role="author",
                      project=project, prompt_text=PROMPT, activation=object())


def test_one_function_in_the_production_tree_constructs_a_live_transport() -> None:
    """The invariant, mechanically: one construction site, in the execution path, and no other."""
    sites: list[str] = []
    for path in sorted((ROOT / "src").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for child in ast.walk(node):
                if isinstance(child, ast.Call) and getattr(child.func, "id", None) == "LiveTransport":
                    sites.append(f"{path.relative_to(ROOT)}:{node.name}")
    assert {site.split(":")[0] for site in sites} == {"src/pipe/execution.py"}, sites
    assert "src/pipe/execution.py:_authorized_call" in sites, sites


def _opener_that_raises(failure):
    """The transport builds its own opener since 591a65a, so the failure is injected where it dials."""
    class _Opener:
        def open(self, request, timeout=None):
            return failure(request, timeout)
    return lambda *handlers: _Opener()


def test_the_phase_of_a_failed_call_is_set_where_the_call_is_made(monkeypatch) -> None:
    """A retry may only happen when the call provably never left, so the phase is recorded by the
    one function that dials rather than guessed later by the classifier."""
    prepared = PreparedRequest("https://example.invalid/v1/chat", {}, b"{}")

    def refused(*args, **kwargs):
        raise urllib.error.URLError(ConnectionRefusedError(111, "Connection refused"))

    monkeypatch.setattr(urllib.request, "build_opener", _opener_that_raises(refused))
    with pytest.raises(TransportError) as connect:
        transport_mod._send(prepared, 5.0)
    assert connect.value.status is None
    assert connect.value.phase == "connect", "nothing was sent, so a retry cannot spend a second time"

    def unresolvable(*args, **kwargs):
        raise urllib.error.URLError(socket.gaierror(-2, "Name or service not known"))

    monkeypatch.setattr(urllib.request, "build_opener", _opener_that_raises(unresolvable))
    with pytest.raises(TransportError) as dns:
        transport_mod._send(prepared, 5.0)
    assert dns.value.phase == "connect", "a name that does not resolve sent nothing either"

    def timed_out(*args, **kwargs):
        raise urllib.error.URLError(TimeoutError("the read timed out"))

    monkeypatch.setattr(urllib.request, "build_opener", _opener_that_raises(timed_out))
    with pytest.raises(TransportError) as read:
        transport_mod._send(prepared, 5.0)
    assert read.value.status is None
    assert read.value.phase == "read", "no answer came back in time, so the provider may have read it"

    def reset(*args, **kwargs):
        raise urllib.error.URLError(ConnectionResetError(104, "Connection reset by peer"))

    monkeypatch.setattr(urllib.request, "build_opener", _opener_that_raises(reset))
    with pytest.raises(TransportError) as unknown:
        transport_mod._send(prepared, 5.0)
    assert unknown.value.phase == "unknown", "a half-written body is not proof nothing was sent"


def test_a_redirect_is_refused_and_its_target_is_never_requested() -> None:
    """A redirect is a second destination, and this transport is bound to one.

    A real loopback server answers 302 and would answer 200 at the target. The refusal must be the
    typed RedirectRefused the guard raises, and the target must never be requested: the point of the
    guard is that the bytes do not travel to a host nobody named.

    tests/test_adapters.py holds the same refusal a second time, deliberately: see the note above
    its redirect tests for why both are kept.
    """
    requested: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self._record_and_answer()

        def do_GET(self):
            # a followed redirect arrives here as a GET, because urllib turns a redirected POST
            # into one: the record has to see it or the count cannot catch the second destination
            self._record_and_answer()

        def _record_and_answer(self):
            requested.append(f"{self.command} {self.path}")
            if self.path == "/v1/chat":
                self.send_response(302)
                self.send_header("Location", f"http://127.0.0.1:{self.server.server_address[1]}/elsewhere")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Length", "11")
            self.end_headers()
            self.wfile.write(b'{"ok": true}')

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        prepared = PreparedRequest(f"http://127.0.0.1:{port}/v1/chat", {}, b"{}")
        refusal: RedirectRefused | None = None
        try:
            transport_mod._send(prepared, 5.0)
        except RedirectRefused as error:
            refusal = error
    finally:
        server.shutdown()
        server.server_close()
    # the request log is asserted first, and it records the method too: a followed redirect
    # arrives as a GET, so a count of POSTs alone would pass in exactly the case this test exists
    # to catch
    assert requested == ["POST /v1/chat"], f"the redirect target was requested: {requested}"
    assert refusal is not None, "the call returned an answer instead of refusing the redirect"
    assert refusal.phase == "read", (
        "a 302 is an answer: the bytes left the process, so the refusal must not claim that "
        "nothing was sent, and only phase connect is retry-safe")
    assert "redirect to" in str(refusal), str(refusal)
    assert "/elsewhere" in str(refusal), str(refusal)
    # the refusal must be survivable: classified, held, and never raised as an escape
    # identity, not category: a generic ambiguous_timeout is also held, so asserting "held"
    # would pass whether or not the redirect branch ran. The error_class and the reason are
    # what only this branch can produce.
    outcome = failures.classify(refusal)
    assert outcome.error_class == "redirect_refused", outcome
    assert "redirect" in outcome.reason, outcome.reason
    # the transition fields the state graph needs, which must match the generic branch
    assert outcome.attempt_status == "ambiguous", outcome
    assert outcome.retry_policy == "held", outcome
    assert outcome.stage_state == "waiting_reconciliation", outcome
