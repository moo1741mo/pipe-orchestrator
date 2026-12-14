"""G2-03 through the live dispatcher: a token pair below its threshold, measured and named.

The plant is the control tokens with one colour changed, so the only pair below threshold is the one the
mutation makes, and the finding carries the measured ratio and the threshold it missed rather than a
verdict. The clean run is asserted too, because a contrast gate whose passing output is the word "pass" is
the one a reviewer cannot check.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from pipe import gate_plans, gate_sandbox, gates, projects, review, runner, stage_gates, state

ROOT = Path(__file__).resolve().parents[1]
STUB_FILES = ROOT / 'fixtures/stubs/design/files'
PLANTS = ROOT / 'fixtures/m4/design'


def _declared():
    return sorted((gate['id'], gate['version']) for gate in stage_gates.declared_gates('design'))


def _tool_version() -> str:
    result = gate_sandbox.run(['/usr/bin/python3', '-I', '-B', '--version'], ROOT)
    assert result.exit_code == 0 and not result.timed_out
    return result.stdout.strip().lower()


REQ_STUB = ROOT / 'fixtures/stubs/requirements/files'
CONTROL_PRD = ROOT / 'fixtures/m4/plants/clean/prd.json'


def _approve_requirements(conn, store, project, tmp_path):
    """The requirements stage through the production assembly with no plant: this run is the control."""
    result = runner.run_stage(
        conn, store, project['name'], 'requirements', outdir=str(tmp_path / 'requirements'),
        gate_plan=lambda _: gate_plans.plan_for_attempt(
            conn, store, projects.stage_row(conn, project['id'], 'requirements'),
            tool_version=_tool_version()))
    assert result['blocking_failures'] == []
    stage = projects.stage_row(conn, project['id'], 'requirements')
    review.record_review(conn, store, stage, verdict='pass', defects=[])
    stage = projects.stage_row(conn, project['id'], 'requirements')
    review.record_approval(conn, stage, store, approver='test-approver', role=stage['approval_role'],
                           evidence_ref='test: synthetic approval for the design-stage run',
                           comment='synthetic approval; not a real client approval')


def _run(conn, store, project, tmp_path, plant: Path | None = None, plant_path: str | None = None):
    """The production assembly, with the plant declared as an override rather than patched into the plan."""
    override = None
    if plant is not None:
        assert plant_path is not None, 'a plant must name the input it replaces'
        override = gate_plans.PlantOverride(
            path=plant_path, content=plant.read_bytes(),
            reason=f'the {plant.parent.name} plant, substituted for the stage artifact')
    return runner.run_stage(
        conn, store, project['name'], 'design', outdir=str(tmp_path),
        gate_plan=lambda _: gate_plans.plan_for_attempt(
            conn, store, projects.stage_row(conn, project['id'], 'design'),
            tool_version=_tool_version(), override=override))


def test_the_design_control_passes_every_declared_gate(conn, store, project, tmp_path):
    _approve_requirements(conn, store, project, tmp_path)
    result = _run(conn, store, project, tmp_path)
    rows = gates.results_for_bundle(conn, result['bundle_id'])
    assert sorted((row['gate_def_id'], row['gate_def_version']) for row in rows) == _declared()
    assert {row['status'] for row in rows} == {'pass'}
    assert result['blocking_failures'] == []


def test_the_contrast_plant_is_refused_with_its_measured_ratio(conn, store, project, tmp_path):
    """The plant replaces the tokens the gate reads, so the run measures the mutated file."""
    _approve_requirements(conn, store, project, tmp_path)
    result = _run(conn, store, project, tmp_path, plant=(PLANTS / 'contrast_below/tokens.json'),
                 plant_path='design/tokens.json')
    rows = {row['gate_def_id']: row for row in gates.results_for_bundle(conn, result['bundle_id'])}
    assert sorted(rows) == [gate for gate, _ in _declared()]
    # G2-03 is the only declared design gate today, so "no other gate fired" is vacuous until the rest
    # land; what is asserted here is the strong part: exactly one row is not a pass, and it is G2-03.
    assert {gate: row['status'] for gate, row in rows.items() if row['status'] != 'pass'} == \
        {'G2-03': 'fail'}
    finding, = gates.findings_for(conn, rows['G2-03']['id'])
    assert finding['rule_id'] == 'G2-03'
    assert 'secondary-on-base' in finding['message']
    assert '3.11:1' in finding['message'] and '4.50:1' in finding['message']
    assert result['blocking_failures'] == ['G2-03']
    stage = projects.stage_row(conn, project['id'], 'design')
    with pytest.raises(state.TransitionRefused, match='blocking gates did not pass'):
        review.record_review(conn, store, stage, verdict='pass', defects=[])
