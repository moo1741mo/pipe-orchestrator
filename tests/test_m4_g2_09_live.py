"""G2-09 through the live dispatcher: a screen that reaches the network.

The plant inserts one `<script src="https://...">` into the committed screen. It is invisible in a
screenshot and obvious in the bytes, so a gate that passes it is reading a rendered page rather than the
file, which is the property this row's plant is chosen to prove.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from pipe import gate_sandbox, gates, projects, review, runner, stage_gates, state

ROOT = Path(__file__).resolve().parents[1]
STUB_FILES = ROOT / 'fixtures/stubs/design/files'
REQ_STUB = ROOT / 'fixtures/stubs/requirements/files'
CONTROL_PRD = ROOT / 'fixtures/m4/plants/clean/prd.json'
PLANT_SCREEN = ROOT / 'fixtures/m4/design/external_script/screens/orders-list.html'


def _declared():
    return sorted((gate['id'], gate['version']) for gate in stage_gates.declared_gates('design'))


def _tool_version() -> str:
    result = gate_sandbox.run(['/usr/bin/python3', '-I', '-B', '--version'], ROOT)
    assert result.exit_code == 0 and not result.timed_out
    return result.stdout.strip().lower()


def _approve_requirements(conn, store, project, tmp_path):
    artifacts = {'prd.json': CONTROL_PRD.read_bytes(),
                 'feasibility.json': (REQ_STUB / 'feasibility.json').read_bytes()}
    plan = stage_gates.plan_for_stage('requirements', artifacts, tool_version=_tool_version())
    result = runner.run_stage(conn, store, project['name'], 'requirements',
                              outdir=str(tmp_path / 'requirements'), gate_plan=lambda _: plan)
    assert result['blocking_failures'] == []
    stage = projects.stage_row(conn, project['id'], 'requirements')
    review.record_review(conn, store, stage, verdict='pass', defects=[])
    stage = projects.stage_row(conn, project['id'], 'requirements')
    review.record_approval(conn, stage, store, approver='test-approver', role=stage['approval_role'],
                           evidence_ref='test: synthetic approval for the design-stage run',
                           comment='synthetic approval; not a real client approval')


def _run(conn, store, project, tmp_path):
    artifacts = {path.name: path.read_bytes() for path in sorted(STUB_FILES.glob('*.json'))}
    # G2-08 traces the screens against the requirements stage's stories, so the PRD travels as an artifact
    # of the run rather than being read from a fixture path that a real project would not have.
    artifacts['prd.json'] = CONTROL_PRD.read_bytes()
    plan = stage_gates.plan_for_stage('design', artifacts, tool_version=_tool_version())
    return runner.run_stage(conn, store, project['name'], 'design', outdir=str(tmp_path),
                            gate_plan=lambda _: plan)


def test_the_design_control_passes_every_declared_gate(conn, store, project, tmp_path):
    _approve_requirements(conn, store, project, tmp_path)
    result = _run(conn, store, project, tmp_path)
    rows = gates.results_for_bundle(conn, result['bundle_id'])
    assert sorted((row['gate_def_id'], row['gate_def_version']) for row in rows) == _declared()
    assert {row['status'] for row in rows} == {'pass'}
    assert result['blocking_failures'] == []


def test_the_external_script_plant_is_refused_in_the_file(conn, store, project, tmp_path, monkeypatch):
    _approve_requirements(conn, store, project, tmp_path)
    planted = PLANT_SCREEN.read_bytes()
    original = stage_gates.plan_for_stage

    def plan_with_plant(stage_key, artifacts, *, tool_version):
        plan = original(stage_key, artifacts, tool_version=tool_version)
        files = dict(plan.files)
        assert 'design/screens/orders-list.html' in files, sorted(files)
        files['design/screens/orders-list.html'] = planted
        return type(plan)(files=tuple(sorted(files.items())), expected=plan.expected, specs=plan.specs)

    monkeypatch.setattr(stage_gates, 'plan_for_stage', plan_with_plant)
    result = _run(conn, store, project, tmp_path)
    rows = {row['gate_def_id']: row for row in gates.results_for_bundle(conn, result['bundle_id'])}
    assert sorted(rows) == [gate for gate, _ in _declared()]
    assert {gate: row['status'] for gate, row in rows.items() if row['status'] != 'pass'} == \
        {'G2-09': 'fail'}
    finding, = gates.findings_for(conn, rows['G2-09']['id'])
    assert finding['rule_id'] == 'G2-09'
    assert finding['location'] == 'orders-list.html#L31'
    assert 'https://cdn.example.com/widget.js' in finding['message']
    assert result['blocking_failures'] == ['G2-09']
    stage = projects.stage_row(conn, project['id'], 'design')
    with pytest.raises(state.TransitionRefused, match='blocking gates did not pass'):
        review.record_review(conn, store, stage, verdict='pass', defects=[])
