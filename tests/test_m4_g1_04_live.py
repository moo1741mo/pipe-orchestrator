"""G1-04 through the live dispatcher: a vague NFR that no other component can claim.

The plant's value, "responsive enough", is vague but is not on G1-03's lexical list and carries no
digit, so G1-04 is the only component that can fire on it. The control passes all four declared gates,
which is what makes the refusal attributable rather than a gate that rejects everything.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from pipe import gate_plans, gate_sandbox, gates, paperrun, projects, review, runner, stage_gates, state

ROOT = Path(__file__).resolve().parents[1]
STUB_FILES = ROOT / 'fixtures/stubs/requirements/files'
PLANTS = ROOT / 'fixtures/m4/plants'
PLANT = PLANTS / 'g1_04_vague_nfr/prd.json'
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


def test_the_control_passes_all_four_declared_gates(conn, store, project, tmp_path):
    result = _run(conn, store, project, tmp_path)
    rows = gates.results_for_bundle(conn, result['bundle_id'])
    assert sorted((row['gate_def_id'], row['gate_def_version']) for row in rows) == DECLARED
    assert {row['status'] for row in rows} == {'pass'}
    assert result['blocking_failures'] == []


def test_the_g1_04_plant_trips_only_g1_04(conn, store, tmp_path):
    second = projects.create_project(conn, name='g1-04-plant-run', data_class='synthetic',
                                     frontend_pack_id='frontend-react', backend_pack_id='backend-node')
    for name, text in paperrun.GOLDEN_BRIEFS.items():
        projects.register_brief(conn, store, second['id'], name, text, actor='test')
    result = _run(conn, store, second, tmp_path, PLANT)
    rows = {row['gate_def_id']: row for row in gates.results_for_bundle(conn, result['bundle_id'])}
    assert sorted(rows) == [gate for gate, _ in DECLARED]
    for gate in ('G1-01', 'G1-02', 'G1-03'):
        assert rows[gate]['status'] == 'pass', f'{gate} must not fire on a numeric NFR defect'
    assert rows['G1-04']['status'] == 'fail'
    finding, = gates.findings_for(conn, rows['G1-04']['id'])
    assert finding['rule_id'] == 'G1-04'
    assert finding['location'] == 'prd.json#/nfrs/p95_latency_ms'
    assert 'responsive enough' in finding['message']
    assert result['blocking_failures'] == ['G1-04']
    stage = projects.stage_row(conn, second['id'], 'requirements')
    with pytest.raises(state.TransitionRefused, match='blocking gates did not pass'):
        review.record_review(conn, store, stage, verdict='pass', defects=[])
