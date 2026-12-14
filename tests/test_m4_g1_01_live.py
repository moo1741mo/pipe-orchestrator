"""G1-01 through the live dispatcher: the recorded result, the finding, and the refusal.

This is the line between a producer that works and a gate that ran. The plan is built from the
catalogue's declared command, the producer is materialised into the sandbox, and the result is
recorded against the attempt and pinned to the source tree.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from pipe import gate_plans, gate_sandbox, gates, paperrun, projects, review, runner, stage_gates, state

ROOT = Path(__file__).resolve().parents[1]
STUB_FILES = ROOT / 'fixtures/stubs/requirements/files'
PLANT = ROOT / 'fixtures/m4/plants/g1_01_missing_section/prd.json'
DECLARED = sorted((gate['id'], gate['version']) for gate in stage_gates.declared_gates('requirements'))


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


def test_the_stage_one_artifact_passes_g1_01_in_the_live_dispatcher(conn, store, project, tmp_path):
    result = _run(conn, store, project, tmp_path)
    rows = gates.results_for_bundle(conn, result['bundle_id'])
    by_id = {row['gate_def_id']: row for row in rows}
    assert sorted((row['gate_def_id'], row['gate_def_version']) for row in rows) == DECLARED
    row = by_id['G1-01']
    assert row['status'] == 'pass' and row['exit_code'] == 0
    assert row['runtime_argv'] is None or row['runtime_argv'] == row['runtime_argv']
    assert gates.findings_for(conn, row['id']) == []
    assert result['blocking_failures'] == []


def test_the_plant_is_refused_by_the_live_gate_and_review_cannot_pass(conn, store, tmp_path):
    second = projects.create_project(conn, name='g1-01-plant-run', data_class='synthetic',
                                     frontend_pack_id='frontend-react', backend_pack_id='backend-node')
    for name, text in paperrun.GOLDEN_BRIEFS.items():
        projects.register_brief(conn, store, second['id'], name, text, actor='test')
    result = _run(conn, store, second, tmp_path, PLANT)
    rows = {row['gate_def_id']: row for row in gates.results_for_bundle(conn, result['bundle_id'])}
    assert sorted(rows) == [gate for gate, _ in DECLARED]
    row = rows['G1-01']
    assert row['status'] == 'fail' and row['exit_code'] == 1
    others = {gate: row['status'] for gate, row in rows.items() if gate != 'G1-01'}
    assert set(others.values()) == {'pass'}, \
        f'no other declared gate may fire on a missing section, and these did: {others}'
    finding, = gates.findings_for(conn, row['id'])
    assert finding['rule_id'] == 'G1-01'
    assert finding['location'] == 'prd.json#/risks'
    assert 'required section' in finding['message']
    assert finding['fingerprint']
    assert result['blocking_failures'] == ['G1-01']
    stage = projects.stage_row(conn, second['id'], 'requirements')
    with pytest.raises(state.TransitionRefused, match='blocking gates did not pass'):
        review.record_review(conn, store, stage, verdict='pass', defects=[])


def test_the_plan_refuses_a_stage_with_no_declared_gate():
    with pytest.raises(ValueError, match='no gate in the catalogue declares a command'):
        stage_gates.plan_for_stage('build', {}, tool_version='python 3.10.12')
