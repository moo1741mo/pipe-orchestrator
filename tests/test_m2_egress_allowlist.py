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
    monkeypatch.setenv("PIPE_ALLOW_LIVE_PROVIDER", "1")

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
    monkeypatch.setenv("PIPE_ALLOW_LIVE_PROVIDER", "1")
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
    monkeypatch.setenv("PIPE_ALLOW_LIVE_PROVIDER", "1")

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
