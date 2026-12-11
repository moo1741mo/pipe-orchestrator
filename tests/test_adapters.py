"""M2 step 2: the adapter contract, the three adapters, and what a dormant one cannot do.

The recorded answers in fixtures/adapters/ are built to each provider's documented shape.
They are not captured from a live call: step 10 is the only step that may call a provider,
and nothing in this file dials one. The one socket this file opens is a loopback server the
redirect tests start themselves, which never leaves the machine and answers with a redirect
so the transport's refusal can be observed rather than assumed.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import socket
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from types import ModuleType
from urllib.parse import urlsplit

import pytest

from pipe import adapters, budget, router
from pipe.adapters import (
    AdapterError,
    DormantAdapter,
    FixtureTransport,
    ImpossibleUsage,
    LiveTransport,
    MalformedResponse,
    Request,
    TransportError,
    TruncatedCompletion,
    Usage,
)
from pipe.adapters.base import PreparedRequest, RedirectRefused, WireAnswer

ROOT = Path(__file__).resolve().parents[1]
PROVIDERS = ["gemini", "groq", "openrouter"]

REQUEST = Request(
    model_id="test-model-v1",
    system_prompt="You are a stage author. Answer only in the given schema.",
    context='{"prd": "a synthetic requirements document"}',
    response_schema={"type": "object", "properties": {"summary": {"type": "string"}},
                     "required": ["summary"], "additionalProperties": False},
    max_output_tokens=256,
)


@dataclass(frozen=True)
class FakeActivation:
    provider: str
    commit: str = "0" * 40


def _case(provider: str, case: str) -> tuple[int, str]:
    data = json.loads((ROOT / "fixtures" / "adapters" / f"{provider}.json").read_text())
    answer = data["cases"][case]
    body = answer["body"]
    return int(answer["status"]), body if isinstance(body, str) else json.dumps(body)


def _adapter_with(provider: str, case: str) -> tuple[adapters.Adapter, str]:
    """An adapter whose transport answers the recorded case for the URL it would really use."""
    adapter = adapters.build(provider)
    url = adapter.prepare(REQUEST).url
    status, body = _case(provider, case)
    adapter.transport = FixtureTransport({url: (status, body)})
    return adapter, url


# --- the contract -------------------------------------------------------------

def _strings(value):
    """Every string anywhere in the request body, so an escaped copy still counts."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


@pytest.mark.parametrize("provider", PROVIDERS)
def test_each_adapter_sends_the_schema_the_system_prompt_and_the_context(provider: str) -> None:
    prepared = adapters.build(provider).prepare(REQUEST)
    body = prepared.body_json()
    carried = list(_strings(body))
    assert REQUEST.system_prompt in carried
    assert REQUEST.context in carried
    assert any("summary" in text for text in carried), "the response schema must travel"
    assert provider in prepared.url or "openai" in prepared.url or "googleapis" in prepared.url


@pytest.mark.parametrize("provider", PROVIDERS)
def test_a_valid_answer_is_parsed_and_its_usage_is_valid(provider: str) -> None:
    adapter, _ = _adapter_with(provider, "valid")
    response = adapter.call(REQUEST)
    assert response.parsed == {"summary": "ok"}
    assert response.usage.status == Usage.VALID
    assert response.usage.input_tokens and response.usage.output_tokens
    assert response.provider_request_id


@pytest.mark.parametrize("provider", PROVIDERS)
def test_the_context_pack_hash_is_the_hash_of_the_bytes_the_transport_received(
        provider: str) -> None:
    adapter, _ = _adapter_with(provider, "valid")
    response = adapter.call(REQUEST)
    sent = adapter.transport.calls[0]
    assert hashlib.sha256(sent.body).hexdigest() == response.context_pack_hash
    assert sent.body == adapter.prepare(REQUEST).body, "the hash covers the body that was sent"


@pytest.mark.parametrize("provider", PROVIDERS)
def test_a_change_in_the_context_changes_the_hash(provider: str) -> None:
    adapter = adapters.build(provider)
    first = adapter.prepare(REQUEST).context_pack_hash
    other = Request(model_id=REQUEST.model_id, system_prompt=REQUEST.system_prompt,
                    context=REQUEST.context + " ", response_schema=REQUEST.response_schema)
    assert adapter.prepare(other).context_pack_hash != first


@pytest.mark.parametrize("provider", PROVIDERS)
def test_a_malformed_answer_is_refused(provider: str) -> None:
    adapter, _ = _adapter_with(provider, "malformed")
    with pytest.raises(MalformedResponse):
        adapter.call(REQUEST)


@pytest.mark.parametrize("provider", PROVIDERS)
def test_an_answer_with_no_usage_is_missing_not_zero(provider: str) -> None:
    adapter, _ = _adapter_with(provider, "missing_usage")
    response = adapter.call(REQUEST)
    assert response.usage.status == Usage.MISSING
    assert response.usage.input_tokens is None and response.usage.output_tokens is None
    assert response.parsed == {"summary": "ok"}, "a missing report does not spoil the answer"


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize("case", ["impossible_negative", "impossible_total"])
def test_impossible_usage_is_refused_and_the_answer_is_not_returned(provider: str,
                                                                    case: str) -> None:
    adapter, _ = _adapter_with(provider, case)
    with pytest.raises(ImpossibleUsage):
        adapter.call(REQUEST)


def test_an_answer_with_no_candidate_or_choice_is_malformed() -> None:
    for provider, case in (("gemini", "no_candidates"), ("groq", "no_choices"),
                           ("openrouter", "no_choices")):
        adapter, _ = _adapter_with(provider, case)
        with pytest.raises(MalformedResponse):
            adapter.call(REQUEST)


def test_an_http_error_is_a_transport_error_not_a_malformed_answer() -> None:
    adapter, _ = _adapter_with("groq", "http_error")
    with pytest.raises(TransportError):
        adapter.call(REQUEST)


def test_usage_that_is_not_valid_cannot_carry_counts() -> None:
    with pytest.raises(ValueError):
        Usage(status=Usage.MISSING, input_tokens=0)
    with pytest.raises(ValueError):
        Usage(status=Usage.VALID, input_tokens=None, output_tokens=3)


# --- dormancy ----------------------------------------------------------------

@pytest.mark.parametrize("provider", PROVIDERS)
def test_a_dormant_adapter_has_no_transport_and_refuses_with_its_own_type(provider: str) -> None:
    """The claim, stated as what can be checked: no transport exists, and the call refuses typed.

    This test used to block a socket and call itself a no-dial test. Removing the socket refusal
    left it green, because a dormant adapter has nothing to dial with and refuses before any dial:
    the patch could not fail, so it proved nothing. There is also no path in this design where a
    transport exists while the adapter is dormant, because LiveTransport refuses to be constructed
    without an activation, so the no-dial claim is dropped rather than decorated. What is asserted
    is the state (no transport, before and after the refusal) and the type of the refusal.
    """
    adapter = adapters.build(provider)
    assert adapter.transport is None
    with pytest.raises(DormantAdapter):
        adapter.call(REQUEST)
    assert adapter.transport is None, "a refused call must not have built a transport"


def test_a_live_transport_cannot_be_constructed_without_an_activation() -> None:
    with pytest.raises(DormantAdapter):
        LiveTransport(activation=None)


def test_a_live_transport_refuses_to_exist_unless_the_process_opted_in(monkeypatch) -> None:
    """Opt-in by construction: without the flag there is no object, so no call can be made.

    A suite that runs a stage with a live pin reached a real provider once and was rejected at
    authentication. The fix is not "do not do that", it is that the object cannot exist, because
    an accidental live call spends the owner's quota and sends content to a provider.
    """
    monkeypatch.delenv("PIPE_ALLOW_LIVE_PROVIDER", raising=False)
    with pytest.raises(DormantAdapter, match="PIPE_ALLOW_LIVE_PROVIDER"):
        LiveTransport(activation=object(), reservation=object())


def test_the_opt_in_alone_does_not_make_a_live_transport(monkeypatch) -> None:
    """The opt-in permits construction; the activation and the reservation still have to hold."""
    monkeypatch.setenv("PIPE_ALLOW_LIVE_PROVIDER", "1")
    with pytest.raises(DormantAdapter, match="needs an activation"):
        LiveTransport(activation=None, reservation=object())


def test_an_activation_for_another_provider_does_not_authorise_this_adapter() -> None:
    with pytest.raises(AdapterError):
        adapters.build("groq", activation=FakeActivation(provider="gemini"))


def test_an_activated_provider_still_gets_no_transport_from_build() -> None:
    """Activation is permission to use a provider. Permission is not a reservation.

    Since step 10 ``build`` attaches nothing, with or without an activation: the transport is
    constructed by the execution path, after the reservation exists, and it refuses to exist
    without one. This test holds the first half of that; the second half is in
    test_m2_step10_execution_path.py, against the real class.
    """
    adapter = adapters.build("gemini", activation=FakeActivation(provider="gemini"))
    assert adapter.transport is None
    assert isinstance(adapter, adapters.Adapter)


# --- orchestration independence ----------------------------------------------

def test_the_router_imports_and_routes_with_the_adapter_package_emptied(monkeypatch) -> None:
    empty = ModuleType("pipe.adapters")
    monkeypatch.setitem(sys.modules, "pipe.adapters", empty)
    reloaded = importlib.reload(importlib.import_module("pipe.router"))
    try:
        assert reloaded.adapter_key({"provider_id": "gemini"}) == "gemini"
        with pytest.raises(reloaded.RoutingRefused):
            reloaded.adapter_for({"provider_id": "gemini"}, None)
    finally:
        monkeypatch.undo()
        importlib.reload(importlib.import_module("pipe.router"))


def test_no_provider_name_appears_in_orchestration_modules() -> None:
    source = Path(__file__).resolve().parents[1] / "src" / "pipe"
    offenders = {}
    for path in sorted(source.glob("*.py")):
        text = path.read_text(encoding="utf-8").lower()
        hits = [name for name in PROVIDERS if name in text]
        if hits:
            offenders[path.name] = hits
    assert offenders == {}, f"provider names in orchestration: {offenders}"


def test_disabling_one_adapter_leaves_the_others_routable(monkeypatch) -> None:
    without_groq = {key: value for key, value in adapters.IMPLEMENTED.items() if key != "groq"}
    monkeypatch.setattr(adapters, "IMPLEMENTED", without_groq)
    with pytest.raises(AdapterError):
        adapters.build("groq")
    for provider in ("gemini", "openrouter"):
        adapter = router.adapter_for({"provider_id": provider},
                                     FakeActivation(provider=provider))
        assert adapter.provider_key == provider


def test_the_router_refuses_a_provider_that_is_not_the_activated_one() -> None:
    with pytest.raises(router.RoutingRefused):
        router.adapter_for({"provider_id": "groq"}, FakeActivation(provider="gemini"))
    with pytest.raises(router.RoutingRefused):
        router.adapter_for({"provider_id": "groq"}, None)
    with pytest.raises(router.RoutingRefused):
        router.adapter_for({"provider_id": ""}, FakeActivation(provider="groq"))


def test_the_whole_suite_in_this_file_runs_without_a_socket(monkeypatch) -> None:
    """Every provider, the valid case, with sockets forbidden: the fixtures are the network.

    The refusal below is a tripwire on the path this test exercises, adapter.call(REQUEST), with
    nothing refusing by type ahead of it: a change that made a fixture adapter dial would fire it.
    That is what distinguishes it from the refusal removed from the dormancy test, which sat beside
    pytest.raises(DormantAdapter) and restated a refusal that happens strictly before any dial, so
    it could not fail. This one can fail here even though no dial can succeed here.

    Scope limit, stated rather than implied: it guards socket.socket, which is the only dial path
    this build has. A dial through os.open on a unix socket, or through a subprocess, would not
    trip it.
    """
    def refuse(*args, **kwargs):
        raise AssertionError("the test suite opened a socket")

    monkeypatch.setattr(socket, "socket", refuse)
    for provider in PROVIDERS:
        adapter, _ = _adapter_with(provider, "valid")
        assert adapter.call(REQUEST).parsed == {"summary": "ok"}


CUT_ANSWER = '{"summary": "a summary that stops mid'


def _cut_body(provider: str, finish_reason: str) -> dict:
    """A completion the provider itself says it stopped writing, in that provider's shape."""
    if provider == "gemini":
        return {"candidates": [{"content": {"parts": [{"text": CUT_ANSWER}]},
                                "finishReason": finish_reason}]}
    return {"choices": [{"message": {"content": CUT_ANSWER}, "finish_reason": finish_reason}]}


def _cut_body_with_usage(provider: str, finish_reason: str) -> dict:
    """The same cut body, but with the usage the provider reports for the call it cut short."""
    body = _cut_body(provider, finish_reason)
    if provider == "gemini":
        body["usageMetadata"] = {"promptTokenCount": 1000, "candidatesTokenCount": 600,
                                 "totalTokenCount": 1600}
    else:
        body["usage"] = {"prompt_tokens": 1000, "completion_tokens": 600, "total_tokens": 1600,
                         "completion_tokens_details": {"reasoning_tokens": 500}}
    return body


def test_a_cut_completion_reports_what_it_spent_before_it_is_raised() -> None:
    """R9-12: the failed call is a measurement. The usage is parsed before the class is raised,
    because the cut attempt's own row has to record how much reasoning it needed."""
    for provider, cut in [("gemini", "MAX_TOKENS"), ("groq", "length"), ("openrouter", "length")]:
        adapter = adapters.build(provider)
        prepared = adapter.prepare(REQUEST)
        wire = WireAnswer(status=200, raw=json.dumps(_cut_body_with_usage(provider, cut)),
                          headers={})
        with pytest.raises(TruncatedCompletion) as caught:
            adapter.parse(prepared, wire)
        usage = caught.value.usage
        assert usage is not None, f"{provider}: a cut call that reported usage must keep it"
        assert usage.status == Usage.VALID
        assert (usage.input_tokens, usage.output_tokens) == (1000, 600)
        if provider != "gemini":
            assert usage.reasoning_tokens == 500, (
                f"{provider}: the thinking the cut call billed is what sizes the retry")


@pytest.mark.parametrize("provider,cut,whole", [
    ("gemini", "MAX_TOKENS", "STOP"),
    ("groq", "length", "stop"),
    ("openrouter", "length", "stop"),
])
def test_a_completion_cut_at_the_budget_is_its_own_class(provider: str, cut: str,
                                                         whole: str) -> None:
    """The same cut body is a truncation or a malformed answer depending on what the provider said,
    so the class comes from finish_reason and not from the text failing to parse."""
    adapter = adapters.build(provider)
    prepared = adapter.prepare(REQUEST)
    wire = WireAnswer(status=200, raw=json.dumps(_cut_body(provider, cut)), headers={})
    with pytest.raises(TruncatedCompletion):
        adapter.parse(prepared, wire)

    wire = WireAnswer(status=200, raw=json.dumps(_cut_body(provider, whole)), headers={})
    with pytest.raises(MalformedResponse) as caught:
        adapter.parse(prepared, wire)
    assert not isinstance(caught.value, TruncatedCompletion), (
        "an answer that claims to be finished is a format failure, not a truncation")


def test_a_stage_effort_reaches_the_wire_only_when_the_stage_declares_one() -> None:
    """R9-10: the effort is a stage decision, and a body without one is what the provider defaults."""
    adapter = adapters.build("groq")
    asked = json.loads(adapter.prepare(replace(REQUEST, reasoning_effort="low")).body)
    assert asked["reasoning_effort"] == "low"
    plain = json.loads(adapter.prepare(REQUEST).body)
    assert "reasoning_effort" not in plain


def test_an_effort_the_family_does_not_accept_is_refused_before_the_call() -> None:
    assert budget.validate_effort("openai/gpt-oss-120b", "low") == "low"
    with pytest.raises(ValueError) as caught:
        budget.validate_effort("openai/gpt-oss-120b", "extreme")
    assert "low, medium, high" in str(caught.value), (
        "the refusal names what the family does accept")
    assert budget.validate_effort("stub-author-v1", "low") is None, (
        "a model that takes no effort has none to send")


def _answer_with_usage(usage: dict | None) -> dict:
    body: dict = {"id": "chatcmpl-1",
                  "choices": [{"message": {"content": '{"summary": "ok"}'},
                               "finish_reason": "stop"}]}
    if usage is not None:
        body["usage"] = usage
    return body


def test_the_reasoning_a_call_reported_is_read_from_the_usage_detail() -> None:
    """R9-11: thinking is billed inside completion_tokens, so that detail is the only measurement."""
    adapter = adapters.build("groq")
    body = _answer_with_usage({"prompt_tokens": 11, "completion_tokens": 900, "total_tokens": 911,
                               "completion_tokens_details": {"reasoning_tokens": 300}})
    response = adapter.parse(adapter.prepare(REQUEST),
                             WireAnswer(status=200, raw=json.dumps(body), headers={}))
    assert response.usage.reasoning_tokens == 300


def test_a_usage_block_without_the_detail_reports_no_reasoning() -> None:
    """Absent is not zero: a provider that says nothing leaves the measurement unknown."""
    adapter = adapters.build("groq")
    body = _answer_with_usage({"prompt_tokens": 11, "completion_tokens": 12, "total_tokens": 23})
    response = adapter.parse(adapter.prepare(REQUEST),
                             WireAnswer(status=200, raw=json.dumps(body), headers={}))
    assert response.usage.reasoning_tokens is None


def test_a_reasoning_count_larger_than_the_completion_it_belongs_to_is_refused() -> None:
    with pytest.raises(ValueError):
        Usage(status=Usage.VALID, input_tokens=1, output_tokens=10, reasoning_tokens=11)


def _shipped_network_provider_ids() -> list[str]:
    """Every provider in the shipped registry that could reach the network, read from the file.

    Driven off the registry rather than a list written here: a fourth network provider added to
    the fixture is covered by these tests the moment it lands, instead of being allowed by default.
    """
    data = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "registry.json")
                      .read_text(encoding="utf-8"))
    return sorted({row["id"] for row in data["providers"] if not row["id"].startswith("local-")})


def test_every_network_provider_the_registry_lists_is_refused_without_the_opt_in(monkeypatch) -> None:
    from types import SimpleNamespace

    monkeypatch.delenv("PIPE_ALLOW_LIVE_PROVIDER", raising=False)
    providers = _shipped_network_provider_ids()
    assert providers, "the shipped registry lists no network provider, so this proves nothing"
    for provider in providers:
        activation = SimpleNamespace(provider=provider, commit="0" * 40)
        reservation = SimpleNamespace(provider_id=provider)
        with pytest.raises(DormantAdapter, match="PIPE_ALLOW_LIVE_PROVIDER"):
            LiveTransport(activation=activation, reservation=reservation)


def test_every_network_provider_is_refused_with_the_opt_in_and_no_credential(monkeypatch) -> None:
    """The wall that holds when the variable is set in-process: a key cannot be forged.

    With the opt-in set, a transport for a provider that declares a credential variable and has no
    value in this process does not exist, so the suite cannot dial a provider it holds no key for.
    """
    from types import SimpleNamespace

    monkeypatch.setenv("PIPE_ALLOW_LIVE_PROVIDER", "1")
    for provider in _shipped_network_provider_ids():
        activation = SimpleNamespace(provider=provider, commit="0" * 40)
        reservation = SimpleNamespace(provider_id=provider)
        with pytest.raises(DormantAdapter, match="no such credential"):
            LiveTransport(activation=activation, reservation=reservation,
                          endpoint="https://example.invalid/v1/chat",
                          credential_env="GROQ_API_KEY")


def test_an_unbound_network_construction_is_refused(monkeypatch) -> None:
    """A transport that names no destination and no credential is not a transport for a provider."""
    from types import SimpleNamespace

    monkeypatch.setenv("PIPE_ALLOW_LIVE_PROVIDER", "1")
    for provider in _shipped_network_provider_ids():
        activation = SimpleNamespace(provider=provider, commit="0" * 40)
        reservation = SimpleNamespace(provider_id=provider)
        with pytest.raises(DormantAdapter, match="names no endpoint"):
            LiveTransport(activation=activation, reservation=reservation)


# --- redirects over a real socket ------------------------------------------------
# A redirect is a second destination and the transport is bound to one. Two claims are held
# here and they are different: the redirect is refused rather than followed, and the refusal
# is classified as ambiguous and held rather than retried. The second is the one that costs
# the owner money if it is wrong, so the server counts the requests it receives.
#
# tests/test_m2_step5_transport_boundary.py holds the same refusal over its own loopback
# server and is the superset: it also checks the refusal's phase and message. Both are kept on
# purpose, because one duplicate is cheaper than another tree move. Neither may be weakened;
# if either goes, it goes together with the other.

def _redirecting_server(location: str = "/elsewhere"):
    """A loopback server that answers every request with a redirect and records it.

    The record carries the method as well as the path, because urllib turns a redirected POST
    into a GET: a counter that watched only POST could not see the second destination being
    dialled, and the count would pass in exactly the case it exists to catch.
    """
    import http.server
    import threading

    seen: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def _answer_with_a_redirect(self) -> None:
            seen.append(f"{self.command} {self.path}")
            if self.path == location:
                # the destination answers, so a followed redirect is one extra request and not a
                # loop: the count then reads as the second destination rather than as a repeat
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")
                return
            self.send_response(302)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_POST(self) -> None:
            self._answer_with_a_redirect()

        def do_GET(self) -> None:
            self._answer_with_a_redirect()

        def log_message(self, *args: object) -> None:  # keep the test output quiet
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, seen, thread


def test_a_redirect_is_refused_and_the_second_destination_is_never_dialled():
    from pipe.adapters import transport as transport_module

    server, seen, thread = _redirecting_server()
    try:
        port = server.server_address[1]
        prepared = PreparedRequest(url=f"http://127.0.0.1:{port}/v1/answer",
                                   headers={"content-type": "application/json"}, body=b"{}")
        refusal: RedirectRefused | None = None
        try:
            transport_module._send(prepared, 5.0)
        except RedirectRefused as error:
            refusal = error
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    # the count is asserted before the refusal, and it records every method: with the guard
    # removed the redirect is followed, the second destination shows up here, and this is the
    # line that fails instead of a bare "did not raise"
    assert seen == ["POST /v1/answer"], f"the second destination was dialled: the server saw {seen}"
    assert refusal is not None, "the call returned an answer instead of refusing the redirect"
    assert "does not follow it" in str(refusal), str(refusal)


def test_a_refused_redirect_is_held_for_reconciliation_not_retried():
    from pipe import failures

    answer = failures.classify(RedirectRefused("a redirect was refused"))
    assert answer.error_class == "redirect_refused"
    assert answer.retry_policy == "held"
    assert answer.attempt_status == "ambiguous"
    assert answer.stage_state == "waiting_reconciliation"


# Every shipped adapter is bound to one host and authenticates from one named variable. Both are
# read from the adapter by ``execution`` to build the transport, so an adapter that declares
# neither is a provider whose transport is refused as unbound, and one that declares the wrong
# host is a provider that sends its key to somebody else's machine.
DECLARED = {
    "groq": ("https://api.groq.com/openai/v1/chat/completions", "GROQ_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1/chat/completions", "OPENROUTER_API_KEY"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/models", "GEMINI_API_KEY"),
}


def test_each_shipped_adapter_declares_its_own_host_and_its_own_credential() -> None:
    """The endpoint and the credential variable an adapter declares are the ones execution binds.

    The comparison is against the literal this test carries, not against the adapter's own
    constant, so pointing an adapter at another provider's host fails here rather than passing
    because both sides moved together.
    """
    for provider, (endpoint, credential_env) in DECLARED.items():
        adapter = adapters.build(provider)
        assert getattr(adapter, "endpoint", None) == endpoint, (
            f"{provider} declares no endpoint or the wrong one; execution would bind its "
            "transport to nothing or to another host")
        assert getattr(adapter, "credential_env", None) == credential_env, (
            f"{provider} does not name the variable it authenticates from")
        assert urlsplit(adapter.endpoint).scheme == "https"


def test_a_declared_endpoint_is_what_binds_the_transport(monkeypatch) -> None:
    """A shipped adapter's declared endpoint produces a bound transport, not an unbound refusal.

    This is the half that would have caught an adapter with no endpoint attribute at all: the
    transport is built the way execution builds it, from the adapter's own attributes.
    """
    from types import SimpleNamespace

    monkeypatch.setenv("PIPE_ALLOW_LIVE_PROVIDER", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-value")
    adapter = adapters.build("gemini")
    transport = LiveTransport(activation=SimpleNamespace(provider="gemini", commit="0" * 40),
                              reservation=SimpleNamespace(provider_id="gemini"),
                              endpoint=adapter.endpoint, credential_env=adapter.credential_env)
    assert transport.endpoint == DECLARED["gemini"][0]
    assert transport.provider_key == "gemini"
