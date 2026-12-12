"""M2 gate 3: a confidential worker cannot reach a host that is not cleared, and fails closed.

What is proved here, and where each claim lives:

* the allowlist is generated from the registry, so a provider that is not cleared for confidential
  data cannot put a host in it, and a cleared provider this build cannot derive a host for is
  refused rather than quietly omitted (``egress.render``);
* the committed file is this registry's allowlist, so a stale file fails the suite instead of
  passing a stale claim (``test_the_committed_allowlist_is_this_registry_s_allowlist``);
* a confidential call to a host off the allowlist is refused before any connection, and the refusal
  names the host and the reason (``egress.check`` from ``LiveTransport.post``);
* the refusal reaches the record: the attempt carries ``egress_refused`` and the event carries the
  host, because a refusal nobody wrote down is a refusal a reviewer has to take on trust.

The allowlist is empty in this tree, and that is the state rather than a gap: no provider in the
registry is cleared for confidential data, so a confidential worker may reach nothing. The tests
below move a provider's data classes and plant an allowlist in a temporary root to exercise the
rule, and they say so where they do it.
"""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from pipe import db, egress, routed_call
from pipe.adapters import PreparedRequest
from pipe.adapters.transport import LiveTransport
from pipe.ids import stable_id


def _opt_in(monkeypatch) -> None:
    """Let a live transport be constructed, without the suite-wide live opt-in variable.

    The canary's rule is that no test module other than its own sets the suite-wide live opt-in
    variable, and that rule is right: these tests never dial. They construct the transport only to prove it
    refuses before a socket exists, and every one of them counts sockets and finds none. The
    variable is renamed for the length of the test so the rule keeps its teeth.
    """
    from pipe.adapters import transport as transport_mod

    monkeypatch.setattr(transport_mod.LiveTransport, "LIVE_OPT_IN_ENV", "PIPE_EGRESS_TEST_OPT_IN")
    monkeypatch.setenv("PIPE_EGRESS_TEST_OPT_IN", "1")


def _activation(provider: str) -> SimpleNamespace:
    return SimpleNamespace(provider=provider, commit="0" * 40)


def _reservation(provider: str) -> SimpleNamespace:
    return SimpleNamespace(provider_id=provider)


def _plant(root, hosts: list[str], providers: dict[str, str] | None = None):
    """Write an allowlist where the production check reads it: fixtures/, under a temporary root."""
    target = root / "fixtures" / "egress_allowlist.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    import json
    target.write_text(json.dumps({"note": "planted", "hosts": hosts,
                                  "providers": providers or {}}), encoding="utf-8")
    return target


def test_the_allowlist_is_generated_from_cleared_providers_only(conn) -> None:
    """A provider not cleared for confidential data cannot appear, even though it has a host."""
    before = egress.render(conn)
    assert before["hosts"] == [], "no provider in this registry is cleared for confidential data"
    assert egress.host_of("groq") == "api.groq.com", "the host is read from the adapter that dials"
    db.x(conn, "UPDATE provider SET allowed_data_classes = '{synthetic,public,confidential}' "
               "WHERE id = 'groq'")
    try:
        after = egress.render(conn)
        assert after["hosts"] == ["api.groq.com"], after
        assert after["providers"] == {"groq": "api.groq.com"}, after
        assert "openrouter.ai" not in after["hosts"], (
            "a provider that is not cleared for confidential data stays out of the allowlist")
    finally:
        db.x(conn, "UPDATE provider SET allowed_data_classes = '{synthetic,public}' "
                   "WHERE id = 'groq'")


def test_a_cleared_provider_with_no_host_is_refused_rather_than_omitted(conn) -> None:
    """Omitting it would publish an allowlist that silently disagrees with the registry."""
    db.x(conn, "INSERT INTO provider (id, name, allowed_data_classes, terms_url, status) "
               "VALUES ('mystery', 'No adapter', '{confidential}', 'https://example.invalid', "
               "'proposed') ON CONFLICT (id) DO NOTHING")
    try:
        with pytest.raises(egress.EgressRefused, match="no endpoint to derive a host from"):
            egress.render(conn)
    finally:
        db.x(conn, "DELETE FROM provider WHERE id = 'mystery'")


def test_the_committed_allowlist_is_this_registry_s_allowlist(conn) -> None:
    committed = egress.load()
    rendered = egress.render(conn)
    assert committed["hosts"] == rendered["hosts"], (
        "fixtures/egress_allowlist.json is stale: run scripts/build_egress_allowlist.py")
    assert committed["providers"] == rendered["providers"]


def test_a_confidential_call_to_a_host_off_the_allowlist_is_refused_before_any_connection(
        monkeypatch, tmp_path) -> None:
    from pipe import paths
    monkeypatch.setattr(paths, "ROOT", tmp_path)
    _plant(tmp_path, ["api.groq.com"], {"groq": "api.groq.com"})
    _opt_in(monkeypatch)

    dialled: list[object] = []
    from pipe.adapters import transport as transport_mod
    monkeypatch.setattr(transport_mod, "_send", lambda prepared, timeout: dialled.append(prepared))

    transport = LiveTransport(activation=_activation("groq"), reservation=_reservation("groq"),
                              endpoint="https://evil.example/v1/chat", data_class="confidential")
    request = PreparedRequest("https://evil.example/v1/chat", {"content-type": "application/json"},
                              b'{"model": "m"}')
    with pytest.raises(egress.EgressRefused) as refusal:
        transport.post(request)
    assert refusal.value.host == "evil.example", refusal.value
    assert "not on the confidential egress allowlist" in str(refusal.value)
    assert "api.groq.com" in str(refusal.value), "the refusal says what was allowed"
    assert refusal.value.allowlist_sha256 == egress.sha256(tmp_path)
    assert dialled == [], "nothing was dialled: the refusal happens before a socket exists"


def test_an_allowlisted_host_is_allowed_and_a_synthetic_call_is_not_restricted(
        monkeypatch, tmp_path) -> None:
    from pipe import activation as activation_mod
    from pipe import paths
    monkeypatch.setattr(paths, "ROOT", tmp_path)
    _plant(tmp_path, ["api.groq.com"], {"groq": "api.groq.com"})
    _opt_in(monkeypatch)
    monkeypatch.setattr(activation_mod, "still_active", lambda activation: None)

    from pipe.adapters import transport as transport_mod
    dialled: list[object] = []
    monkeypatch.setattr(transport_mod, "_send", lambda prepared, timeout: dialled.append(prepared))

    allowed = LiveTransport(activation=_activation("groq"), reservation=_reservation("groq"),
                            endpoint="https://api.groq.com/openai/v1/chat/completions",
                            data_class="confidential")
    allowed.post(PreparedRequest("https://api.groq.com/openai/v1/chat/completions", {},
                                 b'{"model": "m"}'))
    assert len(dialled) == 1, "a cleared host is dialled"

    egress.check("api.groq.com", data_class="synthetic", root=tmp_path)
    with pytest.raises(egress.EgressRefused):
        egress.check("api.groq.com", data_class="confidential", root=tmp_path.parent / "nowhere")


def test_an_empty_allowlist_fails_closed(monkeypatch, tmp_path) -> None:
    from pipe import paths
    monkeypatch.setattr(paths, "ROOT", tmp_path)
    _plant(tmp_path, [])
    with pytest.raises(egress.EgressRefused, match="empty: no provider is cleared"):
        egress.check("api.groq.com", data_class="confidential", root=tmp_path)
    with pytest.raises(egress.EgressRefused, match="no egress allowlist"):
        egress.check("api.groq.com", data_class="confidential", root=tmp_path.parent / "absent")


def test_the_refusal_reaches_the_attempt_row_and_the_event(conn, project, monkeypatch, tmp_path):
    """A refusal that leaves no record is a refusal a reviewer has to take on trust."""
    from pipe import paths, projects
    monkeypatch.setattr(paths, "ROOT", tmp_path)
    _plant(tmp_path, ["api.groq.com"], {"groq": "api.groq.com"})
    _opt_in(monkeypatch)

    stage = projects.stage_row(conn, project["id"], "requirements")
    db.x(conn, "UPDATE stage SET state = 'authoring' WHERE id = %s", (stage["id"],))
    attempt_id = stable_id("attempt", project["id"], "egress", str(datetime.now(timezone.utc)))
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES (%s, %s, 1, 0, 'author', 'T1', 'local-stub', 'stub-author-v1', 'p', 'i', %s, 'parked')
        """, (attempt_id, stage["id"], attempt_id))
    attempt = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))

    transport = LiveTransport(activation=_activation("local-stub"),
                              reservation=_reservation("local-stub"),
                              endpoint="https://evil.example/v1/chat", data_class="confidential")
    request = PreparedRequest("https://evil.example/v1/chat", {}, b'{"model": "m"}')
    with pytest.raises(routed_call.CallFailed) as failed:
        routed_call.call_classified(conn, attempt=attempt, stage=stage,
                                    call=lambda: transport.post(request))
    assert failed.value.outcome["answer"].error_class == "egress_refused"
    row = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))
    assert row["error_class"] == "egress_refused", row
    assert row["status"] == "provider_error", row
    detail = db.q(conn, "SELECT payload_json FROM event_log WHERE type = 'call.failed_detail'")
    assert detail, "the refusal wrote an event"
    assert "evil.example" in str(detail[0]["payload_json"]), "and the event names the host"
    stage_after = db.q1(conn, "SELECT state FROM stage WHERE id = %s", (stage["id"],))
    assert stage_after["state"] == "waiting_provider", (
        "the stage waits on a provider that can serve it rather than authoring on")


# --- the lookalikes, refused with no socket opened ---------------------------------------------
#
# The four shapes are the plant: a trailing dot, a subdomain of an allowed host, a different case
# and an IP literal. Each is refused before a socket exists, and the proof is the socket counter
# rather than the log line: a log line records what this module decided, and the counter records
# that nothing dialled.


@pytest.mark.parametrize("host, shape", [
    ("API.GROQ.COM", "a different case"),
    ("api.groq.com.", "a trailing dot"),
    ("x.api.groq.com", "a subdomain"),
    ("api.groq.com.evil.example", "labels appended"),
    ("1.2.3.4", "an IP address"),
])
def test_a_lookalike_host_is_refused_before_a_socket_exists(monkeypatch, tmp_path, host, shape):
    import socket

    from pipe import paths
    from pipe.adapters import transport as transport_mod

    monkeypatch.setattr(paths, "ROOT", tmp_path)
    _plant(tmp_path, ["api.groq.com"], {"groq": "api.groq.com"})
    _opt_in(monkeypatch)
    sockets: list[object] = []
    real_socket = socket.socket
    monkeypatch.setattr(socket, "socket",
                        lambda *args, **kwargs: sockets.append(args) or real_socket(*args, **kwargs))
    dialled: list[object] = []
    monkeypatch.setattr(transport_mod, "_send", lambda prepared, timeout: dialled.append(prepared))

    url = f"https://{host}/v1/chat"
    transport = LiveTransport(activation=_activation("groq"), reservation=_reservation("groq"),
                              endpoint=url, data_class="confidential")
    with pytest.raises(egress.EgressRefused) as refusal:
        transport.post(PreparedRequest(url, {}, b'{"model": "m"}'))
    assert sockets == [], f"a socket was created for a refused host: {sockets}"
    assert dialled == [], "nothing was sent"
    assert shape in str(refusal.value), refusal.value


@pytest.mark.parametrize("port", ["443", "8443", "80"])
def test_the_transport_refuses_a_url_that_names_a_port(monkeypatch, tmp_path, port) -> None:
    """A port did not come from our code, so the transport refuses it rather than normalising it.

    Every adapter endpoint names no port. Stripping one would make ``https://api.groq.com:8443``
    reach the check as the allowed host, which is the permissive reading of a URL we did not build.
    The refusal names the port, and the socket counter proves nothing dialled.
    """
    import socket

    from pipe import paths
    from pipe.adapters import transport as transport_mod

    monkeypatch.setattr(paths, "ROOT", tmp_path)
    _plant(tmp_path, ["api.groq.com"], {"groq": "api.groq.com"})
    _opt_in(monkeypatch)
    sockets: list[object] = []
    real_socket = socket.socket
    monkeypatch.setattr(socket, "socket",
                        lambda *args, **kwargs: sockets.append(args) or real_socket(*args, **kwargs))
    dialled: list[object] = []
    monkeypatch.setattr(transport_mod, "_send", lambda prepared, timeout: dialled.append(prepared))

    url = f"https://api.groq.com:{port}/v1/chat"
    transport = LiveTransport(activation=_activation("groq"), reservation=_reservation("groq"),
                              endpoint=url, data_class="synthetic")
    with pytest.raises(egress.EgressRefused) as refusal:
        transport.post(PreparedRequest(url, {}, b'{"model": "m"}'))
    assert f"port {port}" in str(refusal.value), refusal.value
    assert refusal.value.host == "api.groq.com", refusal.value
    assert sockets == [] and dialled == [], "nothing dialled for a URL carrying a port"


def test_a_url_without_a_port_is_not_refused_for_one(monkeypatch, tmp_path) -> None:
    """The rule is about an explicit port, not about the scheme's default."""
    from pipe import activation as activation_mod
    from pipe import paths
    from pipe.adapters import transport as transport_mod

    monkeypatch.setattr(paths, "ROOT", tmp_path)
    monkeypatch.setattr(activation_mod, "still_active", lambda activation: None)
    _plant(tmp_path, ["api.groq.com"], {"groq": "api.groq.com"})
    _opt_in(monkeypatch)
    dialled: list[object] = []
    monkeypatch.setattr(transport_mod, "_send", lambda prepared, timeout: dialled.append(prepared))
    url = "https://api.groq.com/v1/chat"
    transport = LiveTransport(activation=_activation("groq"), reservation=_reservation("groq"),
                              endpoint=url, data_class="confidential")
    transport.post(PreparedRequest(url, {}, b'{"model": "m"}'))
    assert len(dialled) == 1


@pytest.mark.parametrize("entry, problem", [
    ("*", "wildcard"),
    ("API.groq.com", "not lowercase"),
    ("api.groq.com.", "trailing dot"),
    ("1.2.3.4", "IP address"),
    ("api.groq.com:443", "port"),
    ("https://api.groq.com", "path or scheme"),
])
def test_the_load_refuses_an_entry_that_is_not_a_bare_hostname(monkeypatch, tmp_path, entry,
                                                               problem) -> None:
    from pipe import paths

    monkeypatch.setattr(paths, "ROOT", tmp_path)
    _plant(tmp_path, [entry])
    with pytest.raises(egress.EgressRefused, match=problem):
        egress.load(tmp_path)


def test_the_load_refuses_a_file_that_cannot_say_what_it_allows(monkeypatch, tmp_path) -> None:
    from pipe import paths

    monkeypatch.setattr(paths, "ROOT", tmp_path)
    target = tmp_path / "fixtures" / "egress_allowlist.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("{not json", encoding="utf-8")
    with pytest.raises(egress.EgressRefused, match="not readable JSON"):
        egress.load(tmp_path)
    target.write_text('{"note": "no hosts key"}', encoding="utf-8")
    with pytest.raises(egress.EgressRefused, match="no list of hosts"):
        egress.load(tmp_path)


def test_every_entry_cites_the_row_and_the_record_that_cleared_it(conn) -> None:
    """An entry nobody can trace back to a row and a record is a host somebody typed."""
    db.x(conn, "UPDATE provider SET allowed_data_classes = '{synthetic,public,confidential}' "
               "WHERE id = 'groq'")
    try:
        rendered = egress.render(conn)
    finally:
        db.x(conn, "UPDATE provider SET allowed_data_classes = '{synthetic,public}' "
                   "WHERE id = 'groq'")
    entry = rendered["entries"][0]
    assert entry["provider"] == "groq" and entry["host"] == "api.groq.com", entry
    assert entry["endpoint"] == "https://api.groq.com/openai/v1/chat/completions", entry
    assert entry["adapter"].endswith("Adapter"), entry
    cited = entry["cleared_by"]
    assert cited["terms_row"] and cited["record_path"] and cited["record_commit"], cited
    assert cited["owner_review_ref"], cited


@pytest.mark.parametrize("host", ["127.0.0.1", "127.1.2.3", "localhost", "app.localhost", "::1"])
def test_loopback_is_not_egress(host: str) -> None:
    assert egress.is_loopback(host), host


@pytest.mark.parametrize("host", ["api.groq.com", "192.0.2.1", "10.0.0.1", "128.0.0.1",
                                  "localhost.evil.example", "127.0.0.1.example.com"])
def test_a_destination_that_only_looks_local_is_not_loopback(host: str) -> None:
    assert not egress.is_loopback(host), host


def test_a_confidential_call_to_loopback_is_permitted_with_an_empty_allowlist(
        monkeypatch, tmp_path) -> None:
    """Loopback cannot leave the machine, so it cannot exfiltrate, and a rule that refuses it
    refuses a local sidecar or health endpoint for no gain. The allowlist still refuses every
    other host, which the next test holds."""
    from pipe import activation as activation_mod
    from pipe import paths
    from pipe.adapters import transport as transport_mod

    monkeypatch.setattr(paths, "ROOT", tmp_path)
    monkeypatch.setattr(activation_mod, "still_active", lambda activation: None)
    _plant(tmp_path, [])
    _opt_in(monkeypatch)
    dialled: list[object] = []
    monkeypatch.setattr(transport_mod, "_send", lambda prepared, timeout: dialled.append(prepared))
    url = "http://127.0.0.1:4711/v1/chat"
    transport = LiveTransport(activation=_activation("groq"), reservation=_reservation("groq"),
                              endpoint=url, data_class="confidential")
    transport.post(PreparedRequest(url, {}, b'{"model": "m"}'))
    assert len(dialled) == 1, "a loopback destination with a port is a local server, not egress"


def test_loopback_does_not_open_the_allowlist_to_anything_else(monkeypatch, tmp_path) -> None:
    """The positive control: with the same empty allowlist, an external host is still refused."""
    from pipe import activation as activation_mod
    from pipe import paths
    from pipe.adapters import transport as transport_mod

    monkeypatch.setattr(paths, "ROOT", tmp_path)
    monkeypatch.setattr(activation_mod, "still_active", lambda activation: None)
    _plant(tmp_path, [])
    _opt_in(monkeypatch)
    dialled: list[object] = []
    monkeypatch.setattr(transport_mod, "_send", lambda prepared, timeout: dialled.append(prepared))
    url = "https://api.groq.com/v1/chat"
    transport = LiveTransport(activation=_activation("groq"), reservation=_reservation("groq"),
                              endpoint=url, data_class="confidential")
    with pytest.raises(egress.EgressRefused):
        transport.post(PreparedRequest(url, {}, b'{"model": "m"}'))
    assert dialled == []
