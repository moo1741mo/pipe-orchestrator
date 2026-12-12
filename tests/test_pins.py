"""M2 step 3: stage pins record when they were made, and a pin that cannot serve refuses."""
from __future__ import annotations

import json
import subprocess
from datetime import date, timedelta
from pathlib import Path

import psycopg
import pytest

from pipe import db, failures, pins, policy, projects
from pipe.ids import stable_id

ROOT = Path(__file__).resolve().parents[1]
RECORD = "docs/00-m0-decisions/02-provider-terms.md"


def test_every_seeded_pin_records_its_date_its_model_and_its_capabilities(conn) -> None:
    rows = db.q(conn, "SELECT * FROM stage_model_pin ORDER BY stage_key, role")
    assert rows, "the seed must pin the stages"
    for row in rows:
        assert row["pinned_on"] is not None, row
        assert row["primary_model_id"], row
        assert row["pinned_by"], row
        assert isinstance(row["capabilities"], list)


def test_a_pin_without_a_date_cannot_be_inserted(conn) -> None:
    with pytest.raises(psycopg.errors.CheckViolation, match="stage_model_pin_dated"):
        db.x(conn, "INSERT INTO stage_model_pin (stage_key, role, tier, primary_model_id, "
                   "fallback_model_ids, pinned_on) VALUES ('design', 'critic', 'T2', "
                   "'stub-critic-v1', '{}', NULL)")


def test_a_pin_with_no_date_is_refused_at_run_time(conn, project) -> None:
    """A row that predates the date column is allowed to exist and is refused when it would run."""
    db.x(conn, "ALTER TABLE stage_model_pin DROP CONSTRAINT stage_model_pin_dated")
    db.x(conn, "UPDATE stage_model_pin SET pinned_on = NULL WHERE stage_key = 'requirements' "
               "AND role = 'author'")
    with pytest.raises(pins.PinRefused, match="has no date"):
        pins.assert_runnable(conn, stage_key="requirements", role="author",
                             activation=_Activation("local-stub"), project=project)


class _Activation:
    def __init__(self, provider: str, commit: str = "0" * 40) -> None:
        self.provider = provider
        self.commit = commit


def test_a_stage_refuses_when_its_pinned_provider_is_not_the_activated_one(conn, project) -> None:
    with pytest.raises(pins.PinRefused, match="does not move to another provider"):
        pins.assert_runnable(conn, stage_key="requirements", role="author",
                             activation=_Activation("some-other-provider"), project=project)
    with pytest.raises(pins.PinRefused, match="no provider is activated"):
        pins.assert_runnable(conn, stage_key="requirements", role="author",
                             activation=None, project=project)


def test_a_pin_whose_model_cannot_meet_the_data_class_is_refused(conn) -> None:
    # a project row with no content: only the data class matters to the refusal
    secret = projects.create_project(
        conn, name="classified-empty", data_class="confidential",
        frontend_pack_id="frontend-react", backend_pack_id="backend-node")
    with pytest.raises(pins.PinRefused, match="may not see"):
        pins.assert_runnable(conn, stage_key="requirements", role="author",
                             activation=_Activation("local-stub"), project=secret)


def test_a_pin_whose_model_lacks_a_required_capability_is_refused(conn, project) -> None:
    db.x(conn, "UPDATE stage_model_pin SET capabilities = '{json_schema,vision}' "
               "WHERE stage_key = 'requirements' AND role = 'author'")
    with pytest.raises(pins.PinRefused, match="lacks vision"):
        pins.assert_runnable(conn, stage_key="requirements", role="author",
                             activation=_Activation("local-stub"), project=project)


def test_a_disabled_model_is_refused(conn, project) -> None:
    db.x(conn, "UPDATE model_registry SET enabled = false WHERE id = 'stub-author-v1'")
    with pytest.raises(pins.PinRefused, match="disabled"):
        pins.assert_runnable(conn, stage_key="requirements", role="author",
                             activation=_Activation("local-stub"), project=project)


def test_a_valid_pin_is_returned_and_names_its_provider(conn, project) -> None:
    row = pins.assert_runnable(conn, stage_key="requirements", role="author",
                               activation=_Activation("local-stub"), project=project)
    assert row["primary_model_id"] == "stub-author-v1"
    assert row["provider_id"] == "local-stub"
    assert row["pinned_on"] is not None


def test_no_code_path_selects_a_provider_automatically(conn, project, monkeypatch) -> None:
    """With the pin on one provider and another activated, nothing is chosen for us."""
    built = []
    monkeypatch.setattr("pipe.adapters.build",
                        lambda *args, **kwargs: built.append(args) or "adapter")
    from pipe import router

    with pytest.raises(pins.PinRefused):
        pins.assert_runnable(conn, stage_key="requirements", role="author",
                             activation=_Activation("gemini"), project=project)
    assert built == [], "no adapter may be built for a provider the pin did not name"
    with pytest.raises(router.RoutingRefused):
        router.adapter_for({"provider_id": "local-stub"}, _Activation("gemini"))
    assert built == []


def test_a_missing_pin_is_refused_by_name(conn) -> None:
    with pytest.raises(pins.PinRefused, match="has no author pin"):
        pins.pin(conn, "no-such-stage", "author")


# --- the decision record ------------------------------------------------------

def _attempt(conn, project) -> str:
    stage = projects.stage_row(conn, project["id"], "requirements")
    attempt_id = stable_id("routed-attempt", stage["id"])
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES (%s, %s, 1, 0, 'author', 'T1', 'local-stub', 'stub-author-v1', 'p', 'i', %s, 'parked')
        """, (attempt_id, stage["id"], attempt_id))
    return attempt_id


def test_an_allowed_decision_names_the_pin_the_model_the_provider_and_both_checks(
        conn, project) -> None:
    attempt_id = _attempt(conn, project)
    row = pins.record_decision(conn, attempt_id=attempt_id, stage_key="requirements",
                               role="author", activation=_Activation("local-stub"),
                               project=project)
    assert row["decision"] == "allowed"
    assert row["pin_model_id"] == "stub-author-v1"
    assert row["provider_id"] == "local-stub"
    assert row["pinned_on"] is not None
    assert row["capability_ok"] is True and row["data_class_ok"] is True
    assert row["capabilities_required"] and row["allowed_data_classes"]
    assert row["activated_provider"] == "local-stub"


def test_a_refusal_is_recorded_with_its_reason(conn, project) -> None:
    row = pins.record_decision(conn, attempt_id=None, stage_key="requirements", role="author",
                               activation=_Activation("gemini"), project=project)
    assert row["decision"] == "refused"
    assert "activated provider" in row["reason"]


def test_a_decision_cannot_be_edited_deleted_or_taken_twice(conn, project) -> None:
    attempt_id = _attempt(conn, project)
    pins.record_decision(conn, attempt_id=attempt_id, stage_key="requirements", role="author",
                         activation=_Activation("local-stub"), project=project)
    with pytest.raises(psycopg.errors.UniqueViolation):
        pins.record_decision(conn, attempt_id=attempt_id, stage_key="requirements", role="author",
                             activation=_Activation("local-stub"), project=project)
    with pytest.raises(psycopg.errors.RaiseException, match="not edited or deleted"):
        db.x(conn, "UPDATE routing_decision SET decision = 'refused' WHERE attempt_id = %s",
             (attempt_id,))
    with pytest.raises(psycopg.errors.RaiseException, match="not edited or deleted"):
        db.x(conn, "DELETE FROM routing_decision WHERE attempt_id = %s", (attempt_id,))


def test_an_empty_allowlist_refuses_a_pin_that_names_a_provider(conn, project) -> None:
    """The pin is not a way around the activation gate, however well the adapter works."""
    from pathlib import Path

    from pipe import activation, adapters
    from pipe.adapters import FixtureTransport, Request

    root = Path(__file__).resolve().parents[1]
    assert adapters.implemented() == ["gemini", "groq", "openrouter"]
    # the gemini adapter works against its recorded answers ...
    adapter = adapters.build("gemini")
    adapter.transport = FixtureTransport({})
    prepared = adapter.prepare(Request(model_id="m", system_prompt="s", context="c",
                                       response_schema={"type": "object"}))
    status, body = json.loads((root / "fixtures" / "adapters" / "gemini.json").read_text())[
        "cases"]["valid"].values()
    adapter.transport = FixtureTransport({prepared.url: (status, json.dumps(body))})
    assert adapter.call(Request(model_id="m", system_prompt="s", context="c",
                                response_schema={"type": "object"})).parsed
    # ... and the activation gate still refuses, because the committed allowlist is empty
    with pytest.raises(activation.ActivationRefused):
        activation.require_activated(root, "gemini")
    row = pins.record_decision(conn, attempt_id=None, stage_key="requirements", role="author",
                               activation=None, project=project)
    assert row["decision"] == "refused" and "no provider is activated" in row["reason"]


def test_a_quota_failure_does_not_switch_providers(conn, project, monkeypatch) -> None:
    """An exhausted or failing provider is a parked stage, never a second provider."""
    from pipe import router
    from pipe.adapters import Request, TransportError

    adapter = _adapter_for_quota_test()
    built = []
    monkeypatch.setattr("pipe.adapters.build",
                        lambda key, **kwargs: built.append(key) or adapter)
    routed = router.adapter_for({"provider_id": "groq"}, _Activation("groq"))
    with pytest.raises(TransportError, match="429"):
        routed.call(Request(model_id="m", system_prompt="s", context="c",
                            response_schema={"type": "object"}))
    assert built == ["groq"], "no other provider may be built after a quota failure"


def _adapter_for_quota_test():
    import json
    from pathlib import Path

    from pipe import adapters
    from pipe.adapters import FixtureTransport, Request

    root = Path(__file__).resolve().parents[1]
    adapter = adapters.build("groq")
    adapter.transport = FixtureTransport({})
    prepared = adapter.prepare(Request(model_id="m", system_prompt="s", context="c",
                                       response_schema={"type": "object"}))
    case = json.loads((root / "fixtures" / "adapters" / "groq.json").read_text())["cases"]["http_error"]
    adapter.transport = FixtureTransport({prepared.url: (case["status"], json.dumps(case["body"]))})
    return adapter


# --- the pin's provenance, its fallback and the model's own terms (R9-13) ---------------------


def _set_pin(conn, *, model_row_id: str | None = None, fallbacks: list[str] | None = None,
             basis: str = "a test moves this pin", record: str = RECORD) -> None:
    """Move the requirements author pin, restating its provenance in the same statement.

    One statement, because the trigger refuses a model change that arrives before the new basis
    does: a two-step edit would be exactly the silent swap the trigger exists to stop.
    """
    sets = ["record_path = %s", "basis = %s"]
    params: list[object] = [record, basis]
    if model_row_id is not None:
        sets.append("primary_model_id = %s")
        params.append(model_row_id)
    if fallbacks is not None:
        sets.append("fallback_model_ids = %s")
        params.append(fallbacks)
    params += ["requirements", "author"]
    db.x(conn, f"UPDATE stage_model_pin SET {', '.join(sets)} WHERE stage_key = %s AND role = %s",
         tuple(params))


def _model(conn, model_row_id: str, *, provider: str = "local-stub", enabled: bool = True,
           terms_reference: str | None = "no terms to read: a local slot",
           terms_source: str | None = "local://test/no-terms",
           terms_checked_on: str | None = "2026-12-05") -> None:
    db.x(conn, "INSERT INTO model_registry (id, tier, provider_id, model_id, family, capabilities, "
               "enabled, terms_reference, terms_source, terms_checked_on) VALUES "
               "(%s, 'T1', %s, %s, 'test-family', '{json_schema}', %s, %s, %s, %s) "
               "ON CONFLICT (id) DO NOTHING",
         (model_row_id, provider, model_row_id, enabled, terms_reference, terms_source,
          terms_checked_on))


def _real_provider(conn) -> None:
    """A provider whose terms are a page, so the model's own terms are held to the age bound."""
    db.x(conn, "INSERT INTO provider (id, name, allowed_data_classes, terms_url, status) VALUES "
               "('prov-test', 'Test provider', '{synthetic,public}', "
               "'https://console.example/provider-terms', 'active') ON CONFLICT (id) DO NOTHING")


def test_every_seeded_pin_carries_provenance_and_its_model_carries_its_own_terms(conn) -> None:
    rows = db.q(conn, """
        SELECT p.*, m.terms_reference, m.terms_source, m.terms_checked_on
          FROM stage_model_pin p JOIN model_registry m ON m.id = p.primary_model_id
         ORDER BY p.stage_key, p.role
    """)
    assert rows
    for row in rows:
        assert row["record_path"], row
        assert row["basis"], row
        assert row["terms_reference"], row
        assert row["terms_source"], row
        assert row["terms_checked_on"], row


def test_the_provenance_of_every_seeded_pin_names_a_tracked_record_that_names_its_provider(
        conn) -> None:
    """Provenance that points nowhere is a sentence, not a record."""
    rows = db.q(conn, "SELECT * FROM stage_model_pin ORDER BY stage_key, role")
    for row in rows:
        tracked = subprocess.run(["git", "-C", str(ROOT), "ls-files", "--error-unmatch",
                                  row["record_path"]], capture_output=True, text=True)
        assert tracked.returncode == 0, f"{row['record_path']} is not tracked: {row}"
        text = (ROOT / row["record_path"]).read_text(encoding="utf-8")
        model = db.q1(conn, "SELECT provider_id FROM model_registry WHERE id = %s",
                      (row["primary_model_id"],))
        assert model["provider_id"] in text, (
            f"the record {row['record_path']} does not name the provider "
            f"{model['provider_id']!r} the pin runs on")


def test_a_pin_without_provenance_cannot_be_inserted(conn) -> None:
    db.x(conn, "DELETE FROM stage_model_pin WHERE stage_key = 'handoff' AND role = 'critic'")
    with pytest.raises(psycopg.errors.CheckViolation, match="stage_model_pin_provenance"):
        db.x(conn, "INSERT INTO stage_model_pin (stage_key, role, tier, primary_model_id, "
                   "fallback_model_ids, pinned_on) VALUES ('handoff', 'critic', 'T2', "
                   "'stub-critic-v1', '{}', '2026-12-05')")


def test_a_pin_with_no_provenance_is_refused_at_run_time(conn, project) -> None:
    db.x(conn, "ALTER TABLE stage_model_pin DROP CONSTRAINT stage_model_pin_provenance")
    db.x(conn, "UPDATE stage_model_pin SET record_path = NULL WHERE stage_key = 'requirements' "
               "AND role = 'author'")
    with pytest.raises(pins.PinRefused, match="names no decision record"):
        pins.assert_runnable(conn, stage_key="requirements", role="author",
                             activation=_Activation("local-stub"), project=project)


def test_a_pin_that_changes_its_model_must_restate_its_provenance(conn) -> None:
    _model(conn, "stub-author-v2")
    with pytest.raises(psycopg.errors.RaiseException, match="must restate its provenance"):
        db.x(conn, "UPDATE stage_model_pin SET primary_model_id = 'stub-author-v2' "
                   "WHERE stage_key = 'requirements' AND role = 'author'")
    _set_pin(conn, model_row_id="stub-author-v2", basis="a test pins the second stub author")
    row = db.q1(conn, "SELECT * FROM stage_model_pin WHERE stage_key = 'requirements' "
                      "AND role = 'author'")
    assert row["primary_model_id"] == "stub-author-v2"


def test_a_fallback_on_another_provider_is_refused_and_the_refusal_says_what_would_fix_it(
        conn, project) -> None:
    _model(conn, "critic-slot-v1", provider="local-stub-critic")
    _set_pin(conn, fallbacks=["critic-slot-v1"])
    with pytest.raises(pins.PinRefused) as refused:
        pins.assert_runnable(conn, stage_key="requirements", role="author",
                             activation=_Activation("local-stub"), project=project)
    message = str(refused.value)
    assert "a fallback on another provider is a provider change" in message
    assert "must name a model on 'local-stub'" in message


def test_a_fallback_with_no_registry_row_is_refused(conn, project) -> None:
    _set_pin(conn, fallbacks=["no-such-model"])
    with pytest.raises(pins.PinRefused, match="which has no registry row"):
        pins.assert_runnable(conn, stage_key="requirements", role="author",
                             activation=_Activation("local-stub"), project=project)


def test_a_disabled_fallback_is_refused(conn, project) -> None:
    _model(conn, "stub-author-off", enabled=False)
    _set_pin(conn, fallbacks=["stub-author-off"])
    with pytest.raises(pins.PinRefused, match="which is disabled"):
        pins.assert_runnable(conn, stage_key="requirements", role="author",
                             activation=_Activation("local-stub"), project=project)


def test_a_disabled_primary_names_the_fallback_and_why_it_is_not_used_automatically(
        conn, project) -> None:
    _model(conn, "stub-author-off", enabled=False)
    _model(conn, "stub-author-spare")
    _set_pin(conn, model_row_id="stub-author-off", fallbacks=["stub-author-spare"])
    with pytest.raises(pins.PinRefused) as refused:
        pins.assert_runnable(conn, stage_key="requirements", role="author",
                             activation=_Activation("local-stub"), project=project)
    assert "names stub-author-spare as fallback" in str(refused.value)
    assert "does not switch to it on its own" in str(refused.value)


def test_a_model_with_no_terms_of_its_own_cannot_be_pinned(conn, project) -> None:
    _model(conn, "stub-author-noterms", terms_reference=None, terms_source=None,
           terms_checked_on=None)
    _set_pin(conn, model_row_id="stub-author-noterms")
    with pytest.raises(pins.PinRefused) as refused:
        pins.assert_runnable(conn, stage_key="requirements", role="author",
                             activation=_Activation("local-stub"), project=project)
    message = str(refused.value)
    assert "records no terms of its own" in message
    assert "pipe policy set-model-terms" in message, "a refusal names the command that fixes it"


def test_terms_older_than_the_window_bound_are_unverified_rather_than_current(conn, project) -> None:
    """One bound, not two: the terms reading ages out on the same number the minute window uses."""
    assert failures.WINDOW_MEASURED_MAX_AGE_DAYS == 30, "a source literal with a test"
    _real_provider(conn)
    today = date.today()
    _model(conn, "prov-test-v1", provider="prov-test",
           terms_source="https://console.example/model-terms",
           terms_checked_on=(today - timedelta(days=failures.WINDOW_MEASURED_MAX_AGE_DAYS)).isoformat())
    _set_pin(conn, model_row_id="prov-test-v1")
    row = pins.assert_runnable(conn, stage_key="requirements", role="author",
                               activation=_Activation("prov-test"), project=project)
    assert row["primary_model_id"] == "prov-test-v1", "the bound itself is still current"

    db.x(conn, "UPDATE model_registry SET terms_checked_on = %s WHERE id = 'prov-test-v1'",
         ((today - timedelta(days=failures.WINDOW_MEASURED_MAX_AGE_DAYS + 1)).isoformat(),))
    with pytest.raises(pins.PinRefused) as refused:
        pins.assert_runnable(conn, stage_key="requirements", role="author",
                             activation=_Activation("prov-test"), project=project)
    message = str(refused.value)
    assert "unverified rather than current" in message
    assert "past the 30-day bound" in message


def test_a_model_on_a_real_provider_cannot_cite_a_local_terms_source(conn, project) -> None:
    """The exemption follows the provider, so a model cannot dodge the age bound by writing one."""
    _real_provider(conn)
    _model(conn, "prov-test-v1", provider="prov-test", terms_source="local://test/no-terms")
    _set_pin(conn, model_row_id="prov-test-v1")
    with pytest.raises(pins.PinRefused, match="not a page that can be re-read"):
        pins.assert_runnable(conn, stage_key="requirements", role="author",
                             activation=_Activation("prov-test"), project=project)


def test_the_terms_command_records_a_fresh_reading_and_makes_the_pin_serve_again(conn, project) -> None:
    _real_provider(conn)
    old = (date.today() - timedelta(days=failures.WINDOW_MEASURED_MAX_AGE_DAYS + 5)).isoformat()
    _model(conn, "prov-test-v1", provider="prov-test",
           terms_source="https://console.example/model-terms", terms_checked_on=old)
    _set_pin(conn, model_row_id="prov-test-v1")
    with pytest.raises(pins.PinRefused, match="unverified rather than current"):
        pins.assert_runnable(conn, stage_key="requirements", role="author",
                             activation=_Activation("prov-test"), project=project)
    policy.set_model_terms(conn, "prov-test-v1",
                           reference="We do not train on your Inputs or Outputs.",
                           source="https://console.example/model-terms",
                           checked_on=date.today().isoformat(),
                           owner="owner", reason="the terms were re-read on the console")
    row = pins.assert_runnable(conn, stage_key="requirements", role="author",
                               activation=_Activation("prov-test"), project=project)
    assert row["primary_model_id"] == "prov-test-v1"
    assert "do not train" in row["terms_reference"]
    event = db.q1(conn, "SELECT * FROM event_log WHERE type = 'model.terms_recorded' "
                        "ORDER BY id DESC LIMIT 1")
    assert event is not None, "a terms change is an audit event"


def test_a_terms_refusal_is_written_on_the_decision_row(conn, project) -> None:
    """One list of reasons, so a reason that refuses a stage also reaches the record of the refusal."""
    _real_provider(conn)
    stale = (date.today() - timedelta(days=failures.WINDOW_MEASURED_MAX_AGE_DAYS + 3)).isoformat()
    _model(conn, "prov-test-v1", provider="prov-test",
           terms_source="https://console.example/model-terms", terms_checked_on=stale)
    _set_pin(conn, model_row_id="prov-test-v1")
    decision = pins.record_decision(conn, attempt_id=None, stage_key="requirements", role="author",
                                    activation=_Activation("prov-test"), project=project)
    assert decision["decision"] == "refused"
    assert "unverified rather than current" in decision["reason"]
    assert "pipe policy set-model-terms" in decision["reason"]


def test_the_allowed_classes_are_parsed_rather_than_matched_as_text() -> None:
    """The data-class check is membership, not substring.

    The driver hands the enum array over as its text form, so ``project_class in allowed`` was a
    substring test: a class whose name is a prefix of an allowed one answered yes. The registry's
    names do not happen to collide today, which is why nothing failed; the parse is what makes the
    check a membership test rather than a coincidence.
    """
    # data_classes returns the documented sorted list, so the two shapes are compared as the
    # classes they are rather than as the order the driver happened to hand them over in.
    assert set(pins.data_classes("{synthetic,public}")) == {"synthetic", "public"}
    assert pins.data_classes("{synthetic,public}") == ["public", "synthetic"], (
        "the parser returns one entry per class in the sorted order it documents")
    assert len(pins.data_classes("{synthetic,public}")) == 2
    assert pins.data_classes(["synthetic", "public"]) == ["public", "synthetic"]
    assert pins.data_classes(None) == []
    allowed_text = "{synthetic,public}"
    assert "synt" in allowed_text, "this is the defect shape: a prefix answers yes against the text"
    assert "synt" not in pins.data_classes(allowed_text), (
        "a class name that is a prefix of an allowed one passed the data-class check")
    assert "public" not in pins.data_classes("{synthetic}"), (
        "a class that is not allowed passed because of how the array was read")
