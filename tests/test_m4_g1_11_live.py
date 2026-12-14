"""G1-11 through the live dispatcher: the report the stage produced, and the refusals around it.

The gate reads a critic report, so the row has two ways to lie: pass because there was nothing to read,
or pass because the test supplied the report it wanted judged. The control here takes its report from the
stage's own critic pass - the artifact the run wrote - and the absence case runs a stage that genuinely
produced none, rather than deleting a key from a fixture.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from pipe import (artifacts, critic, db, gate_plans, gate_sandbox, gates, projects, registry,
                  runner, stage_gates)
from pipe.stubs import StubAgents

ROOT = Path(__file__).resolve().parents[1]
DECLARED = sorted((gate['id'], gate['version']) for gate in stage_gates.declared_gates('requirements'))


def _tool_version() -> str:
    result = gate_sandbox.run(['/usr/bin/python3', '-I', '-B', '--version'], ROOT)
    assert result.exit_code == 0 and not result.timed_out
    return result.stdout.strip().lower()


def _run(conn, store, project, tmp_path, report: bytes | None = None, stubs=None):
    override = None
    if report is not None:
        override = gate_plans.PlantOverride(
            path='critic_report.json', content=report,
            reason='a critic report the test wrote, substituted for the one the stage produced')
    return runner.run_stage(
        conn, store, project['name'], 'requirements', outdir=str(tmp_path), stubs=stubs,
        gate_plan=lambda _: gate_plans.plan_for_attempt(
            conn, store, projects.stage_row(conn, project['id'], 'requirements'),
            tool_version=_tool_version(), override=override))


def _report(conn, payload: dict) -> bytes:
    pin = registry.model_pin(conn, 'requirements', 'critic')
    assert pin is not None
    return critic.build(payload, model_id=pin['model_id']).encode('utf-8')


def _defect(**overrides) -> dict:
    defect = {'id': 'C1', 'severity': 'blocker', 'location': 'prd.json#/stories/S1',
              'defect': 'S1 says the export is immediate and S2 says it is batched',
              'why_it_matters': 'two stories cannot both be the contract',
              'required_fix': 'state which one holds', 'verification': 'read both stories'}
    defect.update(overrides)
    return defect


def _the_g1_11_row(conn, project) -> dict:
    """The gate row for the attempt that ran, read from the attempt rather than from a bundle."""
    stage = projects.stage_row(conn, project['id'], 'requirements')
    attempt = db.q1(
        conn,
        "SELECT * FROM attempt WHERE stage_id = %s AND outer_round = %s AND kind <> 'critic' "
        "ORDER BY inner_index DESC, started_at DESC LIMIT 1",
        (stage['id'], stage['outer_round']),
    )
    assert attempt is not None
    rows = {row['gate_def_id']: row for row in gates.results_for_attempt(conn, attempt['id'])}
    assert 'G1-11' in rows, sorted(rows)
    return rows['G1-11']


def _rows(conn, result):
    return {row['gate_def_id']: row for row in gates.results_for_bundle(conn, result['bundle_id'])}


def test_the_control_judges_the_report_the_stage_produced(conn, store, project, tmp_path):
    result = _run(conn, store, project, tmp_path)
    rows = _rows(conn, result)
    assert sorted(rows) == [gate for gate, _ in DECLARED]
    assert rows['G1-11']['status'] == 'pass', rows['G1-11']
    assert result['blocking_failures'] == []

    # The report the gates judged is the artifact the run wrote, and it names itself.
    versions = artifacts.latest_project_versions(conn, project['id'])
    report_row, = [row for row in versions if row['logical_name'] == 'requirements/critic_report.json']
    report = json.loads(store.get(report_row['storage_ref']))
    assert hashlib.sha256(critic.canonical(report)).hexdigest() == report['report_sha256']
    pin = registry.model_pin(conn, 'requirements', 'critic')
    assert report['model_id'] == pin['model_id']
    assert report['checks_ran'], 'the control report must name the checks it ran'


def test_a_stage_that_produced_no_report_is_refused_rather_than_read_as_clean(conn, store, tmp_path):
    """The absence case runs a stage whose stub carries no report, so nothing produced one."""
    fixtures = tmp_path / 'fixtures'
    shutil.copytree(ROOT / 'fixtures', fixtures)
    (fixtures / 'stubs/requirements/critic_report.json').unlink()
    project = projects.create_project(conn, name='g1-11-no-report', data_class='synthetic',
                                      frontend_pack_id='frontend-react', backend_pack_id='backend-node')
    from pipe import paperrun
    for name, text in paperrun.GOLDEN_BRIEFS.items():
        projects.register_brief(conn, store, project['id'], name, text, actor='test')
    # Nothing produced a report, so the plan has a declared input with no artifact behind it and refuses
    # to assemble. The absence is refused rather than read as clean; it is not a pass with a finding.
    with pytest.raises(runner.RunRefused, match='critic_report.json') as refusal:
        _run(conn, store, project, tmp_path, stubs=StubAgents(fixtures=fixtures))
    # The other refusal the assembly makes - a stage that has produced nothing at all - must not read the
    # same as this one, and neither may be silent.
    empty = projects.create_project(conn, name='g1-11-empty-stage', data_class='synthetic',
                                    frontend_pack_id='frontend-react', backend_pack_id='backend-node')
    with pytest.raises(gate_plans.PlanRefused, match='has produced no artifact') as empty_refusal:
        gate_plans.plan_for_attempt(conn, store, projects.stage_row(conn, empty['id'], 'requirements'),
                                    tool_version=_tool_version())
    assert 'critic_report.json' not in str(empty_refusal.value)
    assert 'has produced no artifact' not in str(refusal.value)
    recorded = db.q(conn, "SELECT * FROM event_log WHERE type = 'run.refused'")
    matching = [row for row in recorded
                if 'critic_report.json' in json.dumps(row['payload_json'])
                and str(row['stage_id']) == str(projects.stage_row(conn, project['id'],
                                                                  'requirements')['id'])]
    assert matching, 'the refusal left no record against the stage it refused'


def test_a_blocker_names_every_story_id_it_cites(conn, store, project, tmp_path):
    report = _report(conn, {'defects': [_defect(location='prd.json#/stories/S1 and prd.json#/stories/S2')],
                            'unverifiable_items': [], 'gate_gap_suggestions': [],
                            'checks_ran': ['prd.contradictions']})
    result = _run(conn, store, project, tmp_path, report=report)
    rows = _rows(conn, result)
    assert {gate: row['status'] for gate, row in rows.items() if row['status'] != 'pass'} == {'G1-11': 'fail'}
    finding, = gates.findings_for(conn, rows['G1-11']['id'])
    assert 'S1' in finding['message'] and 'S2' in finding['message']
    assert result['blocking_failures'] == ['G1-11']


def test_an_invented_story_id_is_an_error_about_the_report(conn, store, project, tmp_path):
    """A blocker citing a story that does not exist is the report's fault, not the PRD's."""
    report = _report(conn, {'defects': [_defect(location='prd.json#/stories/S9')],
                            'unverifiable_items': [], 'gate_gap_suggestions': [],
                            'checks_ran': ['prd.contradictions']})
    # A gate that could not run is refused as a gate error rather than repaired, so the run stops here.
    with pytest.raises(runner.RunRefused, match='G1-11 could not run'):
        _run(conn, store, project, tmp_path, report=report)
    row = _the_g1_11_row(conn, project)
    assert row['exit_code'] == 65, row
    assert gates.findings_for(conn, row['id']) == [], 'an invented id is not a finding about the PRD'


def test_a_report_that_does_not_validate_is_an_error_rather_than_a_pass(conn, store, project, tmp_path):
    report = _report(conn, {'defects': [_defect(severity='catastrophic')], 'unverifiable_items': [],
                            'gate_gap_suggestions': [], 'checks_ran': ['prd.contradictions']})
    with pytest.raises(runner.RunRefused, match='G1-11 could not run'):
        _run(conn, store, project, tmp_path, report=report)
    row = _the_g1_11_row(conn, project)
    assert row['exit_code'] == 65 and row['status'] != 'pass'
    assert gates.findings_for(conn, row['id']) == []


def test_a_report_that_names_a_hash_other_than_its_own_is_an_error(conn, store, project, tmp_path):
    payload = {'defects': [], 'unverifiable_items': [], 'gate_gap_suggestions': [],
               'checks_ran': ['prd.contradictions']}
    report = json.loads(_report(conn, payload))
    report['report_sha256'] = '0' * 64
    with pytest.raises(runner.RunRefused, match='G1-11 could not run'):
        _run(conn, store, project, tmp_path,
             report=json.dumps(report, sort_keys=True).encode('utf-8'))
    row = _the_g1_11_row(conn, project)
    assert row['exit_code'] == 65 and row['status'] != 'pass'


def test_a_clean_report_without_the_checks_ran_line_fails(conn, store, project, tmp_path):
    report = _report(conn, {'defects': [], 'unverifiable_items': [], 'gate_gap_suggestions': [],
                            'checks_ran': []})
    result = _run(conn, store, project, tmp_path, report=report)
    rows = _rows(conn, result)
    assert {gate: row['status'] for gate, row in rows.items() if row['status'] != 'pass'} == {'G1-11': 'fail'}
    finding, = gates.findings_for(conn, rows['G1-11']['id'])
    assert 'does not name the checks it ran' in finding['message']
