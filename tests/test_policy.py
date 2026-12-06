"""D-29: the seed inserts, the owner decides, and a disabled provider takes no work.

Round 4's seed upserted provider.allowed_data_classes, pack status and certified_at and
the stage approval and round limits from a fixture on every run, which contradicts plan
rule 9 ("owner only, by hand"), and nothing read provider.status, so the breach runbook's
first step only changed a column.
"""
from __future__ import annotations

import psycopg
import pytest

from pipe import db, projects, registry, runner
from pipe.ids import stable_id


def test_the_seed_refuses_to_widen_a_providers_data_classes(conn):
    """The fixture is not an update path: a database that disagrees is an error."""
    db.x(conn, "UPDATE provider SET allowed_data_classes = '{synthetic,public,confidential}' "
               "WHERE id = 'local-stub'")
    with pytest.raises(RuntimeError, match="owner-only"):
        registry.seed(conn)


def test_the_seed_refuses_to_change_a_packs_certification(conn):
    db.x(conn, "UPDATE pack SET status = 'coming_soon' WHERE id = 'frontend-react'")
    with pytest.raises(RuntimeError, match="owner-only"):
        registry.seed(conn)


def test_the_owner_command_changes_classes_and_records_an_audit_event(conn):
    from pipe import policy

    out = policy.set_provider_classes(conn, "local-stub", ["synthetic"], owner="owner@example",
                                      reason="terms re-read on 2026-12-06")
    assert out["changed"] is True
    assert out["after"] == ["synthetic"]
    row = db.q1(conn, "SELECT actor, payload_json FROM event_log "
                      "WHERE type = 'provider.classes_changed' ORDER BY id DESC LIMIT 1")
    assert row["actor"] == "owner@example"
    assert row["payload_json"]["reason"] == "terms re-read on 2026-12-06"


def test_a_policy_change_needs_an_owner_and_a_reason(conn):
    from pipe import policy

    with pytest.raises(policy.PolicyError, match="owner"):
        policy.set_provider_classes(conn, "local-stub", ["synthetic"], owner="  ", reason="x")
    with pytest.raises(policy.PolicyError, match="reason"):
        policy.set_provider_status(conn, "local-stub", "disabled", owner="owner", reason=" ")


def test_a_disabled_provider_is_not_an_allowed_provider(conn, project):
    from pipe import policy

    for provider in ("local-stub", "local-stub-critic", "local-escalation-author"):
        policy.set_provider_status(conn, provider, "disabled", owner="owner",
                                   reason="breach runbook step 1")
    problems = projects.preconditions(conn, project, "requirements")
    assert any("no active enabled provider is allowed" in p for p in problems)


def test_the_trigger_refuses_an_attempt_from_a_disabled_provider(conn, project):
    from pipe import policy

    policy.set_provider_status(conn, "local-stub", "disabled", owner="owner",
                               reason="breach runbook step 1")
    stage = projects.stage_row(conn, project["id"], "requirements")
    model = db.q1(conn, "SELECT provider_id, model_id FROM model_registry "
                        "WHERE provider_id = 'local-stub' ORDER BY id LIMIT 1")
    with pytest.raises(psycopg.errors.RaiseException, match="only an active provider"):
        db.x(
            conn,
            """
            INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                                 model_id, prompt_hash, input_bundle_hash, status, idempotency_key)
            VALUES (%s, %s, 1, 0, 'author', 'T1', %s, %s, 'p', 'b', 'parked', 'k-disabled')
            """,
            (stable_id("attempt", "disabled"), stage["id"], model["provider_id"], model["model_id"]),
        )


def test_the_run_stops_before_any_attempt_when_every_provider_is_disabled(conn, project, store, tmp_path):
    from pipe import policy

    for provider in ("local-stub", "local-stub-critic", "local-escalation-author"):
        policy.set_provider_status(conn, provider, "disabled", owner="owner", reason="breach drill")
    with pytest.raises(runner.RunRefused, match="no active enabled provider"):
        runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path))
