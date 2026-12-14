"""G1-08 through the live dispatcher: a stack the registry cannot build, and nothing else.

The plant replaces `stack` with frontend-vue + backend-php, two packs the registry lists as
`coming_soon` and a pair it has never certified. The section stays schema-valid and no other gate
reads it, so G1-08 is the only component that can fire, and it fires three times: once per
unavailable pack and once for the uncertified pair.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from pipe import gate_plans, gate_sandbox, gates, paperrun, projects, review, runner, stage_gates, state

ROOT = Path(__file__).resolve().parents[1]
STUB_FILES = ROOT / 'fixtures/stubs/requirements/files'
PLANTS = ROOT / 'fixtures/m4/plants'
PLANT = PLANTS / 'g1_08_unavailable_stack/prd.json'


def _declared():
    """The declared set read from the catalogue, so a new gate does not need this file edited."""
    return sorted((gate['id'], gate['version']) for gate in stage_gates.declared_gates('requirements'))


def _tool_version() -> str:
    result = gate_sandbox.run(['/usr/bin/python3', '-I', '-B', '--version'], ROOT)
    assert result.exit_code == 0 and not result.timed_out
    return result.stdout.strip().lower()


def _run(conn, store, project, tmp_path, plant: Path | None = None):
    """The production assembly, with the plant declared as an override rather than passed as the artifact."""
    override = None
    if plant is not None:
        override = gate_plans.PlantOverride(
            path='prd.json', content=plant.read_bytes(),
            reason=f'the {plant.parent.name} plant, substituted for the stage artifact')
    return runner.run_stage(
        conn, store, project['name'], 'requirements', outdir=str(tmp_path),
        gate_plan=lambda _: gate_plans.plan_for_attempt(
            conn, store, projects.stage_row(conn, project['id'], 'requirements'),
            tool_version=_tool_version(), override=override))


def test_the_control_passes_every_declared_gate(conn, store, project, tmp_path):
    result = _run(conn, store, project, tmp_path)
    rows = gates.results_for_bundle(conn, result['bundle_id'])
    assert sorted((row['gate_def_id'], row['gate_def_version']) for row in rows) == _declared()
    assert {row['status'] for row in rows} == {'pass'}
    assert result['blocking_failures'] == []


def test_the_g1_08_plant_trips_only_g1_08(conn, store, tmp_path):
    second = projects.create_project(conn, name='g1-05-plant-run', data_class='synthetic',
                                     frontend_pack_id='frontend-react', backend_pack_id='backend-node')
    for name, text in paperrun.GOLDEN_BRIEFS.items():
        projects.register_brief(conn, store, second['id'], name, text, actor='test')
    result = _run(conn, store, second, tmp_path, PLANT)
    rows = {row['gate_def_id']: row for row in gates.results_for_bundle(conn, result['bundle_id'])}
    assert sorted(rows) == [gate for gate, _ in _declared()]
    assert rows['G1-08']['status'] == 'fail'
    others = {gate: row['status'] for gate, row in rows.items() if gate != 'G1-08'}
    assert set(others.values()) == {'pass'}, others
    found = gates.findings_for(conn, rows['G1-08']['id'])
    assert {finding['rule_id'] for finding in found} == {'G1-08'}
    assert {finding['location'] for finding in found} == {
        'prd.json#/stack/frontend', 'prd.json#/stack/backend', 'prd.json#/stack'}
    text = ' '.join(finding['message'] for finding in found)
    assert 'frontend-vue' in text and 'backend-php' in text and 'coming_soon' in text
    assert result['blocking_failures'] == ['G1-08']
    stage = projects.stage_row(conn, second['id'], 'requirements')
    with pytest.raises(state.TransitionRefused, match='blocking gates did not pass'):
        review.record_review(conn, store, stage, verdict='pass', defects=[])
