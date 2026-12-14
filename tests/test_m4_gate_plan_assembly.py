"""The production plan assembly refuses what it cannot prove, and the refusals are the point.

None of these needs the sandbox: they cover what the assembly is allowed to read and what it must record,
which can be proven without launching a producer. The four that matter most are the ones the reviewer named
against 0b9080e - the approval check must cover every upstream stage the read covers, a duplicate logical
name must refuse rather than resolve by iteration order, a plant must not leave `sources` claiming bytes the
run did not judge, and the read must be scoped to the project.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest

from pipe import artifacts, attempts, db, gate_plans, projects, registry, stage_gates

ROOT = Path(__file__).resolve().parents[1]
CONTROL_PRD = (ROOT / 'fixtures/m4/plants/clean/prd.json').read_bytes()
FEASIBILITY = (ROOT / 'fixtures/stubs/requirements/files/feasibility.json').read_bytes()
PLANT_PRD = (ROOT / 'fixtures/m4/plants/g1_06_unknown_role/prd.json').read_bytes()
REPORT = b'{"defects": []}'
TOOL = 'python 3.10.12'


def _fake_read() -> dict[str, dict]:
    return {
        'prd.json': {'content': CONTROL_PRD, 'version_id': 'version-prd',
                     'content_hash': hashlib.sha256(CONTROL_PRD).hexdigest()},
        'feasibility.json': {'content': FEASIBILITY, 'version_id': 'version-feasibility',
                             'content_hash': hashlib.sha256(FEASIBILITY).hexdigest()},
        # G1-11 reads the stage's critic report, so a plan without one cannot be built at all.
        'critic_report.json': {'content': REPORT, 'version_id': 'version-report',
                               'content_hash': hashlib.sha256(REPORT).hexdigest()},
    }


def test_a_stage_with_no_artifact_is_refused_rather_than_planned(conn, store, project):
    stage = projects.stage_row(conn, project['id'], 'requirements')
    with pytest.raises(gate_plans.PlanRefused, match='has produced no artifact'):
        gate_plans.plan_for_attempt(conn, store, stage, tool_version=TOOL)


def test_a_stage_may_not_read_an_unapproved_predecessor(conn, store, project):
    stage = projects.stage_row(conn, project['id'], 'design')
    with pytest.raises(gate_plans.PlanRefused, match='nobody accepted'):
        gate_plans.plan_for_attempt(conn, store, stage, tool_version=TOOL)


def test_a_third_stage_checks_every_upstream_stage_not_only_the_one_before_it(conn, store, project):
    """The read covers every stage below this one, so the approval check must too.

    At ord 3 the read includes ord 1 and ord 2. Both are unapproved here, and the refusal names them, which
    is exactly the case an immediate-predecessor check would wave through; no M4 stage can show it because
    M4 has two.
    """
    stage = projects.stage_row(conn, project['id'], 'contract_schema')
    assert projects.stage_row(conn, project['id'], 'requirements')['state'] != 'approved'
    with pytest.raises(gate_plans.PlanRefused, match='requirements is'):
        gate_plans.plan_for_attempt(conn, store, stage, tool_version=TOOL)


def test_the_read_is_scoped_to_the_project(conn, store, project, monkeypatch):
    other = projects.create_project(conn, name='another-project', data_class='synthetic',
                                    frontend_pack_id='frontend-react', backend_pack_id='backend-node')
    stage = {**projects.stage_row(conn, project['id'], 'design'), 'state': 'ready'}
    row = {'logical_name': 'prd.json', 'id': 'version-from-another-project', 'content_hash': 'deadbeef',
           'storage_ref': 'store:00/deadbeef', 'project_id': other['id'], 'stage_ord': 1}
    monkeypatch.setattr(artifacts, 'latest_project_versions', lambda *a, **k: [row])
    # The approval check has its own test; here it is satisfied so the project check is the one reached.
    monkeypatch.setattr(gate_plans, '_upstream_stages', lambda *a, **k: [{'stage_key': 'requirements'}])
    with pytest.raises(gate_plans.PlanRefused, match='belongs to another project'):
        gate_plans.plan_for_attempt(conn, store, stage, tool_version=TOOL)



def _write_a_finished_requirements_artifact(conn, store, target):
    """One real artifact version from a finished attempt, so the rows below come from the real query."""
    stage = projects.stage_row(conn, target['id'], 'requirements')
    pin = registry.model_pin(conn, 'requirements', 'author')
    assert pin is not None
    attempt, _ = attempts.get_or_create(
        conn, stage=stage, kind='author', inner_index=0, pin=pin,
        prompt_hash='fixture', input_bundle_hash=f'fixture-{target["id"]}', input_version_ids=[])
    db.x(conn, "UPDATE attempt SET status = 'ok', serving_model_id = %s, serving_provider_id = %s, "
               "serving_transport = 'stub' WHERE id = %s",
         (pin['model_id'], pin['provider_id'], attempt['id']))
    artifacts.create_version(conn, store, project_id=target['id'],
                             logical_name='requirements/prd.json', content='{"fixture": true}',
                             attempt_id=attempt['id'])


def test_the_cross_project_guard_reads_a_row_the_query_actually_returns(conn, store, project):
    """The refusal test supplies its own row; this one takes its rows from the query the guard runs on.

    A planted row can carry a field the production query never returns, and project_id was exactly that:
    the refusal test passed while the real query would have raised KeyError instead of refusing. So the
    row here is written the way production writes one, read back through artifacts.latest_project_versions,
    and asserted to carry its project and to serve nothing from the other project.
    """
    other = projects.create_project(conn, name='another-project-real-rows', data_class='synthetic',
                                    frontend_pack_id='frontend-react', backend_pack_id='backend-node')
    _write_a_finished_requirements_artifact(conn, store, project)
    _write_a_finished_requirements_artifact(conn, store, other)

    rows = artifacts.latest_project_versions(conn, project['id'])
    assert rows, 'the real query returned nothing, so this test would prove nothing about the guard'
    assert {row['logical_name'] for row in rows} == {'requirements/prd.json'}
    assert {row['project_id'] for row in rows} == {project['id']}
    assert all(row['content_hash'] and row['storage_ref'] for row in rows)

def test_a_duplicate_logical_name_is_refused_rather_than_resolved_by_order(conn, store, project,
                                                                         monkeypatch):
    stage = projects.stage_row(conn, project['id'], 'requirements')
    first = {'version_id': 'version-a', 'storage_ref': 'store:00/a', 'content_hash': 'a',
             'logical_name': 'prd.json', 'version_no': 2}
    second = {**first, 'version_id': 'version-b', 'content_hash': 'b'}
    monkeypatch.setattr(gate_plans.db, 'q', lambda *a, **k: [first, second])
    with pytest.raises(gate_plans.PlanRefused, match='two artifact versions under the logical name'):
        gate_plans._own_artifacts(conn, store, stage)


def test_a_stage_artifact_may_not_shadow_an_upstream_artifact(conn, store, project, monkeypatch):
    stage = projects.stage_row(conn, project['id'], 'design')
    monkeypatch.setattr(gate_plans, '_upstream_artifacts', lambda *a, **k: _fake_read())
    monkeypatch.setattr(gate_plans, '_own_artifacts', lambda *a, **k: _fake_read())
    with pytest.raises(gate_plans.PlanRefused, match='shadow upstream artifacts'):
        gate_plans.plan_for_attempt(conn, store, stage, tool_version=TOOL)


def test_a_plant_is_recorded_as_the_bytes_judged_and_the_production_version_kept(conn, store, project,
                                                                                monkeypatch):
    """The plant replaces a file; `sources` names the plant and `overrides` keeps what it replaced."""
    stage = projects.stage_row(conn, project['id'], 'requirements')
    monkeypatch.setattr(gate_plans, '_own_artifacts', lambda *a, **k: _fake_read())
    monkeypatch.setattr(gate_plans, '_upstream_artifacts', lambda *a, **k: {})
    override = gate_plans.PlantOverride(path='prd.json', content=PLANT_PRD, reason='G1-06 plant')
    plan = gate_plans.plan_for_attempt(conn, store, stage, tool_version=TOOL, override=override)
    sources = {name: (version, digest) for name, version, digest in plan.sources}
    plant_hash = hashlib.sha256(PLANT_PRD).hexdigest()
    assert sources['prd.json'] == (f'plant:{plant_hash}', plant_hash)
    assert sources['feasibility.json'][0] == 'version-feasibility'
    assert plan.overrides == (('prd.json', 'version-prd', hashlib.sha256(CONTROL_PRD).hexdigest(),
                               'G1-06 plant'),)
    assert plan.plant is not None and 'G1-06 plant' in plan.plant
    assert dict(plan.files)['prd.json'] == PLANT_PRD



def test_a_plant_on_a_repository_file_records_that_it_replaced_no_artifact(conn, store, project,
                                                                          monkeypatch):
    """A design gate reads files the plan supplies from the tree, so the record names the tree, not a version."""
    stage = projects.stage_row(conn, project['id'], 'design')
    monkeypatch.setattr(gate_plans, '_upstream_artifacts', lambda *a, **k: {})
    monkeypatch.setattr(gate_plans, '_own_artifacts', lambda *a, **k: _fake_read())
    planted = b'{"planted": true}'
    override = gate_plans.PlantOverride(path='design/tokens.json', content=planted, reason='G2-03 plant')
    plan = gate_plans.plan_for_attempt(conn, store, stage, tool_version=TOOL, override=override)
    name, version, digest, reason = plan.overrides[0]
    assert (name, version, reason) == ('design/tokens.json', 'repo', 'G2-03 plant')
    assert digest == hashlib.sha256((ROOT / 'design/tokens.json').read_bytes()).hexdigest()
    sources = {entry: (v, d) for entry, v, d in plan.sources}
    assert sources['design/tokens.json'][0] == f'plant:{hashlib.sha256(planted).hexdigest()}'

def test_a_plant_must_name_a_file_the_plan_actually_reads(conn, store, project, monkeypatch):
    stage = projects.stage_row(conn, project['id'], 'requirements')
    monkeypatch.setattr(gate_plans, '_own_artifacts', lambda *a, **k: _fake_read())
    monkeypatch.setattr(gate_plans, '_upstream_artifacts', lambda *a, **k: {})
    override = gate_plans.PlantOverride(path='not-an-input.json', content=b'{}', reason='test plant')
    with pytest.raises(gate_plans.PlanRefused, match='which is not an input of this plan'):
        gate_plans.plan_for_attempt(conn, store, stage, tool_version=TOOL, override=override)


def test_the_declared_gate_set_is_still_read_from_the_catalogue():
    requirements = [gate['id'] for gate in stage_gates.declared_gates('requirements')]
    design = [gate['id'] for gate in stage_gates.declared_gates('design')]
    assert requirements[0] == 'G1-01' and len(requirements) == 11
    # The nine ids come from the definition rather than from a list kept here: v1.12 writes the design stage's
    # declared set out by id in M4-G2-RULES, so a gate that joins or leaves the set has to be declared there
    # first and the test cannot agree with a stale copy of a number.
    definition = (ROOT / 'docs/m4/01-gate-definitions.md').read_text()
    declared = re.findall(r'^- (G2-\d{2}) ', definition, re.MULTILINE)
    assert declared == ['G2-01', 'G2-02', 'G2-03', 'G2-04', 'G2-05', 'G2-06', 'G2-07', 'G2-08', 'G2-09'], declared
    assert design == declared, f'the catalogue declares {design} but the definition declares {declared}'
