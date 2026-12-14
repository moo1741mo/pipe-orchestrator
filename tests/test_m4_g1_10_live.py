"""G1-10 through the live dispatcher: a standard requirement that went missing, and nothing else.

The plant drops the one non-goal that names deletion and export. Every other standard requirement keeps
its coverage, the schema is untouched, and no other gate reads `non_goals`, so G1-10 is the only
component that can fire, and it fires once for the pair.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from pipe import gate_sandbox, gates, paperrun, projects, review, runner, stage_gates, state

ROOT = Path(__file__).resolve().parents[1]
STUB_FILES = ROOT / 'fixtures/stubs/requirements/files'
PLANTS = ROOT / 'fixtures/m4/plants'
CONTROL = PLANTS / 'clean/prd.json'
PLANT = PLANTS / 'g1_10_no_deletion/prd.json'


def _declared():
    """The declared set read from the catalogue, so a new gate does not need this file edited."""
    return sorted((gate['id'], gate['version']) for gate in stage_gates.declared_gates('requirements'))


def _tool_version() -> str:
    result = gate_sandbox.run(['/usr/bin/python3', '-I', '-B', '--version'], ROOT)
    assert result.exit_code == 0 and not result.timed_out
    return result.stdout.strip().lower()


def _run(conn, store, project, tmp_path, prd: Path):
    artifacts = {'prd.json': prd.read_bytes(),
                 'feasibility.json': (STUB_FILES / 'feasibility.json').read_bytes()}
    plan = stage_gates.plan_for_stage('requirements', artifacts, tool_version=_tool_version())
    return runner.run_stage(conn, store, project['name'], 'requirements', outdir=str(tmp_path),
                            gate_plan=lambda _: plan)


def test_the_control_passes_every_declared_gate(conn, store, project, tmp_path):
    result = _run(conn, store, project, tmp_path, CONTROL)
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
    assert rows['G1-10']['status'] == 'fail'
    others = {gate: row['status'] for gate, row in rows.items() if gate != 'G1-10'}
    assert set(others.values()) == {'pass'}, others
    finding, = gates.findings_for(conn, rows['G1-10']['id'])
    assert finding['rule_id'] == 'G1-10'
    assert finding['location'] == 'prd.json#'
    assert 'deletion' in finding['message'] and 'export' in finding['message']
    assert result['blocking_failures'] == ['G1-10']
    stage = projects.stage_row(conn, second['id'], 'requirements')
    with pytest.raises(state.TransitionRefused, match='blocking gates did not pass'):
        review.record_review(conn, store, stage, verdict='pass', defects=[])
