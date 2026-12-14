"""G2-01, G2-04, G2-05 and G2-06 through the live dispatcher, with their plants as declared overrides.

The four rendered gates need a real engine, so each run here executes chromium inside the sandbox with the
pinned toolchain mounted read-only. The clean control is the design stage as the production assembly builds
it; each plant is the same tree with one screen replaced through `gate_plans.PlantOverride`, so the record
names the plant and the production version it displaced.

What each test asserts:
- the design stage declares nine gates and every one passes on the clean control;
- a plant makes exactly its own gate fail, naming the measurement, and the other three stay green;
- the failing run is refused at review, so a red gate cannot be signed.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from pipe import gate_plans, gates, projects, review, runner, stage_gates, state, toolchain

ROOT = Path(__file__).resolve().parents[1]
PLANTS = ROOT / 'fixtures/m4/design'

TOOLCHAIN = toolchain.root()
needs_toolchain = pytest.mark.skipif(
    not TOOLCHAIN.is_dir(),
    reason='the pinned rendering toolchain is not installed here; CI installs it in its own setup step')


def test_ci_installs_the_toolchain_it_needs():
    """A missing install in CI is a failure, never a skip: the rendered rows would otherwise go unproven."""
    import os

    if os.environ.get('CI') and not TOOLCHAIN.is_dir():
        raise AssertionError('CI is running and the pinned toolchain is not installed, so the rendered gates '
                             'cannot run: the setup step that installs it is missing or failed')


def _declared():
    return sorted((gate['id'], gate['version']) for gate in stage_gates.declared_gates('design'))


def _approve_requirements(conn, store, project, tmp_path):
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


def _tool_version() -> str:
    return toolchain.describe()


def _run(conn, store, project, tmp_path, plant: Path | None = None, plant_path: str | None = None):
    override = None
    if plant is not None:
        assert plant_path is not None, 'a plant must name the input it replaces'
        override = gate_plans.PlantOverride(
            path=plant_path, content=plant.read_bytes(),
            reason=f'the {plant.parent.parent.name} plant, substituted for the stage artifact')
    return runner.run_stage(
        conn, store, project['name'], 'design', outdir=str(tmp_path),
        gate_plan=lambda _: gate_plans.plan_for_attempt(
            conn, store, projects.stage_row(conn, project['id'], 'design'),
            tool_version=_tool_version(), override=override))


def _statuses(conn, result):
    return {row['gate_def_id']: row['status'] for row in gates.results_for_bundle(conn, result['bundle_id'])}


@needs_toolchain
def test_the_design_control_passes_every_declared_gate_including_the_rendered_four(conn, store, project,
                                                                                  tmp_path):
    _approve_requirements(conn, store, project, tmp_path)
    result = _run(conn, store, project, tmp_path)
    rows = gates.results_for_bundle(conn, result['bundle_id'])
    assert sorted((row['gate_def_id'], row['gate_def_version']) for row in rows) == _declared()
    assert len(rows) == 9
    assert {row['status'] for row in rows} == {'pass'}
    assert result['blocking_failures'] == []
    for gate in ('G2-01', 'G2-04', 'G2-05', 'G2-06'):
        row = next(r for r in rows if r['gate_def_id'] == gate)
        assert toolchain.pin() in row['tool_version']


@needs_toolchain
def test_the_overflow_plant_fails_only_the_overflow_gate(conn, store, project, tmp_path):
    _approve_requirements(conn, store, project, tmp_path)
    result = _run(conn, store, project, tmp_path,
                  plant=PLANTS / 'overflow_360/screens/orders-list.html',
                  plant_path='design/screens/orders-list.html')
    statuses = _statuses(conn, result)
    assert {gate: status for gate, status in statuses.items() if status != 'pass'} == {'G2-04': 'fail'}
    row = next(r for r in gates.results_for_bundle(conn, result['bundle_id']) if r['gate_def_id'] == 'G2-04')
    messages = [finding['message'] for finding in gates.findings_for(conn, row['id'])]
    assert any('past the 360px viewport' in message or 'in a 360px viewport' in message
               for message in messages), messages
    assert result['blocking_failures'] == ['G2-04']


@needs_toolchain
def test_the_keyboard_trap_plant_fails_only_the_keyboard_gate(conn, store, project, tmp_path):
    _approve_requirements(conn, store, project, tmp_path)
    result = _run(conn, store, project, tmp_path,
                  plant=PLANTS / 'keyboard_trap/screens/order-create.html',
                  plant_path='design/screens/order-create.html')
    statuses = _statuses(conn, result)
    assert {gate: status for gate, status in statuses.items() if status != 'pass'} == {'G2-05': 'fail'}
    row = next(r for r in gates.results_for_bundle(conn, result['bundle_id']) if r['gate_def_id'] == 'G2-05')
    messages = [finding['message'] for finding in gates.findings_for(conn, row['id'])]
    assert any('keyboard trap' in message for message in messages)
    assert result['blocking_failures'] == ['G2-05']


@needs_toolchain
def test_a_red_rendered_gate_cannot_be_reviewed_through(conn, store, project, tmp_path):
    _approve_requirements(conn, store, project, tmp_path)
    _run(conn, store, project, tmp_path, plant=PLANTS / 'overflow_360/screens/orders-list.html',
         plant_path='design/screens/orders-list.html')
    stage = projects.stage_row(conn, project['id'], 'design')
    with pytest.raises(state.TransitionRefused, match='blocking gates did not pass'):
        review.record_review(conn, store, stage, verdict='pass', defects=[])


def test_the_install_step_records_the_node_version_it_ran():
    """The tool string cites a measurement, so the step that installs has to write it down.

    The lock pins playwright, axe-core and html-validate; it does not pin node. A version read from metadata
    would be a declaration about a runtime nothing checked, so the version comes from the binary and from the
    same step that installs, which is the only step that can run it.
    """
    workflow = (ROOT / '.github/workflows/ci.yml').read_text()
    steps = workflow.split('      - name: ')
    install = [step for step in steps if 'npm ci --prefix toolchain' in step]
    assert len(install) == 1, f'the workflow has {len(install)} toolchain install steps, expected exactly one'
    assert '/usr/bin/node --version > toolchain/node-version.txt' in install[0], (
        'the install step does not record the node version it ran, so the rendered rows would cite a version '
        'nothing measured')
    # The rows declare /usr/bin/node as their command, so the step has to provide that path before it measures
    # it: a hosted runner ships node elsewhere, and the version file must describe the binary the gates run.
    provides = install[0].index('install -m 0755')
    measures = install[0].index('/usr/bin/node --version > toolchain/node-version.txt')
    assert provides < measures, 'the install step measures /usr/bin/node before making sure it exists'
    assert 'if [ ! -x /usr/bin/node ]' in install[0], (
        'the install step does not check whether /usr/bin/node exists, so it would fail on a runner that ships '
        'node elsewhere rather than providing the path the rows declare')


def test_describe_refuses_rather_than_guessing_when_no_version_was_measured(tmp_path, monkeypatch):
    """No version file is a refusal, not a fallback: a version nobody measured cannot be cited."""
    copy = tmp_path / 'toolchain'
    (copy / 'node_modules/playwright-core').mkdir(parents=True)
    (copy / 'package-lock.json').write_bytes(toolchain.lock_path().read_bytes())
    (copy / 'node_modules/playwright-core/browsers.json').write_bytes(
        (toolchain.root() / 'node_modules/playwright-core/browsers.json').read_bytes())
    monkeypatch.setattr(toolchain, 'root', lambda: copy)
    with pytest.raises(toolchain.ToolchainUnavailable, match=r'node-version\.txt'):
        toolchain.describe()
    (copy / 'node-version.txt').write_text('v99.1.2\n')
    assert toolchain.describe().startswith('node 99.1.2;'), 'describe() did not read the recorded version'
