"""M2 step 3: stage pins record when they were made, and a pin that cannot serve refuses."""
from __future__ import annotations

import json

import psycopg
import pytest

from pipe import db, pins, projects, registry
from pipe.ids import stable_id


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
    adapter = adapters.build("gemini", transport=FixtureTransport({}))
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
    from pipe.adapters import FixtureTransport, Request, TransportError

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
    adapter = adapters.build("groq", transport=FixtureTransport({}))
    prepared = adapter.prepare(Request(model_id="m", system_prompt="s", context="c",
                                       response_schema={"type": "object"}))
    case = json.loads((root / "fixtures" / "adapters" / "groq.json").read_text())["cases"]["http_error"]
    adapter.transport = FixtureTransport({prepared.url: (case["status"], json.dumps(case["body"]))})
    return adapter
