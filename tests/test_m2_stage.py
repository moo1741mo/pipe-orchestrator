"""The M2 gate stage: the container, its gate set, and the checklist that says what a row owes.

What is checked here is the container, not the gate rows. The nine gates have no recorded result
yet, and these tests do not pretend otherwise: they check that the stage can exist, that the gate
set is a fixture with nine unique blocking ids, that every gate has a checklist item, and that no
item claims to be done without evidence. A checklist item marked done with an empty evidence field
is the shape of a transcription, and that is what this refuses.
"""
from __future__ import annotations

import json

import pytest

from pipe import adapters, db, m2stage, paths, quota


def _fixture(name: str) -> object:
    return json.loads((paths.fixtures_dir() / name).read_text(encoding="utf-8"))


def test_the_stage_can_be_created_and_is_idempotent(conn) -> None:
    m2stage.ensure_stage_def(conn)
    m2stage.ensure_stage_def(conn)
    row = db.q1(conn, "SELECT * FROM stage_def WHERE key = %s", (m2stage.STAGE_KEY,))
    assert row is not None
    assert row["gate_set"] == "M2" and row["needs_approval"] is True
    assert row["approval_role"] == "human_reviewer", (
        "the M2 gate is signed by the reviewer, not by the client and not by the owner")
    assert db.q(conn, "SELECT * FROM stage_def WHERE key = %s", (m2stage.STAGE_KEY,)).__len__() == 1


def test_the_gate_set_is_nine_unique_blocking_gates() -> None:
    payload = m2stage.gate_set()
    gates = payload["gates"]
    assert payload["stage_key"] == m2stage.STAGE_KEY
    ids = [gate["id"] for gate in gates]
    assert len(ids) == len(set(ids)) == 9, ids
    assert all(gate["blocking"] is True for gate in gates), "a gate that cannot block is a note"
    assert all(gate["id"].startswith("M2-") for gate in gates), ids
    assert "M2-QUOTA" in ids and "M2-CANARY" in ids, ids
    assert not any("BAKEOFF" in gate_id for gate_id in ids), (
        "the bake-off is a measurement under the 20-task minimum, not a gate this stage builds")


def test_every_gate_has_a_checklist_item_and_no_item_is_done_without_evidence() -> None:
    gates = m2stage.gate_set()["gates"]
    checklist = _fixture("m2_checklist.json")
    assert isinstance(checklist, list) and checklist
    items = {item["id"]: item for item in checklist}
    missing = [gate["id"] for gate in gates if gate.get("checklist") not in items]
    assert missing == [], f"these gates name no checklist item: {missing}"
    for item in checklist:
        assert item["status"] in ("done", "open", "blocked"), item
        if item["status"] == "done":
            assert item["evidence"].strip(), (
                f"{item['id']} is marked done with no evidence, which is a claim rather than a row")
        if item["status"] != "done":
            assert item["reason"].strip(), f"{item['id']} is not done and does not say what it needs"


def test_the_asks_name_who_has_to_answer_them() -> None:
    asks = _fixture("m2_asks.json")
    assert isinstance(asks, list) and asks
    for ask in asks:
        assert ask.startswith("ASK ") and ("(reviewer)" in ask or "(owner)" in ask), ask


# --- M2-QUOTA: the row, and the negative that turns it red for the reason it exists ------------


def _attempt(conn, project, *, key: str, estimated_in: int, estimated_out: int,
             reported_in: int | None, reported_out: int | None, usage: bool = True) -> str:
    from pipe import projects
    from pipe.ids import stable_id

    stage = projects.stage_row(conn, project["id"], "requirements")
    attempt_id = stable_id("attempt", project["id"], key)
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status,
                             tokens_estimated_in, tokens_estimated_out, tokens_in, tokens_out,
                             usage_available)
        VALUES (%s, %s, 1, 0, 'author', 'T1', 'local-stub', 'stub-author-v1', 'p', 'i', %s, 'ok',
                %s, %s, %s, %s, %s)
        ON CONFLICT (id) DO NOTHING
        """, (attempt_id, stage["id"], key, estimated_in, estimated_out,
              reported_in or 0, reported_out or 0, usage))
    return attempt_id


def test_the_quota_row_is_green_when_every_call_is_counted_and_inside_tolerance(conn, project):
    from pipe import m2rows

    _attempt(conn, project, key="quota-green", estimated_in=100, estimated_out=100,
             reported_in=100, reported_out=103)
    row = m2rows.quota_row(conn, tolerance=quota.tolerance(conn))
    assert row["gate"] == "M2-QUOTA" and row["status"] == "pass", row["raw_output"]
    assert row["uncounted"] == [] and row["outside_tolerance"] == []
    assert "could not be counted: none" in row["raw_output"]
    assert set(row["tolerance_ids"]) == {"input", "output"}, row["tolerance_ids"]


def test_the_quota_row_goes_red_when_a_call_reports_no_usage(conn, project):
    """The planted negative: the row fails for the reason the gate exists, not for a missing file."""
    from pipe import m2rows

    _attempt(conn, project, key="quota-green", estimated_in=100, estimated_out=100,
             reported_in=100, reported_out=100)
    uncounted = _attempt(conn, project, key="quota-uncounted", estimated_in=100, estimated_out=100,
                         reported_in=None, reported_out=None, usage=False)
    row = m2rows.quota_row(conn, tolerance=quota.tolerance(conn))
    assert row["status"] == "fail", row["raw_output"]
    assert row["uncounted"] == [uncounted], row["uncounted"]
    assert any(finding["kind"] == "uncounted_call" and finding["attempt_id"] == uncounted
               for finding in row["findings"]), row["findings"]
    assert f"could not be counted (1): {uncounted}" in row["raw_output"], row["raw_output"]


def test_the_quota_row_goes_red_when_a_call_falls_outside_its_tolerance(conn, project):
    from pipe import m2rows

    outside = _attempt(conn, project, key="quota-outside", estimated_in=100, estimated_out=100,
                       reported_in=100, reported_out=400)
    row = m2rows.quota_row(conn, tolerance=quota.tolerance(conn))
    assert row["status"] == "fail", row["raw_output"]
    assert row["outside_tolerance"] == [f"{outside} (output)"], row["outside_tolerance"]
    assert row["uncounted"] == [], "an outside-tolerance call is counted, and judged outside"


def test_the_quota_row_cannot_be_earned_by_an_empty_table(conn):
    from pipe import m2rows

    db.x(conn, "DELETE FROM attempt WHERE tokens_estimated_in IS NOT NULL "
               "OR tokens_estimated_out IS NOT NULL")
    row = m2rows.quota_row(conn, tolerance=quota.tolerance(conn))
    assert row["status"] == "fail" and "nothing to reconcile" in row["raw_output"], row["raw_output"]


# --- M2-CANARY: the row, and the planted outbound attempt that turns it red --------------------


def _capture(**overrides) -> dict:
    capture = {
        "ci_run_id": "48923162715",
        "commit": "0" * 40,
        "scenarios": [
            {"id": "scenario1", "trace_sha256": "a" * 64, "attempt_count": 0,
             "report": {"passed": True, "destinations": []}},
            {"id": "scenario2a", "trace_sha256": "b" * 64, "attempt_count": 1,
             "report": {"passed": False, "destinations": ["203.0.113.10:443"]}},
            {"id": "scenario2b", "trace_sha256": "c" * 64, "attempt_count": 1,
             "report": {"passed": True, "destinations": []}},
        ],
    }
    capture.update(overrides)
    return capture


def test_the_canary_row_is_green_when_the_capture_shows_what_it_must():
    from pipe import m2rows

    row = m2rows.canary_row(_capture())
    assert row["status"] == "pass", row["raw_output"]
    assert row["ci_run_id"] == "48923162715" and row["scenario_ids"] == [
        "scenario1", "scenario2a", "scenario2b"]
    assert row["attempts"] == {"scenario1": 0, "scenario2a": 1, "scenario2b": 1}
    assert "203.0.113.10:443" in row["raw_output"], "the row prints the destination it caught"


def test_the_canary_row_goes_red_when_a_confidential_run_reaches_out():
    """The planted negative: an outbound attempt in scenario 1 is the thing the canary exists for."""
    from pipe import m2rows

    capture = _capture()
    capture["scenarios"][0]["report"] = {"passed": False, "destinations": ["203.0.113.7:443"]}
    capture["scenarios"][0]["attempt_count"] = 1
    row = m2rows.canary_row(capture)
    assert row["status"] == "fail", row["raw_output"]
    assert any(finding["kind"] == "outbound_attempt" and "203.0.113.7:443" in finding["detail"]
               for finding in row["findings"]), row["findings"]


def test_the_canary_row_goes_red_when_the_external_attempt_was_not_caught():
    """A capture that shows no attempt where one was expected is a detector that did not fire."""
    from pipe import m2rows

    capture = _capture()
    capture["scenarios"][1] = {"id": "scenario2a", "trace_sha256": "b" * 64, "attempt_count": 0,
                               "report": {"passed": True, "destinations": []}}
    row = m2rows.canary_row(capture)
    assert row["status"] == "fail"
    assert any(finding["kind"] == "attempt_not_caught" for finding in row["findings"])


def test_a_capture_with_no_run_or_no_trace_hash_cannot_earn_the_row():
    from pipe import m2rows

    assert m2rows.canary_row(_capture(ci_run_id=""))["status"] == "fail"
    assert m2rows.canary_row(_capture(commit=""))["status"] == "fail"
    unhashed = _capture()
    unhashed["scenarios"][0]["trace_sha256"] = ""
    row = m2rows.canary_row(unhashed)
    assert row["status"] == "fail"
    assert any(finding["kind"] == "unhashed_trace" for finding in row["findings"])


# --- M2-EGRESS and M2-PINS: the negative is the failure the row exists to catch ----------------


def test_the_egress_row_is_green_on_this_registry_and_names_the_hash(conn, monkeypatch, tmp_path):
    from pipe import egress, m2rows, paths

    monkeypatch.setattr(paths, "ROOT", tmp_path)
    egress.write(conn, tmp_path)
    row = m2rows.egress_row(conn, tmp_path)
    assert row["status"] == "pass", row["raw_output"]
    assert row["allowlist_sha256"] == egress.sha256(tmp_path)
    assert row["hosts"] == []


def test_the_egress_row_goes_red_when_the_allowlist_grants_a_host_nobody_cleared(
        conn, monkeypatch, tmp_path):
    """The failure this row exists to catch: a hand-edited allowlist granting an uncleared host."""
    from pipe import egress, m2rows, paths

    monkeypatch.setattr(paths, "ROOT", tmp_path)
    egress.write(conn, tmp_path)
    target = tmp_path / "fixtures" / "egress_allowlist.json"
    payload = json.loads(target.read_text(encoding="utf-8"))
    payload["hosts"] = ["evil.example"]
    target.write_text(json.dumps(payload), encoding="utf-8")
    row = m2rows.egress_row(conn, tmp_path)
    assert row["status"] == "fail", row["raw_output"]
    assert any(finding["kind"] == "grant_without_a_cleared_provider"
               and finding["host"] == "evil.example" for finding in row["findings"]), row["findings"]


def test_the_pins_row_is_green_and_goes_red_on_an_attempt_with_no_decision(conn, project):
    from pipe import m2rows, projects

    stage = projects.stage_row(conn, project["id"], "requirements")
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES ('00000000-0000-0000-0000-00000000dead', %s, 1, 0, 'author', 'T1', 'local-stub',
                'stub-author-v1', 'p', 'i', 'unrouted-probe', 'parked')
        ON CONFLICT (id) DO NOTHING
        """, (stage["id"],))
    row = m2rows.pins_row(conn)
    assert row["status"] == "fail", row["raw_output"]
    assert "00000000-0000-0000-0000-00000000dead" in row["unrouted"]
    db.x(conn, "DELETE FROM attempt WHERE id = '00000000-0000-0000-0000-00000000dead'")
    assert m2rows.pins_row(conn)["status"] == "pass", "with every attempt routed the row is green"


def test_the_pins_row_goes_red_when_a_pin_has_no_provenance(conn):
    from pipe import m2rows

    db.x(conn, "UPDATE stage_model_pin SET basis = '' WHERE stage_key = 'requirements' "
               "AND role = 'author'")
    try:
        row = m2rows.pins_row(conn)
    finally:
        db.x(conn, "UPDATE stage_model_pin SET basis = 'restored by the test' "
                   "WHERE stage_key = 'requirements' AND role = 'author'")
    assert row["status"] == "fail"
    assert any(finding["kind"] == "pin_without_provenance" for finding in row["findings"])


# --- M2-ROUTER and M2-PACKER ------------------------------------------------------------------


def test_the_router_check_faults_rows_that_disagree_with_their_decision():
    """The failure the row exists to catch, proved on rows the database will not let us build.

    It refuses a second decision for one attempt, and the data-class trigger refuses an attempt
    whose model moves to another provider, so a disagreement cannot be produced through the
    application. The check is therefore proved against rows: a decision naming another model, and
    two decisions for one attempt, are both findings.
    """
    from pipe import m2rows

    disagreeing = [{"attempt_id": "a1", "attempt_model": "stub-author-v1",
                    "attempt_provider": "local-stub", "decisions": 1,
                    "decision_model": "stub-critic-v1", "decision_provider": "local-stub"}]
    findings = m2rows.router_findings(disagreeing)
    assert [finding["kind"] for finding in findings] == ["decision_disagrees_with_the_attempt"]
    twice = [{"attempt_id": "a2", "attempt_model": "stub-author-v1",
              "attempt_provider": "local-stub", "decisions": 2,
              "decision_model": "stub-author-v1", "decision_provider": "local-stub"}]
    assert [finding["kind"] for finding in m2rows.router_findings(twice)] == [
        "decided_more_than_once"]
    unrouted = [{"attempt_id": "a3", "attempt_model": "stub-author-v1",
                 "attempt_provider": "local-stub", "decisions": 0,
                 "decision_model": None, "decision_provider": None}]
    assert [finding["kind"] for finding in m2rows.router_findings(unrouted)] == ["no_decision"]
    agreeing = [{"attempt_id": "a4", "attempt_model": "stub-author-v1",
                 "attempt_provider": "local-stub", "decisions": 1,
                 "decision_model": "stub-author-v1", "decision_provider": "local-stub"}]
    assert m2rows.router_findings(agreeing) == []


def test_the_database_refuses_a_second_decision_for_one_attempt(conn, project):
    """The invariant the router row rests on, proved where it is enforced."""
    from types import SimpleNamespace

    import psycopg
    import pytest as _pytest

    from pipe import pins, projects

    stage = projects.stage_row(conn, project["id"], "requirements")
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES ('00000000-0000-0000-0000-00000000beef', %s, 1, 0, 'author', 'T1', 'local-stub',
                'stub-author-v1', 'p', 'i', 'router-probe', 'parked')
        ON CONFLICT (id) DO NOTHING
        """, (stage["id"],))
    attempt_id = "00000000-0000-0000-0000-00000000beef"
    pins.record_decision(conn, attempt_id=attempt_id, stage_key="requirements", role="author",
                         activation=SimpleNamespace(provider="local-stub"), project=project)
    with _pytest.raises((psycopg.errors.UniqueViolation, psycopg.errors.RaiseException)):
        pins.record_decision(conn, attempt_id=attempt_id, stage_key="requirements",
                             role="author",
                             activation=SimpleNamespace(provider="local-stub"), project=project)


def test_the_packer_row_goes_red_when_protected_content_cannot_fit():
    """The failure the row exists to catch: a P0 that has to be cut to fit an over-budget input."""
    from pipe import context, m2rows

    items = [context.Item(key="brief", priority="P0", text="x" * 4000)]
    row = m2rows.packer_row(items, budget=100)
    assert row["status"] == "fail", row["raw_output"]
    assert any(finding["kind"] == "protected_content_does_not_fit" for finding in row["findings"])


def test_the_packer_row_is_green_when_it_drops_p3_and_keeps_every_protected_item():
    from pipe import context, m2rows

    items = [
        context.Item(key="brief", priority="P0", text="a" * 400),
        context.Item(key="contract", priority="P1", text="b" * 400),
        context.Item(key="notes", priority="P3", text="c" * 4000),
    ]
    row = m2rows.packer_row(items, budget=300)
    assert row["status"] == "pass", row["raw_output"]
    assert row["protected_keys"] == ["brief", "contract"]
    assert "notes" in row["removed"], row["removed"]


def test_the_packer_check_faults_a_pack_record_with_a_protected_item_missing():
    """The failure the row exists to catch, proved on a record the packer will not produce.

    The packer refuses rather than cutting P0 or P1, so a truncated protected item cannot be
    produced by calling it. The check is fed the record that would be produced if it did.
    """
    from pipe import m2rows

    doctored = {"kept_protected": ["contract"], "tokens": 200, "removed": ["brief"],
                "summarised": [], "pack_hash": "x"}
    findings = m2rows.packer_findings(doctored, ["brief", "contract"], 300)
    assert [finding["kind"] for finding in findings] == ["protected_item_cut"]
    assert findings[0]["key"] == "brief"
    assert m2rows.packer_findings({"kept_protected": ["brief", "contract"], "tokens": 200},
                                  ["brief", "contract"], 300) == []


# --- M2-ADAPTERS: the capture replay, and the malformed response that must not be a traceback ----


def test_the_adapters_row_replays_every_recorded_case_and_finds_them_classified():
    from pipe import m2rows

    row = m2rows.adapters_row(implemented=adapters.implemented, build=adapters.build)
    assert row["status"] == "pass", row["raw_output"]
    assert row["cases"] == 20, row["raw_output"]
    for adapter in ("gemini", "groq", "openrouter"):
        assert f"{adapter}/malformed: MalformedResponse" in row["raw_output"], row["raw_output"]


def test_the_adapters_row_goes_red_when_a_malformed_response_is_a_traceback():
    """The failure this row exists to catch: a crash where a classified failure belongs."""
    import json as _json

    from pipe import m2rows

    def crashing(adapter, prepared, answer):
        body = _json.loads(answer.raw)
        if "choices" not in body and "candidates" not in body:
            raise KeyError("choices")
        return adapter.parse(prepared, answer)

    row = m2rows.adapters_row(implemented=adapters.implemented, build=adapters.build, parser=crashing)
    assert row["status"] == "fail", row["raw_output"]
    kinds = {finding["kind"] for finding in row["findings"]}
    assert "unclassified_failure" in kinds, row["findings"]
    broken = {"malformed", "no_choices", "no_candidates"}
    assert any(finding["case"] in broken for finding in row["findings"]), row["findings"]


def test_the_adapters_row_goes_red_when_a_broken_case_stops_raising():
    """The other direction: a broken response parsed as if it were fine hides the defect."""
    from types import SimpleNamespace

    from pipe import m2rows

    parsed_ok = SimpleNamespace(output={}, usage=None)

    def lenient(adapter, prepared, answer):
        try:
            return adapter.parse(prepared, answer)
        except Exception:
            return parsed_ok

    row = m2rows.adapters_row(implemented=adapters.implemented, build=adapters.build, parser=lenient)
    assert row["status"] == "fail", row["raw_output"]
    assert any(finding["kind"] == "broken_case_not_classified" for finding in row["findings"]), (
        row["findings"])


# --- M2-BREAKERS: the row, and the open circuit that has no reason -------------------------------


def test_the_breakers_row_is_green_with_no_circuit_open(conn, project):
    from pipe import m2rows

    row = m2rows.breakers_row(conn)
    assert row["status"] == "pass", row["raw_output"]
    assert "circuits not closed: 0" in row["raw_output"], row["raw_output"]


def test_the_breakers_row_goes_red_when_a_circuit_is_open_without_failures(conn, project):
    """The failure the row exists to catch: the column written open by something that is not a
    provider failing. Three real failures open it legitimately; one does not."""
    from datetime import datetime, timedelta, timezone

    from pipe import breaker, m2rows

    db.x(conn, """
        INSERT INTO quota_state (provider_id, model_id, window_kind, used, reserved, "limit",
                                 resets_at)
        VALUES ('local-stub', 'stub-author-v1', 'day', 0, 0, NULL, %s)
        ON CONFLICT (provider_id, model_id, window_kind) DO NOTHING
        """, (datetime.now(timezone.utc) + timedelta(days=1),))
    breaker.record_transient_failure(conn, "local-stub", "stub-author-v1")
    row = m2rows.breakers_row(conn)
    assert row["status"] == "pass", "one failure is not an open circuit"
    db.x(conn, "UPDATE quota_state SET circuit = 'open', "
               "circuit_opened_at = now() WHERE provider_id = 'local-stub' "
               "AND model_id = 'stub-author-v1'")
    row = m2rows.breakers_row(conn)
    assert row["status"] == "fail", row["raw_output"]
    assert any(finding["kind"] == "open_without_failures" for finding in row["findings"]), (
        row["findings"])


def test_every_gate_in_the_set_has_a_row_builder():
    """Nine gates, nine builders: a gate with no builder is a row that cannot be written."""
    from pipe import m2rows, m2stage

    builders = {
        "M2-ROUTER": m2rows.router_row,
        "M2-ADAPTERS": m2rows.adapters_row,
        "M2-PINS": m2rows.pins_row,
        "M2-QUOTA": m2rows.quota_row,
        "M2-BREAKERS": m2rows.breakers_row,
        "M2-PACKER": m2rows.packer_row,
        "M2-EGRESS": m2rows.egress_row,
        "M2-CANARY": m2rows.canary_row,
        "M2-CHAOS": m2rows.chaos_row,
    }
    gates = sorted(gate["id"] for gate in m2stage.gate_set()["gates"])
    assert sorted(builders) == gates, (
        f"gates without a builder: {sorted(set(gates) - set(builders))}; "
        f"builders without a gate: {sorted(set(builders) - set(gates))}")


# --- the bundle path: rows become an artifact that names its own commit --------------------------


def _rows_for_every_gate(*, tree_hash: str | None = None) -> list[dict]:
    from pipe import m2rows, selfbundle

    tree_hash = tree_hash or selfbundle.source_tree(paths.ROOT)["tree_sha256"]
    return [{"gate": gate["id"], "version": gate["version"], "name": gate["name"],
             "status": "pass", "raw_output": f"{gate['id']}: recorded by the test",
             "source": "state", "source_tree_hash": tree_hash,
             "state_tables": {t: {"rows": 1, "sha256": "a" * 64} for t in
                              {**m2rows.STATE_TABLES, **m2rows.DRIVE_TABLES}.get(gate["id"], ())}}
            for gate in m2stage.gate_set()["gates"]]


def test_the_m2_path_records_the_rows_and_builds_a_bundle_that_names_its_tree(conn, store,
                                                                              tmp_path):
    from pipe import m2stage, projects, selfbundle

    tree = selfbundle.source_tree(paths.ROOT)
    record = _record(tmp_path, tree_hash=selfbundle.source_tree(paths.ROOT)["tree_sha256"])
    result = m2stage.build(conn, store, rows=_rows_for_every_gate(),
                           checklist=[{"id": "M2-01", "text": "x", "status": "open",
                                       "evidence": "", "reason": "r"}],
                           asks=["ASK 1 (reviewer): verdict."], record_dir=record)
    bundle = result["bundle"]
    assert bundle["stage_id"] == result["attempt"]["stage_id"]
    stage = projects.stage_row(conn, result["project"]["id"], m2stage.STAGE_KEY)
    assert stage["state"] == "in_review", stage["state"]
    rows = db.q(conn, "SELECT * FROM gate_result WHERE bundle_id = %s", (bundle["id"],))
    assert len(rows) == 9, [row["gate_def_id"] for row in rows]
    assert {row["source_tree_hash"] for row in rows} == {tree["tree_sha256"]}
    assert bundle["version_ids"], "the bundle carries the artifacts of the attempt"


def test_the_m2_path_refuses_evidence_from_another_tree(conn, store):
    """The refusal that keeps a row from being written from a tree the bundle does not name."""
    import pytest as _pytest

    from pipe import m2stage, selfbundle

    with _pytest.raises(selfbundle.BundleError, match="this bundle is tree"):
        m2stage.build(conn, store, rows=_rows_for_every_gate(tree_hash="b" * 64),
                      checklist=[], asks=[])


def test_the_m2_bundle_names_what_this_stage_did_not_measure(conn, store, tmp_path):
    """Section 10 carries the stage's own gaps, regenerated for M2 and not replayed from M1."""
    from pipe import bundles, m2stage, selfbundle

    record = _record(tmp_path, tree_hash=selfbundle.source_tree(paths.ROOT)["tree_sha256"])
    result = m2stage.build(conn, store, rows=_rows_for_every_gate(),
                           checklist=[{"id": "M2-01", "text": "x", "status": "open",
                                       "evidence": "", "reason": "r"}],
                           asks=json.loads((paths.fixtures_dir() / "m2_asks.json").read_text()),
                           record_dir=record)
    body = bundles.render_bundle(conn, store, result["bundle"]["id"])
    unmeasured = body.split("--- unmeasured or incomplete results ---", 1)[1]
    assert "20 tasks" in unmeasured, unmeasured
    assert "18 calls" in unmeasured, unmeasured
    assert "the first three are separate gates" not in unmeasured
    assert "31 successful battery executions" in body
    assert "this line claims no live provider call" in body
    assert "test_scenario2_an_external_attempt_is_recorded_and_fails_the_canary" in unmeasured
    assert "test_scenario2_the_permitted_loopback_call_succeeds_and_registers" in unmeasured
    assert selfbundle.source_tree(paths.ROOT)["tree_sha256"] == result["tree"]["tree_sha256"]


def test_a_row_that_cannot_say_where_its_numbers_came_from_is_refused(conn, store):
    """A row whose source is missing or invented is a row a reader has to guess about."""
    from pipe import m2stage, selfbundle

    for bad in (None, "", "somewhere"):
        rows = _rows_for_every_gate()
        rows[0]["source"] = bad
        with pytest.raises(selfbundle.BundleError, match="names no source"):
            m2stage.build(conn, store, rows=rows, checklist=[], asks=[])


def _record(tmp_path, *, tree_hash: str, gates: list[str] | None = None):
    """A run record laid out the way the gates job commits one."""
    from pipe import m2rows, paths, registry, selfbundle

    commit = selfbundle.source_tree(paths.ROOT)["commit"]
    record = tmp_path / "var" / "m2ev"
    record.mkdir(parents=True, exist_ok=True)
    (record / "m2-row-state.json").write_text(json.dumps({
        "schema_version": 2, "run_id": "48966614497", "commit": commit, "tree_sha256": tree_hash,
        "table_fingerprints": {t: {"rows": 1, "sha256": "a" * 64} for names in
                               {**m2rows.STATE_TABLES, **m2rows.DRIVE_TABLES}.values() for t in names}}),
        encoding="utf-8")
    if gates is None:
        gates = [g["id"] for g in registry.load_json(
            paths.fixtures_dir() / "m1_gate_set.json")["gates"]]
    (record / "evidence.json").write_text(json.dumps({
        "source_tree_hash": tree_hash, "source_commit": commit, "tree_changed_during_run": False,
        "gates": [{"id": gate, "exit_code": 0, "status": "pass", "started_at": "2026-12-12T00:00:00Z",
                   "source_tree_hash": tree_hash, "tool_version": "python 3.10"} for gate in gates]}), encoding="utf-8")
    return record


def test_signature_time_refuses_a_bundle_naming_another_tree(tmp_path):
    """The tree claim: a bundle quoting a record from another tree is quoting someone else's numbers."""
    from pipe import m2stage, selfbundle

    record = _record(tmp_path, tree_hash="a" * 64)
    with pytest.raises(selfbundle.BundleError, match="the bundle names tree"):
        m2stage.assert_record_matches(tmp_path, record_dir=record, tree_hash="b" * 64)


def test_signature_time_refuses_a_record_that_lost_a_gate(tmp_path):
    """The gate-set claim: a gate that disappeared between the run and the signature."""
    from pipe import m2stage, selfbundle

    record = _record(tmp_path, tree_hash="a" * 64, gates=["M1-TESTS", "M1-LINT"])
    with pytest.raises(selfbundle.BundleError, match="the gate set claims"):
        m2stage.assert_record_matches(tmp_path, record_dir=record, tree_hash="a" * 64)


def test_signature_time_passes_when_the_record_and_the_bundle_agree(tmp_path):
    from pipe import m2stage

    record = _record(tmp_path, tree_hash="a" * 64)
    answer = m2stage.assert_record_matches(tmp_path, record_dir=record, tree_hash="a" * 64)
    assert answer["tree_sha256"] == "a" * 64 and answer["run_id"] == "48966614497"
    assert len(answer["gates"]) == 31


def test_the_chaos_row_drives_the_seven_faults_and_loses_no_task(conn, project):
    """Seven faults, each answered as the plan says, and one attempt per task across the project."""
    from pipe import m2rows

    db.x(conn, "UPDATE stage_model_pin SET primary_model_id='stub-author-v1', fallback_model_ids='{}' "
               "WHERE stage_key='requirements' AND role='author'")
    row = m2rows.chaos_row(conn, project_id=project["id"])
    assert row["gate"] == "M2-CHAOS"
    assert sorted(set(row["faults"]) - {"no_lost_or_duplicated_task"}) == sorted(
        m2rows.CHAOS_FAULTS)
    assert row["status"] == "pass", row["raw_output"]
    facts = row["faults"]
    assert facts["rate_limit_mid_task"]["stage"] == "waiting_capacity"
    assert facts["daily_quota_exhausted_mid_stage"]["stage"] == "waiting_capacity"
    assert facts["five_hundred_burst"]["attempt"] == "parked" or facts["five_hundred_burst"]["stage"]
    assert facts["timeout"]["stage"] == "waiting_reconciliation"
    assert facts["malformed_json"]["stage"] == "repairing"
    assert facts["context_overflow"]["stage"] == "authoring"
    assert facts["full_outage_mid_stage"]["stage"] == "waiting_provider"
    assert facts["no_lost_or_duplicated_task"]["connect"]["retry_count"] == 1
    assert facts["no_lost_or_duplicated_task"]["read"]["retry_count"] == 0


def test_every_row_builder_declares_a_source_the_bundle_accepts():
    """A builder without a source produces a row the bundle refuses, and the refusal comes late.

    M2-CHAOS was written without the source decorator. The gate was in the set, its row built, and
    the bundle that was supposed to carry it refused it at the end of the night, after the run that
    proved the tree had finished. The check is on the source kind rather than on the function name,
    because that is what the recorder reads: every builder for a gate in the set is decorated with
    a kind the bundle accepts.
    """
    import ast
    import pathlib

    from pipe import m2rows, m2stage

    builders = {
        "M2-ROUTER": m2rows.router_row,
        "M2-ADAPTERS": m2rows.adapters_row,
        "M2-PINS": m2rows.pins_row,
        "M2-QUOTA": m2rows.quota_row,
        "M2-BREAKERS": m2rows.breakers_row,
        "M2-PACKER": m2rows.packer_row,
        "M2-EGRESS": m2rows.egress_row,
        "M2-CANARY": m2rows.canary_row,
        "M2-CHAOS": m2rows.chaos_row,
    }
    gates = sorted(gate["id"] for gate in m2stage.gate_set()["gates"])
    assert sorted(builders) == gates, "the builder map is not the gate set"

    tree = ast.parse(pathlib.Path(m2rows.__file__).read_text(encoding="utf-8"))
    declared: dict[str, object] = {}
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        for decorator in node.decorator_list:
            if (isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Name)
                    and decorator.func.id == "_with_source" and decorator.args):
                argument = decorator.args[0]
                declared[node.name] = getattr(argument, "value", None)

    undeclared = sorted(f"{gate} ({builder.__name__})" for gate, builder in builders.items()
                        if builder.__name__ not in declared)
    assert not undeclared, (
        f"row builders with no source line: {undeclared}. The bundle refuses such a row, so the "
        f"refusal would come after the run that proved the tree")
    unknown = {gate: declared[builder.__name__] for gate, builder in builders.items()
               if declared[builder.__name__] not in m2rows.SOURCE_MEANING}
    assert not unknown, (
        f"row builders naming a source the bundle does not accept: {unknown}; "
        f"accepted kinds are {sorted(m2rows.SOURCE_MEANING)}")


def test_the_chaos_row_goes_red_when_a_retry_duplicates_the_task(conn, project, monkeypatch):
    """The new check has to be able to fail, which the check it replaced could not.

    The old duplicate check grouped on (stage, round, inner) with a different inner index per fault,
    so it was true by construction. This plants the fact the new check reads - three rows for one
    task after its retry - and the row must report it rather than pass.
    """
    from pipe import m2rows

    monkeypatch.setattr(m2rows, "_probe_timeout_paths", lambda conn: {"passed": False})
    row = m2rows.chaos_row(conn, project_id=project["id"])
    assert row["status"] == "fail", row["raw_output"]
    assert any(finding["kind"] == "retry_duplicated_the_task" for finding in row["findings"]), (
        row["findings"])


def test_the_breakers_row_does_not_call_missing_source_stages_zero(conn):
    from pipe import m2rows

    row = m2rows.breakers_row(conn)
    assert row["status"] == "fail"
    assert row["parked"] is None
    assert "unknown (no source stages)" in row["raw_output"]


def test_the_bundle_refuses_a_state_row_with_a_different_table_hash(conn, store, tmp_path):
    from pipe import selfbundle

    tree = selfbundle.source_tree(paths.ROOT)["tree_sha256"]
    record = _record(tmp_path, tree_hash=tree)
    rows = _rows_for_every_gate(tree_hash=tree)
    target = next(row for row in rows if row["gate"] == "M2-PINS")
    target["state_tables"]["stage_model_pin"]["sha256"] = "b" * 64
    with pytest.raises(selfbundle.BundleError, match="M2-PINS did not read"):
        m2stage.build(conn, store, rows=rows, checklist=[], asks=[], record_dir=record)
