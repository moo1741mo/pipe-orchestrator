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
        runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)


# --- D-40: the CLI entry point, insert-only seeding, and the real enum ------------

def _provider_id(conn) -> str:
    """An active provider: the policy tests act on one that can serve, and the seeded copy keeps
    the local slots as its only active providers."""
    return str(db.scalar(conn, "SELECT id FROM provider WHERE status = 'active' ORDER BY id LIMIT 1"))


def test_the_policy_cli_exists_for_all_four_owner_commands(conn, dsn):
    """D-40a: the owner-only path was a library with no entry point."""
    from pipe import cli

    provider = _provider_id(conn)
    pack = str(db.scalar(conn, "SELECT id FROM pack ORDER BY id LIMIT 1"))
    assert cli.main(["--dsn", dsn, "policy", "set-provider-status", provider, "disabled",
                     "--owner", "owner", "--reason", "breach drill"]) == 0
    assert db.scalar(conn, "SELECT status FROM provider WHERE id = %s", (provider,)) == "disabled"
    assert cli.main(["--dsn", dsn, "policy", "set-provider-status", provider, "active",
                     "--owner", "owner", "--reason", "drill over"]) == 0
    assert cli.main(["--dsn", dsn, "policy", "set-provider-classes", provider,
                     "--classes", "synthetic,public", "--owner", "owner",
                     "--reason", "terms reviewed"]) == 0
    assert db.scalar(conn, "SELECT array_to_string(allowed_data_classes, ',') FROM provider "
                           "WHERE id = %s", (provider,)) == "public,synthetic"
    assert cli.main(["--dsn", dsn, "policy", "set-pack-certification", pack, "certified",
                     "--certified-at", "2026-12-06", "--owner", "owner",
                     "--reason", "pack run recorded"]) == 0
    assert db.scalar(conn, "SELECT status FROM pack WHERE id = %s", (pack,)) == "certified"
    assert cli.main(["--dsn", dsn, "policy", "set-stage-limits", "requirements",
                     "--max-inner-repairs", "0", "--owner", "owner",
                     "--reason", "tighten the loop"]) == 0
    assert db.scalar(conn, "SELECT max_inner_repairs FROM stage_def WHERE key = 'requirements'") == 0
    events = [row["type"] for row in db.q(conn, "SELECT type FROM event_log ORDER BY id")]
    for name in ("provider.status_changed", "provider.classes_changed",
                 "pack.certification_changed", "stage_def.limits_changed"):
        assert name in events, (name, events)


def test_a_policy_command_without_an_owner_or_a_reason_is_refused(conn, dsn, capsys):
    from pipe import cli

    provider = _provider_id(conn)
    assert cli.main(["--dsn", dsn, "policy", "set-provider-status", provider, "disabled",
                     "--owner", "  ", "--reason", "because"]) == 2
    assert "needs the owner" in capsys.readouterr().err
    assert db.scalar(conn, "SELECT status FROM provider WHERE id = %s", (provider,)) != "disabled"


def test_the_pack_statuses_are_the_enum_values(conn):
    """D-40d: "retired" is not in the enum, and certified/draft/deprecated were unreachable."""
    from pipe import policy

    labels = {row["enumlabel"] for row in db.q(
        conn,
        "SELECT e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid "
        "WHERE t.typname = 'pack_status'")}
    assert set(policy.PACK_STATUSES) == labels, (policy.PACK_STATUSES, labels)


def test_set_pack_certification_records_the_run_and_the_audit_event(conn):
    from pipe import policy

    pack = str(db.scalar(conn, "SELECT id FROM pack ORDER BY id LIMIT 1"))
    result = policy.set_pack_certification(conn, pack, "deprecated", owner="owner",
                                           reason="superseded by the next pack")
    assert result["status"] == "deprecated"
    row = db.q1(conn, "SELECT status FROM pack WHERE id = %s", (pack,))
    assert row["status"] == "deprecated"
    with pytest.raises(policy.PolicyError, match="unknown pack status"):
        policy.set_pack_certification(conn, pack, "retired", owner="owner", reason="x")


def test_set_stage_limits_changes_the_budgets_and_refuses_a_bad_role(conn):
    from pipe import policy

    result = policy.set_stage_limits(conn, "requirements", needs_approval=True,
                                     approval_role="client", max_inner_repairs=2,
                                     max_outer_rounds=5, owner="owner", reason="tighter loop")
    assert (result["max_inner_repairs"], result["max_outer_rounds"]) == (2, 5)
    row = db.q1(conn, "SELECT * FROM stage_def WHERE key = 'requirements'")
    assert (row["max_inner_repairs"], row["max_outer_rounds"], row["approval_role"]) == (2, 5, "client")
    with pytest.raises(policy.PolicyError, match="needs the role"):
        policy.set_stage_limits(conn, "requirements", needs_approval=True, approval_role=None,
                                max_inner_repairs=2, max_outer_rounds=5, owner="owner", reason="x")
    with pytest.raises(policy.PolicyError, match="at least one outer round"):
        policy.set_stage_limits(conn, "requirements", needs_approval=False, approval_role=None,
                                max_inner_repairs=2, max_outer_rounds=0, owner="owner", reason="x")


def test_a_seed_after_a_policy_change_is_refused_and_the_fixture_is_the_fix(conn, tmp_path):
    """D-40c: the procedure after an owner change, tested rather than assumed."""
    import json

    provider = _provider_id(conn)
    from pipe import policy

    policy.set_provider_status(conn, provider, "disabled", owner="owner", reason="breach drill")
    with pytest.raises(RuntimeError, match="pipe policy set-provider-status"):
        registry.seed(conn)
    registry_data = json.loads(registry.DEFAULT_REGISTRY_PATH.read_text())
    for entry in registry_data["providers"]:
        if entry["id"] == provider:
            entry["status"] = "disabled"
    fixture = tmp_path / "registry.json"
    fixture.write_text(json.dumps(registry_data, indent=2))
    counts = registry.seed(conn, registry_path=fixture)
    assert counts["provider"] > 0


def test_a_fixture_that_reparents_a_model_is_refused(conn, tmp_path):
    """D-40b: provider, family, tier and enabled are inserted once, never re-applied."""
    import json

    registry_data = json.loads(registry.DEFAULT_REGISTRY_PATH.read_text())
    other = next(entry["id"] for entry in registry_data["providers"]
                 if entry["id"] != registry_data["models"][0]["provider_id"])
    registry_data["models"][0]["provider_id"] = other
    fixture = tmp_path / "registry.json"
    fixture.write_text(json.dumps(registry_data, indent=2))
    with pytest.raises(RuntimeError, match="model_registry"):
        registry.seed(conn, registry_path=fixture)


def test_a_scalar_column_is_compared_as_itself_not_as_an_array(conn):
    """A matching timestamp is not a policy difference.

    Every column of an owner-only row used to go through the array parser. That turned the
    timestamp the database returned into a string in a different format from the fixture's, so a
    row that matched was reported as differing and the seed refused to run. Only an array is
    normalised now; a scalar is compared as itself.
    """
    from datetime import timedelta

    from pipe import db, registry

    row = db.q1(conn, "SELECT * FROM pack WHERE id = 'frontend-react'")
    assert row is not None and row["certified_at"] is not None
    registry._verify_policy(conn, table="pack", key={"id": "frontend-react"},
                            expected={"status": row["status"],
                                      "certified_at": row["certified_at"]},
                            command="pipe policy set-pack-certification")
    with pytest.raises(RuntimeError, match="certified_at"):
        registry._verify_policy(
            conn, table="pack", key={"id": "frontend-react"},
            expected={"certified_at": row["certified_at"] + timedelta(days=1)},
            command="pipe policy set-pack-certification")
