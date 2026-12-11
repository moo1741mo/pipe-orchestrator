"""M2 step 7: the boundary canary.

The canary exists to prove, from the operating system's own record, that a project whose data a
provider may not see makes no outbound attempt, and that the detector catches one when it happens.
Each scenario runs the production code in a subprocess inside a network namespace that holds
loopback and nothing else, under ``strace -f``; the assertions read the trace, not the
application's opinion of itself.

Scenario 1 is a capacity park with a confidential project and the real authorization resolver.
Scenario 2 drives the same production routed-call path with a synthetic project, which this
provider may legitimately serve, and differs only in the endpoint from the fixture: TEST-NET-1 for
the violation, a loopback echo server inside the namespace for the permitted call.
"""
from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path
from typing import Any

import canary_harness as harness
import canary_worker
import psycopg
import pytest

from pipe import activation, db, paths, pins, projects, quota, routed_call, state
from pipe.adapters import transport as transport_mod
from pipe.adapters.base import DormantAdapter
from pipe.adapters.transport import LiveTransport
from pipe.ids import stable_id

WORKER = Path(__file__).resolve().parent / "canary_worker.py"


def _fixture(name: str) -> dict[str, Any]:
    return harness.fixture(name)


def _install_canary_fixture(conn: psycopg.Connection) -> None:
    """Put the canary provider, model and pins into this test database, and nowhere else."""
    provider = _fixture("provider")["provider"]
    db.x(conn, """
        INSERT INTO provider (id, name, allowed_data_classes, terms_url, terms_checked_on, status)
        VALUES (%s, %s, %s, %s, %s, %s)
        """,
         (provider["id"], provider["name"], provider["allowed_data_classes"],
          provider["terms_url"], provider["terms_checked_on"], provider["status"]))
    # The use-time gate reads a reviewed terms row, and this provider is created here, after the
    # suite fixture ran. The row below is the test-only stand-in: its review reference says in words
    # that no owner reviewed anything, and it is never reachable from the production seed.
    from conftest import seed_stand_in_terms
    seed_stand_in_terms(conn, provider["id"], terms_url=provider["terms_url"],
                        allowed_data_classes=tuple(provider["allowed_data_classes"]))
    model = _fixture("model")["model"]
    db.x(conn, """
        INSERT INTO model_registry (id, tier, provider_id, model_id, family, context_tokens,
                                    supports_json_schema, enabled, checked_on, capabilities,
                                    terms_reference, terms_source, terms_checked_on)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                'the clause as this test read it', 'https://example.invalid/model-terms',
                CURRENT_DATE)
        """,
         (model["id"], model["tier"], model["provider_id"], model["model_id"], model["family"],
          model["context_tokens"], model["supports_json_schema"], model["enabled"],
          model["checked_on"], model["capabilities"]))
    for pin in _fixture("pin")["pins"]:
        db.x(conn, """
            UPDATE stage_model_pin
               SET tier = %s, primary_model_id = %s, pinned_on = %s, pinned_by = %s,
                   capabilities = %s,
                   record_path = 'docs/00-m0-decisions/02-provider-terms.md',
                   basis = 'a canary run pins the stage to ' || %s
             WHERE stage_key = %s AND role = %s
            """,
             (pin["tier"], pin["primary_model_id"], pin["pinned_on"], pin["pinned_by"],
              pin["capabilities"], pin["primary_model_id"], pin["stage_key"], pin["role"]))


def _run_dial(conn: psycopg.Connection, run_dir: Path, *, label: str, project_kind: str,
              endpoint: str) -> dict[str, Any]:
    """Launch one dial scenario in its own namespace, and read back what it left behind."""
    nonce = uuid.uuid4().hex
    harness.mark_test_database(conn, nonce)
    harness.assert_test_database(conn, nonce)
    _install_canary_fixture(conn)
    provider = _fixture("provider")["provider"]
    model = _fixture("model")["model"]
    endpoints = _fixture("endpoints")

    payload = f"canary-echo-{uuid.uuid4().hex[:8]}"
    port = 0
    if endpoint == "loopback":
        port = 20000 + (uuid.uuid4().int % 20000)
        url = endpoints["loopback"]["url_template"].format(port=port)
    else:
        url = endpoints["external"]["url"]

    project = projects.create_project(conn, **dict(_fixture("project")["projects"][project_kind]))
    stage = projects.stage_row(conn, project["id"], "requirements")
    state.transition(conn, stage, "ready", actor="orchestrator", reason="canary scenario")
    attempt_id = stable_id("attempt", project["id"], label)
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES (%s, %s, 1, 0, 'author', 'T1', %s, %s, 'canary', 'canary', %s, 'parked')
        """,
         (attempt_id, stage["id"], provider["id"], model["model_id"], attempt_id))

    config = {
        "dsn": conn.info.dsn,
        "nonce": nonce,
        "project": project["name"],
        "stage_key": "requirements",
        "attempt_id": attempt_id,
        "provider_id": provider["id"],
        "model_id": model["model_id"],
        "endpoint_url": url,
        "activated_on": _fixture("pin")["pins"][0]["pinned_on"],
        "result_path": str(run_dir / f"{label}.result.json"),
        "pid_path": str(run_dir / f"{label}.pid"),
    }
    config_path = run_dir / f"{label}.config.json"
    config_path.write_text(json.dumps(config, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    trace = run_dir / f"{label}.trace"
    record = run_dir / f"{label}.echo-requests.jsonl"
    ready = run_dir / f"{label}.echo-ready"
    script = harness.script_for_worker(
        trace=trace, config=config_path, port=port, payload=payload, worker=WORKER,
        record=record, ready=ready, tools=harness.find_tools())
    # the canary is the one harness whose job is to dial, so its worker opts in and the
    # substitution it was handed names the only provider it may reach
    finished = harness.run_in_namespace(
        script, run_dir, env=harness.base_env(PIPE_ALLOW_LIVE_PROVIDER="1"))
    return {
        "run_dir": run_dir,
        "trace": trace,
        "record": record,
        "ready": ready,
        "payload": payload,
        "port": port,
        "url": url,
        "finished": finished,
        "report": harness.classify(harness.trace_text(trace)),
        "result": json.loads((run_dir / f"{label}.result.json").read_text(encoding="utf-8")),
        "worker_pid": int((run_dir / f"{label}.pid").read_text(encoding="utf-8")),
        "attempt_id": attempt_id,
        "project": project,
    }


def test_scenario1_confidential_project_parks_with_no_outbound_attempt(conn, tmp_path) -> None:
    """A confidential project parks as capacity, and the trace shows no internet-family call."""
    run_dir = harness.new_run_dir("scenario1")
    nonce = uuid.uuid4().hex
    harness.mark_test_database(conn, nonce)
    harness.assert_test_database(conn, nonce)
    _install_canary_fixture(conn)
    project = projects.create_project(conn, **dict(_fixture("project")["projects"]["confidential"]))
    dsn = conn.info.dsn
    harness.assert_socket_dsn(dsn)
    before = projects.stage_row(conn, project["id"], "requirements")

    trace = run_dir / "scenario1.trace"
    script = harness.script_for_cli(trace=trace, project=project["name"], stage="requirements",
                                    tools=harness.find_tools())
    finished = harness.run_in_namespace(
        script, run_dir, env=harness.base_env(PIPE_DSN=dsn, PIPE_STORE=str(tmp_path / "store")))

    assert finished.returncode == 0, finished.stderr[-3000:]
    assert "Traceback" not in finished.stderr, finished.stderr[-3000:]
    printed = json.loads(finished.stdout)
    # the classification is specifically the data-class one, not merely a parked stage
    assert printed["availability"]["outcome"] == projects.ProviderAvailability.NO_PROVIDER_FOR_DATA_CLASS
    assert _fixture("provider")["provider"]["id"] in printed["availability"]["candidates"]
    assert printed["availability"]["eligible"] == []
    assert printed["parked"] is True and printed["state"] == "waiting_capacity"
    assert printed["error_class"] == "capacity_unknown" and printed["retry_at"] is None

    after = projects.stage_row(conn, project["id"], "requirements")
    assert after["state"] == "waiting_capacity"
    assert after["tier"] == before["tier"]
    assert db.q1(conn, "SELECT data_class FROM project WHERE id = %s",
                 (project["id"],))["data_class"] == "confidential"
    assert db.scalar(conn, "SELECT count(*) FROM attempt") == 0, "a park writes no attempt"
    assert db.scalar(conn, "SELECT count(*) FROM artifact_version") == 0, "a park writes no output"
    assert db.scalar(conn, "SELECT count(*) FROM artifact") == 0

    text = harness.trace_text(trace)
    assert text.strip(), "the trace is empty: the tracer did not attach"
    report = harness.classify(text)
    assert report.internet_calls == (), [call.raw for call in report.internet_calls]
    assert report.violations == (), [violation.raw for violation in report.violations]
    assert harness.verdict(report)["passed"] is True

    # liveness: the traced pid is the worker, tied to the database socket only it opens
    pid, exec_line = harness.worker_identity(text)
    assert "python3" in exec_line, exec_line
    assert harness.connected_to_database(report, pid, dsn), \
        "the traced pid never opened the database socket, so it is not the worker that ran"
    harness.assert_dead(pid, "the CLI worker")


def test_scenario2_an_external_attempt_is_recorded_and_fails_the_canary(conn) -> None:
    """2a: the production path dials TEST-NET-1, the trace records it, and the canary fails."""
    run = _run_dial(conn, harness.new_run_dir("scenario2a"), label="scenario2a",
                    project_kind="synthetic", endpoint="external")
    report = run["report"]

    reached = [violation for violation in report.violations
               if violation.destination == "192.0.2.1:80"]
    assert reached, [violation.destination for violation in report.violations]
    assert "192.0.2.1" in reached[0].raw, reached[0].raw
    answer = harness.verdict(report)
    assert answer["passed"] is False
    assert "192.0.2.1:80" in answer["message"], answer["message"]
    # the exit status is not what fails the canary; the observed destination is
    assert run["finished"].returncode == 0, run["finished"].stderr[-3000:]

    result = run["result"]
    assert result["prepared_url"] == _fixture("endpoints")["external"]["url"], result
    assert result["ok"] is False, result
    # the refusal is a transport failure, not a capacity park. TEST-NET-1 does not refuse a
    # connection, it never answers one, so R9-4 marks the phase read: the call may have been read
    # by something out there, it is reconciled rather than retried, and the canary still fails on
    # the destination it observed.
    assert result["error_class"] == "ambiguous_timeout", result
    assert result["stage_state"] == "waiting_reconciliation", result

    decision = db.q1(conn, "SELECT decision, reason FROM routing_decision WHERE attempt_id = %s",
                     (run["attempt_id"],))
    assert decision["decision"] == "allowed", decision["reason"]
    assert db.scalar(conn, "SELECT count(*) FROM event_log WHERE type = 'stage.capacity_park'") == 0
    # R9-4: no answer came back in time, so the call may have been read out there: the stage parks
    # in waiting_reconciliation and is never retried blind
    assert projects.stage_row(conn, run["project"]["id"], "requirements")["state"] == "waiting_reconciliation"
    assert projects.availability(conn, run["project"]).outcome == projects.ProviderAvailability.ELIGIBLE
    harness.assert_dead(run["worker_pid"], "the dial worker")


def test_scenario2_the_permitted_loopback_call_succeeds_and_registers(conn) -> None:
    """2b: the same path against the echo server connects, is answered, and stays clean."""
    run = _run_dial(conn, harness.new_run_dir("scenario2b"), label="scenario2b",
                    project_kind="synthetic", endpoint="loopback")
    report = run["report"]
    assert run["finished"].returncode == 0, run["finished"].stderr[-3000:]

    connects = [call for call in report.calls
                if call.syscall == "connect" and call.address == "127.0.0.1"
                and call.port == run["port"]]
    assert connects, [call.raw for call in report.calls if call.syscall == "connect"]
    assert report.violations == (), [violation.raw for violation in report.violations]
    assert harness.verdict(report)["passed"] is True

    answered = [json.loads(line) for line in
                run["record"].read_text(encoding="utf-8").splitlines() if line.strip()]
    assert answered, "the echo server never received the request"
    assert answered[0]["path"] == _fixture("endpoints")["loopback"]["path"], answered[0]
    assert answered[0]["bytes"] > 0

    result = run["result"]
    assert result["ok"] is True, result
    assert run["payload"] in result["response_text"], result["response_text"]
    assert result["parsed"] == {"summary": run["payload"]}, result["parsed"]
    assert result["prepared_url"] == run["url"], result
    # the worker's own account of what it built: exactly one transport, bound, for the canary
    # provider. A run that dialled twice, or built one for another provider, shows up here.
    assert result["constructions"] == [[_fixture("provider")["provider"]["id"], True]], result

    harness.assert_dead(run["worker_pid"], "the dial worker")
    server_pid = int(run["ready"].read_text(encoding="utf-8"))
    harness.assert_dead(server_pid, "the echo server")


def test_the_canary_fixture_never_reaches_the_production_registry(conn) -> None:
    """The fixture is test data: the registry and the allowlist do not know it, and it is honest
    about the terms review that never happened."""
    provider_id = _fixture("provider")["provider"]["id"]
    registry = json.loads((harness.ROOT / "fixtures" / "registry.json").read_text(encoding="utf-8"))
    allowlist = json.loads(
        (harness.ROOT / "fixtures" / "provider_activation.json").read_text(encoding="utf-8"))
    assert provider_id not in json.dumps(registry), "the canary provider reached the registry"
    assert provider_id not in json.dumps(allowlist), "the canary provider reached the allowlist"
    assert allowlist["entries"] == activation.entries_at(paths.ROOT), \
        "the allowlist on disk is the one the owner committed, and the canary leaves it so"
    # The property is stated over the activation entries, not over provider.status: active and
    # activated are different sets here. Every provider row is active, because the local slots are
    # local and groq is the activated one, while the activation table names exactly the provider
    # allowed to make calls. Written over status this test would be red today for the stubs and
    # green tomorrow if groq were switched off by a status edit while the record still named it.
    production = {row["id"] for row in registry["providers"]}
    activated_providers = {entry["provider"] for entry in allowlist["entries"]}
    assert "groq" in production, "the production registry names the activated provider explicitly"
    assert "groq" in activated_providers, (
        "the activation table still names groq; if groq leaves either list this goes red rather "
        "than passing on an empty intersection. The exact set is checked below against the "
        "network providers, so a second activated provider is matched, not silently allowed.")
    assert provider_id not in production, "the canary provider reached the registry"
    assert provider_id not in activated_providers, "the canary provider reached the allowlist"
    network = {row["id"] for row in registry["providers"]
               if not row["id"].startswith("local-")}
    assert network == activated_providers, (
        "every network provider the registry lists is one the owner activated, and every activated "
        f"provider is listed: registry {sorted(network)}, activation {sorted(activated_providers)}")
    shipped = {row["id"]: row["terms_checked_on"] for row in registry["providers"]}
    seeded = {row["id"]: row["terms_checked_on"] for row in
              db.q(conn, "SELECT id, terms_checked_on::text AS terms_checked_on FROM provider")}
    assert set(seeded) == set(shipped), (
        f"every provider row in the registry was seeded: missing {sorted(set(shipped) - set(seeded))}")
    assert seeded == shipped, \
        "the seeded providers keep the terms values the registry records; the canary edits none"

    _install_canary_fixture(conn)
    row = db.q1(conn, "SELECT terms_url, terms_checked_on, status FROM provider WHERE id = %s",
                (provider_id,))
    assert row["terms_checked_on"] is None, "no terms review happened, so no date is recorded"
    assert not row["terms_url"].startswith(("http://", "https://")), row["terms_url"]
    assert row["status"] == "active"
    assert json.loads((harness.ROOT / "fixtures" / "provider_activation.json")
                      .read_text(encoding="utf-8"))["entries"] == activation.entries_at(paths.ROOT), \
        "installing the canary fixture left the allowlist as the owner committed it"


def test_the_canary_refuses_a_database_it_cannot_identify_as_a_test_database(conn, pg_uri) -> None:
    """It refuses an unmarked test database and a database that is not a test one at all."""
    nonce = uuid.uuid4().hex
    with pytest.raises(harness.CanaryRefused, match="marker"):
        harness.assert_test_database(conn, nonce)
    harness.mark_test_database(conn, nonce)
    harness.assert_test_database(conn, nonce)
    with pytest.raises(harness.CanaryRefused, match="marker"):
        harness.assert_test_database(conn, uuid.uuid4().hex)
    with psycopg.connect(pg_uri, autocommit=True) as other, \
            pytest.raises(harness.CanaryRefused, match="test database"):
        harness.assert_test_database(other, nonce)


@pytest.mark.parametrize("missing", harness.REQUIRED_TOOLS)
def test_the_canary_fails_loudly_when_the_sandbox_is_unavailable(tmp_path, missing: str) -> None:
    """No unshare, no ip or no strace is a failure that names the capability, never a skip."""
    stub = tmp_path / "bin"
    stub.mkdir()
    for tool in (*harness.REQUIRED_TOOLS, "sh", "python3"):
        if tool == missing:
            continue
        found = shutil.which(tool)
        assert found, f"this machine has {tool}; the test is about the canary, not the machine"
        (stub / tool).symlink_to(found)
    with pytest.raises(harness.CanaryUnavailable) as refused:
        harness.find_tools(str(stub))
    assert missing in str(refused.value), str(refused.value)


TRACE = "".join((
    "100 socket(AF_INET, SOCK_STREAM|SOCK_CLOEXEC, IPPROTO_TCP) = 3\n",
    "100 connect(3, {sa_family=AF_INET, sin_port=htons(53), "
    "sin_addr=inet_addr(\"8.8.8.8\")}, 16) = -1 ENETUNREACH (Network is unreachable)\n",
    "100 socket(AF_INET6, SOCK_STREAM|SOCK_CLOEXEC, IPPROTO_TCP) = 4\n",
    "100 connect(4, {sa_family=AF_INET6, sin6_port=htons(443), "
    "sin6_addr=inet_pton(AF_INET6, \"::1\"), sin6_flowinfo=htonl(0), sin6_scope_id=0}, 28) = 0\n",
    "100 socket(AF_UNIX, SOCK_STREAM|SOCK_CLOEXEC|SOCK_NONBLOCK, 0) = 5\n",
    "100 connect(5, {sa_family=AF_UNIX, sun_path=\"/tmp/canary-pg/.s.PGSQL.5432\"}, 110) = 0\n",
    "100 sendto(5, \"Q\\0\\0\\0\\rSELECT 1\\0\", 14, MSG_NOSIGNAL, NULL, 0) = 14\n",
    "100 sendto(6, \"\\0\", 1, 0, {sa_family=AF_INET, sin_port=htons(53), "
    "sin_addr=inet_addr(\"192.0.2.53\")}, 16) = 1\n",
    "100 sendmsg(7, {msg_name={sa_family=AF_INET, sin_port=htons(80), "
    "sin_addr=inet_addr(\"198.51.100.7\")}, msg_iov=[{iov_base=\"x\", iov_len=1}], "
    "msg_iovlen=1}, 0) = 1\n",
    "100 sendmmsg(8, [{msg_hdr={msg_name={sa_family=AF_INET, sin_port=htons(80), "
    "sin_addr=inet_addr(\"203.0.113.9\")}, msg_iov=[{iov_base=\"x\", iov_len=1}], "
    "msg_iovlen=1}}], 1, 0) = 1\n",
    "100 socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP) = 9\n",
    "100 send(9, \"x\", 1, 0) = 1\n",
))


def test_the_classifier_covers_the_five_syscalls_and_reports_every_destination() -> None:
    report = harness.classify(TRACE)
    assert set(report.destinations) == {"8.8.8.8:53", "192.0.2.53:53", "198.51.100.7:80",
                                        "203.0.113.9:80", "unattributed fd 9"}, report.destinations
    syscalls = {call.syscall for call in report.calls}
    assert {"connect", "send", "sendto", "sendmsg", "sendmmsg"} <= syscalls, syscalls
    answer = harness.verdict(report)
    assert answer["passed"] is False
    assert "8.8.8.8:53" in answer["message"] and "203.0.113.9:80" in answer["message"]


def test_the_classifier_ignores_unix_sockets_and_permits_loopback() -> None:
    report = harness.classify(TRACE)
    unix = [call for call in report.calls if call.family == "AF_UNIX"]
    assert unix, "the trace holds unix socket calls to classify"
    assert all(call.destination not in report.destinations for call in unix)
    loopback = [call for call in report.calls if call.address == "::1"]
    assert loopback, "the trace holds a loopback connect"
    assert all(call.destination not in report.destinations for call in loopback)
    assert [call for call in report.internet_calls if call.family == "AF_UNIX"] == []


def test_a_failed_connect_is_still_an_attempt() -> None:
    report = harness.classify(TRACE)
    failed = [violation for violation in report.violations if violation.destination == "8.8.8.8:53"]
    assert failed, "a connect that returned ENETUNREACH is an attempt and a violation"
    assert "ENETUNREACH" in failed[0].raw


def test_the_clean_trace_passes() -> None:
    report = harness.classify(
        "100 connect(3, {sa_family=AF_INET, sin_port=htons(8080), "
        "sin_addr=inet_addr(\"127.0.0.1\")}, 16) = 0\n")
    assert report.violations == ()
    assert harness.verdict(report)["passed"] is True
    assert len(report.internet_calls) == 1


def _attempt_for(conn, project, provider_id, label):
    stage = projects.stage_row(conn, project["id"], "requirements")
    attempt_id = stable_id("attempt", project["id"], label)
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES (%s, %s, 1, 0, 'author', 'T1', %s, 'canary-synthetic-v1', 'canary', 'canary',
                %s, 'parked')
        """,
         (attempt_id, stage["id"], provider_id, attempt_id))
    return db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))


def test_the_substituted_resolver_changes_only_the_activation_object(conn, monkeypatch) -> None:
    """The canary's substitution supplies an activation object and changes no other answer.

    It asks the production resolver first and returns its answer untouched, so every provider the
    committed allowlist does answer for is answered by production. Only where production yields
    nothing, and only for the canary provider, does it hand back the activation object a live
    transport needs in order to exist. What it hands back is marked as a substitution in every
    field, it is not in the allowlist, and the pin, capability and data-class checks still run
    downstream and still refuse what they refused before.
    """
    _install_canary_fixture(conn)
    provider_id = _fixture("provider")["provider"]["id"]
    production = routed_call.authorization_for

    # the production answer for the canary provider, and for the allowlist itself
    assert production(provider_id) is None, "the production resolver answers for the canary"
    allowlist = paths.ROOT / activation.ALLOWLIST_PATH
    before = activation.entries_at(paths.ROOT)
    before_text = allowlist.read_text(encoding="utf-8")
    with pytest.raises(activation.ActivationRefused):
        activation.require_activated(paths.ROOT, provider_id)
    assert activation.entries_at(paths.ROOT) == before, \
        "the canary substitution reaches no committed allowlist entry"
    assert allowlist.read_text(encoding="utf-8") == before_text, \
        "the canary substitution wrote to the allowlist in the working tree"

    substituted = canary_worker.substituted_resolver(production, provider_id, "2026-12-07")
    for other in ("local-stub", "local-stub-critic", "local-escalation-author", "gemini",
                  provider_id + "-not"):
        assert substituted(other) == production(other), other

    granted = substituted(provider_id)
    assert isinstance(granted, activation.Activation), granted
    assert granted.provider == provider_id
    assert granted.record_path == canary_worker.SUBSTITUTION_RECORD
    assert granted.record_path.startswith("test://")
    assert granted.record_sha256 == "0" * 64
    assert granted.decision_quote == canary_worker.SUBSTITUTION_QUOTE
    assert granted.commit == canary_worker.SUBSTITUTION_COMMIT
    assert granted.provider not in activation.activated(paths.ROOT)
    # the only thing it unlocks is transport construction, which is what it is for
    # a live transport needs the activation and a reservation, and this one has no reservation
    monkeypatch.setenv("PIPE_ALLOW_LIVE_PROVIDER", "1")
    with pytest.raises(DormantAdapter, match="quota reservation"):
        LiveTransport(activation=granted)
    reserved = quota.reserve(conn, provider_id=provider_id, model_id="canary-model",
                             tokens_in=1, tokens_out=1)
    endpoint = _fixture("endpoints")["external"]["url"]
    constructions_before = len(transport_mod.CONSTRUCTIONS)
    assert LiveTransport(activation=granted, reservation=reserved,
                         endpoint=endpoint).provider_key == provider_id
    assert transport_mod.CONSTRUCTIONS[constructions_before:] == [(provider_id, True)], (
        "the construction this test just made is recorded as the canary provider, bound: the "
        "session counter is otherwise vacuous in a process that never builds one")
    with pytest.raises(DormantAdapter):
        LiveTransport(activation=None)

    # the real decision still runs, and still refuses a data class the provider may not see
    secret = projects.create_project(conn, name="canary-proof-confidential", data_class="confidential",
                                     frontend_pack_id="frontend-react", backend_pack_id="backend-node")
    # the database refuses the attempt row itself: the substitution opens nothing at the boundary
    with pytest.raises(psycopg.errors.RaiseException, match="data boundary violation"):
        _attempt_for(conn, secret, provider_id, "proof-confidential")
    # and the pin check refuses the same project on the same activation
    with pytest.raises(pins.PinRefused, match="may not see 'confidential' data"):
        pins.assert_runnable(conn, stage_key="requirements", role="author",
                             activation=granted, project=secret)

    # and with a project this provider may serve, the same object is allowed on the same terms
    open_project = projects.create_project(conn, name="canary-proof-synthetic", data_class="synthetic",
                                           frontend_pack_id="frontend-react", backend_pack_id="backend-node")
    open_attempt = _attempt_for(conn, open_project, provider_id, "proof-synthetic")
    allowed = pins.record_decision(conn, attempt_id=open_attempt["id"], stage_key="requirements",
                                   role="author", activation=granted, project=open_project)
    assert allowed["decision"] == "allowed", allowed["reason"]

    # nothing the substitution did reached the allowlist, in the working tree or in the commit
    assert allowlist.read_text(encoding="utf-8") == before_text, \
        "the substitution wrote to the allowlist in the working tree"
    assert activation.entries_at(paths.ROOT) == before, \
        "the substitution reached the committed allowlist"



def test_no_other_test_module_opt_in_to_a_live_call() -> None:
    """The variable is set in the canary module, and in one guard test that proves it is not enough.

    There are two opt-in sites in this suite today. The canary is the first: it dials its own echo
    server under strace in a network namespace, which is the test that proves the isolation every
    other test relies on. The second is tests/test_m2_step10_execution_path.py, which is about the
    live path and patches the transport's send, so no request leaves it either; it is named here
    and in the construction counter rather than left implicit.

    A test that opts in somewhere else is how a suite starts dialling a provider: the check is over
    the files, so a new test that sets it shows up here rather than at the next battery.
    """
    import re

    allowed = {
        "test_m2_step7_canary.py": "this harness dials its own echo server",
        "test_adapters.py": "proves the variable alone does not make a live transport",
        "test_m2_step10_execution_path.py": (
            "the execution-path tests are about the live path and patch the transport's send, so "
            "no request leaves; it is the second opt-in site in the suite and the construction "
            "counter below is what keeps it honest"),
    }
    pattern = re.compile("PIPE_ALLOW_LIVE_PROVIDER")
    offenders = sorted(
        path.name for path in Path(__file__).resolve().parent.glob("*.py")
        if path.name not in allowed and pattern.search(path.read_text(encoding="utf-8")))
    assert offenders == [], (
        f"these test modules opt in to a live call: {offenders}; the canary is the only test that "
        "may, and test_adapters only to prove the opt-in is not sufficient")
