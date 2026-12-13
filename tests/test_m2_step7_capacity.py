"""M2 step 7: the capacity classification and the park it earns.

The distinction this file exists for: a registry with active providers that may not receive this
project's data class is recoverable capacity and parks the stage, while a disabled provider, an
empty registry, a missing activation or a broken precondition is a refusal. The park is typed, it
writes no attempt, and it never moves the tier or the data class.
"""
from __future__ import annotations

import json

import pytest

from pipe import activation, db, paperrun, paths, projects, runner, state
from pipe.ids import stable_id

CONFIDENTIAL = "confidential"


def confidential_project(conn, store):
    project = projects.create_project(
        conn, name="confidential-canary", data_class=CONFIDENTIAL,
        frontend_pack_id="frontend-react", backend_pack_id="backend-node",
    )
    for brief_name, text in paperrun.GOLDEN_BRIEFS.items():
        projects.register_brief(conn, store, project["id"], brief_name, text, actor="test")
    return project


def set_stage(conn, stage, **fields):
    for key, value in fields.items():
        db.x(conn, f"UPDATE stage SET {key} = %s WHERE id = %s", (value, stage["id"]))
    return projects.stage_row(conn, stage["project_id"], stage["stage_key"])


def test_the_data_class_case_is_classified_as_capacity(conn, project, store):
    secret = confidential_project(conn, store)
    result = projects.availability(conn, secret)
    assert result.outcome == projects.ProviderAvailability.NO_PROVIDER_FOR_DATA_CLASS
    assert result.is_capacity is True
    assert result.data_class == CONFIDENTIAL
    # the exact set of the three local slots: a fourth candidate is a failure, not a widening
    assert set(result.candidates) == {"local-stub", "local-stub-critic",
                                      "local-escalation-author"}
    assert result.eligible == ()
    assert projects.availability(conn, project).outcome == projects.ProviderAvailability.ELIGIBLE


def test_a_disabled_registry_is_a_configuration_refusal_not_capacity(conn, store):
    secret = confidential_project(conn, store)
    db.x(conn, "UPDATE provider SET status = 'disabled'")
    result = projects.availability(conn, secret)
    assert result.outcome == projects.ProviderAvailability.NO_PROVIDER_CONFIGURED
    assert result.is_capacity is False


def test_an_empty_registry_is_a_configuration_refusal_not_capacity(conn, store):
    """No provider can serve this project: a configuration refusal, never capacity.

    The registry is emptied of the rows that make a provider a candidate, models and pins. The
    provider rows themselves stay, because a terms review is immutable history and its provider
    cannot be deleted out from under it: a provider with no enabled model is not a candidate, which
    is the state this property is about.
    """
    secret = confidential_project(conn, store)
    db.x(conn, "DELETE FROM stage_model_pin")
    db.x(conn, "DELETE FROM model_registry")
    result = projects.availability(conn, secret)
    assert result.outcome == projects.ProviderAvailability.NO_PROVIDER_CONFIGURED
    assert result.candidates == () and result.is_capacity is False


def test_activation_is_not_part_of_the_classification(conn, project):
    """An eligible provider is eligible whether or not anything is activated."""
    assert projects.availability(conn, project).outcome == projects.ProviderAvailability.ELIGIBLE
    # authorization is a separate refusal, and it never turns into capacity
    with pytest.raises(activation.ActivationRefused):
        activation.require_activated(paths.ROOT, "local-stub")


def test_a_confidential_project_parks_through_the_runner(conn, store, project, tmp_path):
    secret = confidential_project(conn, store)
    before = projects.stage_row(conn, secret["id"], "requirements")

    result = runner.run_stage(conn, store, secret["name"], "requirements", outdir=str(tmp_path),
                              replay_gates_for_test=True)

    assert result["parked"] is True
    assert result["state"] == "waiting_capacity"
    assert result["error_class"] == "capacity_unknown"
    assert result["attempt"] is None and result["retry_at"] is None
    assert result["availability"]["outcome"] == projects.ProviderAvailability.NO_PROVIDER_FOR_DATA_CLASS
    after = projects.stage_row(conn, secret["id"], "requirements")
    assert after["state"] == "waiting_capacity"
    assert after["tier"] == before["tier"]
    assert db.q1(conn, "SELECT data_class FROM project WHERE id = %s", (secret["id"],))["data_class"] == CONFIDENTIAL
    assert db.scalar(conn, "SELECT count(*) FROM attempt") == 0, "a park writes no attempt"
    assert db.scalar(conn, "SELECT count(*) FROM artifact_version") == 0, "a park writes no output"
    assert db.scalar(conn, "SELECT count(*) FROM artifact") == 0


def test_the_park_records_the_classification_it_was_made_from(conn, store, tmp_path):
    secret = confidential_project(conn, store)
    runner.run_stage(conn, store, secret["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    logged = db.q(conn, "SELECT payload_json FROM event_log WHERE type = 'stage.capacity_park'")
    assert len(logged) == 1
    payload = logged[0]["payload_json"]
    if isinstance(payload, str):
        payload = json.loads(payload)
    assert payload["availability"] == projects.ProviderAvailability.NO_PROVIDER_FOR_DATA_CLASS
    assert payload["data_class"] == CONFIDENTIAL
    assert payload["stage"] == "requirements"


def test_a_ready_stage_cannot_be_parked_without_the_capacity_condition(conn, project):
    stage = projects.stage_row(conn, project["id"], "requirements")
    with pytest.raises(state.TransitionRefused, match="not a capacity condition"):
        state.transition(conn, stage, "waiting_capacity", reason="arbitrary park")


def test_a_disabled_registry_cannot_park_a_stage(conn, store):
    secret = confidential_project(conn, store)
    db.x(conn, "UPDATE provider SET status = 'disabled'")
    stage = projects.stage_row(conn, secret["id"], "requirements")
    with pytest.raises(state.TransitionRefused, match="no_provider_configured"):
        state.transition(conn, stage, "waiting_capacity", reason="looks like capacity")


def test_recovery_requires_a_provider_that_may_serve_the_class(conn, store, tmp_path):
    secret = confidential_project(conn, store)
    runner.run_stage(conn, store, secret["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, secret["id"], "requirements")
    assert stage["state"] == "waiting_capacity"

    # still ineligible: the run re-classifies and stays parked, and the return edge refuses
    again = runner.run_stage(conn, store, secret["name"], "requirements", outdir=str(tmp_path),
                             replay_gates_for_test=True)
    assert again["parked"] is True
    with pytest.raises(state.TransitionRefused, match="no active enabled provider"):
        state.transition(conn, projects.stage_row(conn, secret["id"], "requirements"), "ready",
                         reason="blind resume")

    # the policy changes: the stub may now serve confidential, and the runner resumes
    db.x(conn, "UPDATE provider SET allowed_data_classes = '{synthetic,public,confidential}' "
               "WHERE id = 'local-stub'")
    resumed = runner.run_stage(conn, store, secret["name"], "requirements", outdir=str(tmp_path),
                               replay_gates_for_test=True)
    assert resumed["state"] == "in_review"
    assert projects.stage_row(conn, secret["id"], "requirements")["state"] == "in_review"


def test_a_parked_attempt_is_left_exactly_as_it_was(conn, store, tmp_path):
    secret = confidential_project(conn, store)
    db.x(conn, "UPDATE provider SET allowed_data_classes = '{synthetic,public,confidential}' "
               "WHERE id = 'local-stub'")
    stage = projects.stage_row(conn, secret["id"], "requirements")
    attempt_id = stable_id("attempt", stage["id"])
    db.x(
        conn,
        "INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,"
        " model_id, prompt_hash, input_bundle_hash, idempotency_key, status, retry_count)"
        " VALUES (%s, %s, 1, 0, 'author', 'T1', 'local-stub', 'stub-author-v1',"
        " 'p', 'i', 'k-canary-1', 'parked', 2)",
        (attempt_id, stage["id"]),
    )
    before = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))
    # the policy narrows after the attempt exists: now no provider may serve the class
    db.x(conn, "UPDATE provider SET allowed_data_classes = '{synthetic,public}'")
    set_stage(conn, stage, state="waiting_capacity")

    result = runner.run_stage(conn, store, secret["name"], "requirements", outdir=str(tmp_path),
                              replay_gates_for_test=True)

    assert result["parked"] is True
    after = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))
    assert after["id"] == before["id"]
    assert after["status"] == "parked"
    assert after["tier"] == before["tier"] == "T1"
    assert after["retry_count"] == before["retry_count"] == 2, "a park spends no retry"
    assert after["output_version_ids"] == []
    assert db.scalar(conn, "SELECT count(*) FROM attempt") == 1, "no second attempt is written"
    assert db.scalar(conn, "SELECT count(*) FROM artifact_version") == 0


def test_hard_refusals_stay_refusals(conn, store, project, tmp_path):
    # a disabled provider is a refusal, not capacity, for a project that needs it
    db.x(conn, "UPDATE provider SET status = 'disabled'")
    with pytest.raises(runner.RunRefused, match="no active enabled provider"):
        runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)

    # a broken precondition is a refusal too
    db.x(conn, "UPDATE provider SET status = 'active'")
    db.x(conn, "DELETE FROM pack_pair")
    with pytest.raises(runner.RunRefused, match="certified"):
        runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    assert db.scalar(conn, "SELECT count(*) FROM attempt") == 0


def test_the_diagnostic_problem_list_survives_the_classification(conn, store):
    secret = confidential_project(conn, store)
    problems = projects.preconditions(conn, secret, "requirements")
    assert f"no active enabled provider is allowed for data class {CONFIDENTIAL}" in problems
