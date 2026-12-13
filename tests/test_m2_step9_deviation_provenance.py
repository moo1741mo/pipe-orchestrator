"""M2 step 9: the deviation flag and attempt provenance.

The acceptance criteria are the test names. The flag cannot disagree with the ids in the database
at all, the pin is captured when the attempt is constructed and a later pin change does not rewrite
history, a dormant provider is refused at the authoritative attempt boundary rather than at router
selection, the bundle enumerates every deviating served call and states zero when there are none,
and deviation and reduced context are independent across all four combinations.
"""
from __future__ import annotations

import ast
import json
import uuid
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg.rows import dict_row

from pipe import activation, attempts, bundles, db, eligibility, migrate, projects, registry, runner

ROOT = Path(__file__).resolve().parents[1]
PINNED = "stub-author-v1"
PINNED_PROVIDER = "local-stub"
OTHER = "escalation-author-r4"
OTHER_PROVIDER = "local-escalation-author"


def _registry_model_id(conn: psycopg.Connection, model_id: str) -> str:
    row = db.q1(conn, "SELECT id FROM model_registry WHERE model_id = %s", (model_id,))
    assert row is not None
    return row["id"]


def _insert_attempt(conn: psycopg.Connection, stage: dict[str, Any], *, attempt_id: str | None = None,
                    model: str = PINNED, provider: str = PINNED_PROVIDER,
                    pinned_model: str | None = PINNED, pinned_provider: str | None = PINNED_PROVIDER,
                    serving_model: str | None = None, serving_provider: str | None = None,
                    transport: str | None = None, is_deviation: bool = False,
                    reason: str | None = None, status: str = "ok",
                    pack_hash: str | None = None,
                    reduction: dict[str, Any] | None = None, inner_index: int = 0,
                    kind: str = "author", outer_round: int | None = None) -> str:
    """A row written the way the attempt boundary would write it, or deliberately not."""
    attempt_id = attempt_id or str(uuid.uuid4())
    db.x(
        conn,
        """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id, model_id,
                             pinned_model_id, pinned_provider_id, pin_revision,
                             serving_model_id, serving_provider_id, serving_transport,
                             is_deviation, deviation_reason, pack_hash, reduction_record,
                             prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES (%s, %s, %s, %s, %s, 'T1', %s, %s, %s, %s, 'rev-test', %s, %s, %s, %s, %s, %s, %s,
                'p', 'i', %s, %s)
        """,
        (attempt_id, stage["id"], outer_round or stage["outer_round"], inner_index, kind,
         provider, model, pinned_model, pinned_provider, serving_model, serving_provider,
         transport, is_deviation, reason, pack_hash,
         json.dumps(reduction) if reduction is not None else None, attempt_id, status),
    )
    return attempt_id


def _created(conn: psycopg.Connection, stage: dict[str, Any], *, inner_index: int = 0,
             kind: str = "author") -> dict[str, Any]:
    pin = registry.model_pin(conn, stage["stage_key"], "author")
    assert pin is not None
    row, _ = attempts.get_or_create(conn, stage=stage, kind=kind, inner_index=inner_index, pin=pin,
                                    prompt_hash="h", input_bundle_hash="b", input_version_ids=[])
    return row


def _section(text: str) -> str:
    """The rendered deviations section: from its heading to the next numbered section."""
    assert "--- model deviations ---" in text
    body = text.split("--- model deviations ---", 1)[1]
    return body.split("\n2. GATE SUMMARY TABLE", 1)[0]


# 1. The invariant is unrepresentable, not merely rejected by a caller -------------------------

def test_the_flag_and_the_ids_cannot_disagree_in_the_database(conn, project):
    stage = projects.stage_row(conn, project["id"], "requirements")
    # different models with the flag false
    with pytest.raises(psycopg.errors.CheckViolation, match="attempt_deviation_matches_ids"):
        _insert_attempt(conn, stage, serving_model=OTHER, serving_provider=OTHER_PROVIDER,
                        transport="stub", is_deviation=False, reason="a reason")
    # identical models with the flag true
    with pytest.raises(psycopg.errors.CheckViolation, match="attempt_deviation_matches_ids"):
        _insert_attempt(conn, stage, serving_model=PINNED, serving_provider=PINNED_PROVIDER,
                        transport="stub", is_deviation=True, reason="a reason")
    # a completed attempt that names no serving model
    with pytest.raises(psycopg.errors.CheckViolation, match="attempt_completed_has_serving_model"):
        _insert_attempt(conn, stage, status="ok")
    assert db.q1(conn, "SELECT count(*) AS n FROM attempt")["n"] == 0, \
        "none of the three unrepresentable rows was written"
    # the shape that is representable, so the refusals above are about the ids and not the insert
    ok_id = _insert_attempt(conn, stage, serving_model=OTHER, serving_provider=OTHER_PROVIDER,
                            transport="stub", is_deviation=True, reason="the pin was unavailable")
    row = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (ok_id,))
    assert row["is_deviation"] is True and row["serving_model_id"] == OTHER


def test_finish_refuses_a_flag_that_disagrees_with_the_ids(conn, project):
    stage = projects.stage_row(conn, project["id"], "requirements")
    row = _created(conn, stage)
    with pytest.raises(attempts.AttemptInvalid, match="disagrees with the ids"):
        attempts.finish(conn, row["id"], status="ok", serving_model_id=OTHER,
                        serving_provider_id=OTHER_PROVIDER, serving_transport="stub",
                        deviation_reason="a reason", is_deviation=False)
    with pytest.raises(attempts.AttemptInvalid, match="disagrees with the ids"):
        attempts.finish(conn, row["id"], status="ok", serving_transport="stub", is_deviation=True)
    with pytest.raises(attempts.AttemptInvalid, match="must say why"):
        attempts.finish(conn, row["id"], status="ok", serving_model_id=OTHER,
                        serving_provider_id=OTHER_PROVIDER, serving_transport="stub")
    with pytest.raises(attempts.AttemptInvalid, match="must name the model and provider"):
        attempts.finish(conn, row["id"], status="ok")
    with pytest.raises(attempts.AttemptInvalid, match="must say which transport"):
        attempts.finish(conn, row["id"], status="ok", serving_model_id=PINNED,
                        serving_provider_id=PINNED_PROVIDER)
    kept = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (row["id"],))
    assert kept["status"] == "parked" and kept["serving_model_id"] is None, \
        "a refused finish leaves the row exactly as it was"


# 2. A dormant provider is refused at the attempt boundary --------------------------------------

def test_a_dormant_provider_is_refused_at_the_attempt_boundary(conn, project):
    """No router runs here at all: this is the boundary itself, called directly."""
    stage = projects.stage_row(conn, project["id"], "requirements")
    row = _created(conn, stage)
    with pytest.raises(eligibility.ProviderNotEligible, match="in the registry but is not activated"):
        attempts.finish(conn, row["id"], status="ok", serving_model_id=OTHER,
                        serving_provider_id=OTHER_PROVIDER, serving_transport="live",
                        deviation_reason="cross-provider fallback")
    with pytest.raises(eligibility.ProviderNotEligible, match="no registry row"):
        attempts.finish(conn, row["id"], status="ok", serving_model_id="ghost-model",
                        serving_provider_id="ghost-provider", serving_transport="live",
                        deviation_reason="a provider nobody registered")
    kept = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (row["id"],))
    assert kept["status"] == "parked" and kept["serving_model_id"] is None, \
        "the refusal happens before anything is written about the call"


def test_an_activated_provider_passes_and_the_fixture_stays_off_the_allowlist(conn, project):
    """The isolated authorization fixture: proof the check is a check, not a wall."""
    before = json.loads((ROOT / "fixtures/provider_activation.json").read_text())["entries"]
    stage = projects.stage_row(conn, project["id"], "requirements")
    row = _created(conn, stage)
    fixture = activation.Activation(provider=OTHER_PROVIDER, activated_on="2026-12-08",
                                    record_path="fixtures/isolated-authorization-fixture.json",
                                    record_sha256="0" * 64, decision_quote="fixture quote",
                                    commit="fixture-commit")
    finished = attempts.finish(conn, row["id"], status="ok", serving_model_id=OTHER,
                               serving_provider_id=OTHER_PROVIDER, serving_transport="live",
                               deviation_reason="authorization fixture", resolver=lambda _pid: fixture)
    assert finished["serving_transport"] == "live" and finished["is_deviation"] is True
    assert json.loads((ROOT / "fixtures/provider_activation.json").read_text())["entries"] == before, \
        "the fixture is a function argument, never a change to the committed allowlist"


# 3. The pin is captured at call time ----------------------------------------------------------

def test_the_pin_is_captured_at_call_time(conn, project):
    stage = projects.stage_row(conn, project["id"], "requirements")
    before = _created(conn, stage, inner_index=0)
    assert before["pinned_model_id"] == PINNED and before["pinned_provider_id"] == PINNED_PROVIDER
    assert before["pin_revision"], "the pin in force is recorded on the row, not only its model"

    db.x(conn, "UPDATE stage_model_pin SET primary_model_id = %s, "
               "record_path = 'docs/00-m0-decisions/02-provider-terms.md', "
               " basis = 'this test moves the pin to the other registry model on the same provider' "
               "WHERE stage_key = 'requirements' AND role = 'author'",
         (_registry_model_id(conn, OTHER),))
    after = _created(conn, stage, inner_index=1)
    assert after["pinned_model_id"] == OTHER and after["pinned_provider_id"] == OTHER_PROVIDER
    assert after["pin_revision"] != before["pin_revision"], \
        "a later pin is a different revision, so a reader can tell the two attempts apart"

    kept = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (before["id"],))
    assert kept["pinned_model_id"] == PINNED and kept["pin_revision"] == before["pin_revision"], \
        "the config change did not rewrite the historical attempt"

    # deviation follows the pin that was in force for that attempt, not the current pin
    first = attempts.finish(conn, before["id"], status="ok", serving_transport="stub")
    assert first["serving_model_id"] == PINNED and first["is_deviation"] is False
    second = attempts.finish(conn, after["id"], status="ok", serving_model_id=PINNED,
                             serving_provider_id=PINNED_PROVIDER, serving_transport="stub",
                             deviation_reason="the model pinned before the change answered")
    assert second["is_deviation"] is True

    with pytest.raises(psycopg.errors.RaiseException, match="pinned facts are not edited"):
        db.x(conn, "UPDATE attempt SET pinned_model_id = %s WHERE id = %s", (OTHER, before["id"]))
    with pytest.raises(psycopg.errors.RaiseException, match="serving facts are not rewritten"):
        db.x(conn, "UPDATE attempt SET serving_model_id = %s WHERE id = %s", (OTHER, before["id"]))
    with pytest.raises(psycopg.errors.RaiseException, match="reason is not rewritten"):
        db.x(conn, "UPDATE attempt SET deviation_reason = 'a new story' WHERE id = %s",
             (second["id"],))


def test_a_stub_attempt_cannot_be_relabelled_a_live_call(conn, project):
    """The stub exemption would be a hole if the row could later claim it was a live call."""
    stage = projects.stage_row(conn, project["id"], "requirements")
    row = _created(conn, stage)
    finished = attempts.finish(conn, row["id"], status="ok", serving_transport="stub")
    assert finished["serving_transport"] == "stub"
    with pytest.raises(psycopg.errors.RaiseException, match="stub is not relabelled a live call"):
        db.x(conn, "UPDATE attempt SET serving_transport = 'live' WHERE id = %s", (row["id"],))


# 4. The bundle enumerates, and states zero ----------------------------------------------------

def _render(conn, store, project) -> tuple[dict[str, Any], str]:
    stage = projects.stage_row(conn, project["id"], "requirements")
    bundle = bundles.current_bundle(conn, stage["id"])
    assert bundle is not None
    return stage, bundles.render_bundle(conn, store, bundle["id"])


def test_the_bundle_states_zero_deviation_when_there_is_none(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    _stage, text = _render(conn, store, project)
    section = _section(text)
    assert "zero-deviation statement: no attempt in this round served a model other than" in section
    assert "deviating served calls: 0 (live 0, stub 0, browser 0)" in section
    assert "transport=stub" in section.split("--- model deviations ---")[0], \
        "the attempt lines above carry the transport, so a stub is never read as a live call"


def test_the_bundle_enumerates_every_deviating_served_call(conn, store, project, tmp_path):
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    deviating = _insert_attempt(conn, stage, serving_model=OTHER, serving_provider=OTHER_PROVIDER,
                                transport="stub", is_deviation=True, inner_index=1,
                                reason="the pinned model was rate limited")
    plain = _insert_attempt(conn, stage, serving_model=PINNED, serving_provider=PINNED_PROVIDER,
                            transport="stub", inner_index=2)
    bundle = bundles.current_bundle(conn, stage["id"])
    text = bundles.render_bundle(conn, store, bundle["id"])
    section = _section(text)
    enumerated = [line for line in section.splitlines() if line.startswith("- attempt=")]
    assert "zero-deviation statement" not in section, "there is something to enumerate"
    assert f"- attempt={deviating} stage=requirements pinned={PINNED}@{PINNED_PROVIDER} " \
           f"serving={OTHER}@{OTHER_PROVIDER} transport=stub " \
           f"reason=the pinned model was rate limited" in enumerated
    assert any(deviating in line for line in enumerated)
    assert not any(plain in line for line in enumerated), \
        "a served attempt that did not deviate is not enumerated as one"
    assert "deviating served calls: 1 (live 0, stub 1, browser 0)" in section, \
        "a stub deviation is counted as a stub, never as a live served deviation"


def test_deviation_and_reduced_context_are_independent(conn, store, project, tmp_path):
    """All four combinations, each visible in one rendered bundle, none implied by another."""
    runner.run_stage(conn, store, project["name"], "requirements", outdir=str(tmp_path), replay_gates_for_test=True)
    stage = projects.stage_row(conn, project["id"], "requirements")
    reduced = {"pack_hash": "pack-abc", "reduced": True, "tokens": 900, "removed": ["history"],
               "summarised": ["prior-round"], "kept_protected": ["contract"]}
    dev_reduced = _insert_attempt(conn, stage, serving_model=OTHER, serving_provider=OTHER_PROVIDER,
                                  transport="stub", is_deviation=True, inner_index=1,
                                  reason="fallback after a timeout", pack_hash="pack-abc",
                                  reduction=reduced)
    dev_plain = _insert_attempt(conn, stage, serving_model=OTHER, serving_provider=OTHER_PROVIDER,
                                transport="stub", is_deviation=True, inner_index=2,
                                reason="fallback with the full prompt")
    plain_reduced = _insert_attempt(conn, stage, serving_model=PINNED,
                                    serving_provider=PINNED_PROVIDER, transport="stub",
                                    inner_index=3, pack_hash="pack-abc", reduction=reduced)
    bundle = bundles.current_bundle(conn, stage["id"])
    text = bundles.render_bundle(conn, store, bundle["id"])
    section = _section(text)
    reduction_block = text.split("--- context reduction ---", 1)[1].split("--- model deviations ---", 1)[0]

    enumerated = [line for line in section.splitlines() if line.startswith("- attempt=")]
    assert "deviating served calls: 2 (live 0, stub 2, browser 0)" in section
    assert any(dev_reduced in line for line in enumerated), "a deviation with reduced context"
    assert any(dev_plain in line for line in enumerated), "a deviation without reduced context"
    assert not any(plain_reduced in line for line in enumerated), \
        "a reduced-context attempt that did not deviate is not a deviation"
    assert all("transport=stub" in line for line in enumerated), \
        "every enumerated deviation says which transport served it"
    assert dev_reduced in reduction_block and plain_reduced in reduction_block, \
        "both reduced attempts are listed as reduced"
    assert dev_plain not in reduction_block, \
        "a deviation does not imply reduced context"
    # the four combinations, each row answering the two questions independently
    rows = db.q(
        conn,
        "SELECT id, is_deviation, (reduction_record IS NOT NULL) AS reduced FROM attempt "
        "WHERE stage_id = %s AND outer_round = %s ORDER BY inner_index",
        (stage["id"], stage["outer_round"]),
    )
    seen = {(row["is_deviation"], row["reduced"]) for row in rows}
    assert seen == {(False, False), (True, True), (True, False), (False, True)}, seen


# 5. The exemption's boundaries, held by tests rather than by convention ------------------------

def test_nothing_under_src_passes_a_resolver():
    offenders = []
    forwarded = []
    for path in sorted((ROOT / "src").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call)
                    and any(keyword.arg == "resolver" for keyword in node.keywords)):
                continue
            where = f"{path.relative_to(ROOT)}:{node.lineno}"
            if path.name == "attempts.py" and isinstance(node.func, ast.Attribute) \
                    and node.func.attr == "require_eligible":
                forwarded.append(where)
                continue
            offenders.append(where)
    assert len(forwarded) == 1, (
        "the only pass inside src/ is attempts.finish forwarding its own parameter to the "
        f"eligibility check; found {forwarded}")
    assert offenders == [], (
        "the resolver exists for isolated test fixtures: no production call may pass one, because "
        "the committed allowlist and the owner's record are the only authority")
    # structural, not a match on the annotation text: find the parameter and read its default, so a
    # reformat or a typing change cannot make this assertion disappear or lie
    tree = ast.parse((ROOT / "src/pipe/eligibility.py").read_text(encoding="utf-8"))
    defaults = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        arguments = node.args
        positional = list(zip(arguments.args[len(arguments.args) - len(arguments.defaults):],
                              arguments.defaults, strict=False))
        # resolver is keyword-only in require_eligible, so both lists have to be walked
        for argument, default in positional + list(zip(arguments.kwonlyargs,
                                                       arguments.kw_defaults, strict=False)):
            if argument.arg == "resolver":
                defaults.append(default)
    assert defaults, "no function in eligibility.py takes a resolver parameter at all"
    assert all(isinstance(default, ast.Constant) and default.value is None
               for default in defaults), (
        "the default must be no resolver at all, so a caller that says nothing gets the real check")


def test_every_finish_call_that_completes_states_its_transport():
    missing = []
    for path in sorted((ROOT / "src").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "finish"):
                continue
            keywords = {keyword.arg for keyword in node.keywords}
            status = next((keyword.value.value for keyword in node.keywords
                           if keyword.arg == "status"
                           and isinstance(keyword.value, ast.Constant)), None)
            if status == "ok" and "serving_transport" not in keywords:
                missing.append(f"{path.relative_to(ROOT)}:{node.lineno}")
    assert missing == [], (
        "a completed attempt must say which transport served it: a call site that says nothing "
        "must not be able to inherit the stub exemption")


# 6. NOT VALID is deliberate, and this is exactly what it leaves unchecked -----------------------

def test_not_valid_leaves_only_pre_step_9_completed_rows_unchecked(dsn):
    with psycopg.connect(dsn, row_factory=dict_row, autocommit=True) as raw:
        db.configure(raw)
        migrate.up(raw, steps=14)
        registry.seed(raw)
        project = projects.create_project(raw, name="pre-step9", data_class="synthetic",
                                          frontend_pack_id="frontend-react",
                                          backend_pack_id="backend-node")
        stage = projects.stage_row(raw, project["id"], "requirements")
        old_id = str(uuid.uuid4())
        db.x(raw, """
            INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                                 model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
            VALUES (%s, %s, 1, 0, 'author', 'T1', %s, %s, 'p', 'i', %s, 'ok')
        """, (old_id, stage["id"], PINNED_PROVIDER, PINNED, old_id))

        migrate.up(raw)

        row = db.q1(raw, "SELECT * FROM attempt WHERE id = %s", (old_id,))
        assert row["pinned_model_id"] == PINNED and row["pinned_provider_id"] == PINNED_PROVIDER, \
            "the pin is backfilled from what the row already recorded"
        assert row["serving_model_id"] is None, "nothing is invented about how it was served"
        constraint = db.q1(raw, "SELECT convalidated FROM pg_constraint "
                                "WHERE conname = 'attempt_completed_has_serving_model'")
        assert constraint["convalidated"] is False, "the constraint is deliberately NOT VALID"
        unchecked = db.q1(raw, "SELECT count(*) AS n FROM attempt "
                               "WHERE status = 'ok' AND serving_model_id IS NULL")
        assert unchecked["n"] == 1, "exactly the rows that existed before this migration"
        with pytest.raises(psycopg.errors.CheckViolation,
                           match="attempt_completed_has_serving_model"):
            db.x(raw, "ALTER TABLE attempt VALIDATE CONSTRAINT attempt_completed_has_serving_model")
        with pytest.raises(psycopg.errors.CheckViolation,
                           match="attempt_completed_has_serving_model"):
            _insert_attempt(raw, stage, status="ok")
        with pytest.raises(psycopg.errors.RaiseException, match="pinned facts are not edited"):
            db.x(raw, "UPDATE attempt SET pinned_model_id = NULL WHERE id = %s", (old_id,))
