"""M3 real-stage tests, with disposable DB and in-house pack bytes only."""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from pipe import db, gate_sandbox, gates, live_gates, pack_gates, pack_manifest, paths, projects, review, runner, state

FIXTURE = Path(__file__).parent / 'fixtures/m3/v1-pack'
CLEAN = {'app.json': b'{"exports":["health"]}', 'README.md': b'Toy pack', 'config.json': b'{"enabled":true}'}
DEFECTS = {'contract-check': ('app.json', b'{"exports":[]}'),
           'readme-check': ('README.md', b''), 'config-check': ('config.json', b'{"enabled":false}')}


def _load(root):
    return pack_manifest.load(root / 'manifest.json', stages={'requirements'}, present_packs=set())


def _registry(conn, doc):
    db.x(conn, "INSERT INTO pack (id, kind, name, version, status, manifest_hash) "
               "VALUES ('toy-python','backend','M3 local in-house fixture','1.0.0','draft','test-fixture')")
    for g in doc['gates']:
        db.x(conn, 'INSERT INTO gate_def (id, version, stage_key, pack_id, name, command, parser, blocking) '
                   'VALUES (%s,%s,%s,%s,%s,%s,%s,%s)',
             (g['id'], g['version'], g['stage'], 'toy-python', g['id'],
              json.dumps(g['command'], separators=(',', ':')), g['parser'], g['blocking']))


def _python_version():
    result = gate_sandbox.run(['/usr/bin/python3', '-I', '-B', '--version'], FIXTURE)
    assert result.exit_code == 0 and not result.timed_out
    return result.stdout.strip().lower()


def _run(conn, store, project, tmp_path, plan):
    return runner.run_stage(conn, store, project['name'], 'requirements', outdir=str(tmp_path),
                            gate_plan=lambda _: plan)


@pytest.mark.parametrize('defect', [None, *DEFECTS])
def test_real_stage_records_clean_and_exact_plants(conn, store, project, tmp_path, defect, m3_evidence):
    manifest = _load(FIXTURE)
    _registry(conn, manifest.data)
    contract = pack_gates.check_contract(manifest, FIXTURE)
    assert contract == {
        'called': ['client_codegen', 'drift_check'], 'not_called': ['extra_hook']}
    expectations = json.loads((FIXTURE / 'expected.json').read_text())['gates']
    expected = {key: val['version'] for key, val in expectations.items()}
    inputs = CLEAN.copy()
    if defect:
        key, data = DEFECTS[defect]
        inputs[key] = data
    plan = pack_gates.bind(conn, manifest, FIXTURE, stage_key='requirements', expected=expected,
                          inputs=inputs, tool_version=_python_version())
    result = _run(conn, store, project, tmp_path, plan)
    rows = gates.results_for_bundle(conn, result['bundle_id'])
    assert len(rows) == len(expected)
    assert {r['resolved_entrypoint'] for r in rows} == {'/work/gates/check.py'}
    assert all(r['runtime_argv'][:4] == ['/usr/bin/python3', '-I', '-B', '/work/gates/check.py'] for r in rows)
    assert {r['manifest_sha256'] for r in rows} == {hashlib.sha256(manifest.canonical).hexdigest()}
    assert {r['gate_def_id'] for r in rows if r['status'] != 'pass'} == ({defect} if defect else set())
    assert result['blocking_failures'] == ([defect] if defect else [])
    if defect:
        failed = next(r for r in rows if r['gate_def_id'] == defect)
        finding, = gates.findings_for(conn, failed['id'])
        assert failed['status'] == 'fail' and failed['exit_code'] == 1
        assert finding['rule_id'] == expectations[defect]['rule_id'] and finding['fingerprint']
        stage = projects.stage_row(conn, project['id'], 'requirements')
        with pytest.raises(state.TransitionRefused, match='blocking gates did not pass'):
            review.record_review(conn, store, stage, verdict='pass', defects=[])
    m3_evidence('cert-defects', {'planted': defect, 'manifest_sha256': manifest.sha256,
                               'expected_sha256': hashlib.sha256((FIXTURE / 'expected.json').read_bytes()).hexdigest(),
                               'parser_evidence': pack_gates.catalog_parser_receipt(), 'contract': contract,
                               'verdict': 'refused' if result['blocking_failures'] else 'toy candidate passed',
                               'uncovered_example': 'access control behavior is not checked by the toy gate set',
                               'scope': pack_gates.scope_receipt(conn), 'rows': [
                                   {**r, 'findings': gates.findings_for(conn, r['id']),
                                    'raw': store.get(r['raw_output_ref'])} for r in rows]})


@pytest.mark.parametrize('omitted', list(DEFECTS))
def test_removing_each_gate_refuses_using_independent_expected_set(conn, tmp_path, omitted, m3_evidence):
    root = tmp_path / 'pack'
    shutil.copytree(FIXTURE, root)
    manifest = _load(root).data
    _registry(conn, manifest)
    manifest['gates'] = [g for g in manifest['gates'] if g['id'] != omitted]
    (root / 'manifest.json').write_text(json.dumps(manifest))
    expect = json.loads((FIXTURE / 'expected.json').read_text())['gates']
    with pytest.raises(pack_manifest.PackRefused, match=f'gates: missing.*{omitted}') as refusal:
        pack_gates.bind(conn, _load(root), root, stage_key='requirements',
                        expected={k: v['version'] for k, v in expect.items()}, inputs=CLEAN,
                        tool_version=_python_version())
    assert not db.q(conn, 'SELECT * FROM gate_result')
    m3_evidence('cert-gateset', {'omitted': omitted, 'refusal': str(refusal.value), 'gate_results': 0})


@pytest.mark.parametrize(('plant', 'match'), [
    ('missing-command', r'gates\[0\]: missing.*command'),
    ('unknown-stage', r'gates\[0\]\.stage: unknown stage'),
    ('missing-dependency', r'requires.packs: required pack.*absent-pack'),
    ('outside-first-argv', r'command\[0\].*inside the pack surface'),
])
def test_manifest_refuses_and_names_actual_field(tmp_path, plant, match, m3_evidence):
    root = tmp_path / 'pack'
    shutil.copytree(FIXTURE, root)
    payload = _load(root).data
    if plant == 'missing-command':
        del payload['gates'][0]['command']
    elif plant == 'unknown-stage':
        payload['gates'][0]['stage'] = 'not-a-stage'
    elif plant == 'missing-dependency':
        payload['requires']['packs'].append('absent-pack')
    else:
        payload['gates'][0]['command'][0] = '/usr/bin/python3'
    (root / 'manifest.json').write_text(json.dumps(payload))
    with pytest.raises(pack_manifest.PackRefused, match=match) as refusal:
        _load(root)
    m3_evidence('pack-manifest', {'plant': plant, 'refusal': str(refusal.value)})


def test_export_missing_required_hook_refuses_with_name(tmp_path, m3_evidence):
    root = tmp_path / 'pack'
    shutil.copytree(FIXTURE, root)
    (root / 'pack.py').write_text('HOOKS = {}\n')
    with pytest.raises(pack_manifest.PackRefused, match='missing required hook client_codegen') as refusal:
        pack_gates.check_contract(_load(root), root)
    m3_evidence('pack-contract', {'missing_hook': 'client_codegen', 'refusal': str(refusal.value)})


@pytest.mark.parametrize(('mode', 'script', 'native', 'stored', 'stderr'), [
    ('crash', b'raise RuntimeError("M3 crash plant")', '1', 1, 'M3 crash plant'),
    ('timeout', b'import time; time.sleep(60)', None, None, 'wall timeout: True'),
    ('missing', None, '2', 2, "can't open file"),
    ('empty', b'pass', '0', 65, 'Parse error:'),
    ('malformed', b'print("not JSON")', '0', 65, 'Parse error:'),
    ('failed-launch', b'pass', 'unavailable (not launched)', 125, 'bubblewrap is required'),
])
def test_native_error_blocks_review_and_resume_does_not_rerun(
        conn, store, project, tmp_path, monkeypatch, mode, script, native, stored, stderr, m3_evidence):
    from pipe import gate_execution

    tool_version = _python_version()
    gate_id = 'live-crash-check'
    argv = ('/usr/bin/python3', '-I', '-B', '/work/tool.py')
    db.x(conn, "INSERT INTO gate_def(id,version,stage_key,name,command,parser,blocking) "
               "VALUES (%s,1,'requirements',%s,%s,'json',true)",
         (gate_id, gate_id, json.dumps(list(argv), separators=(',', ':'))))
    spec = live_gates.GateSpec(gate_id, 1, argv, tool_version, limits=gate_sandbox.Limits(wall_seconds=.3))
    plan = live_gates.GatePlan((('tool.py', script),) if script is not None else (), ((gate_id, 1),), (spec,))
    db.x(conn, "UPDATE stage_def SET max_inner_repairs=0 WHERE key='requirements'")
    if mode == 'failed-launch':
        original = shutil.which
        monkeypatch.setattr(gate_sandbox.shutil, 'which', lambda name, **kw: (
            None if name == 'bwrap' else original(name, **kw)))
    fault = runner._fault_point

    class Interrupted(Exception):
        pass

    def stop_after_evidence(name):
        if name == 'gates-between-results':
            raise Interrupted
        fault(name)

    with monkeypatch.context() as m:
        m.setattr(runner, '_fault_point', stop_after_evidence)
        with pytest.raises(Interrupted):
            _run(conn, store, project, tmp_path, plan)
    stage = projects.stage_row(conn, project['id'], 'requirements')
    assert stage['state'] == 'gating'
    attempt_id = db.scalar(conn, 'SELECT id FROM attempt WHERE stage_id=%s', (stage['id'],))
    first, = gates.blocking_failures(conn, attempt_id)
    raw = store.get(first['raw_output_ref'])
    assert first['status'] == 'error' and first['blocking']
    assert stderr in raw
    if native is not None:
        assert f'native exit: {native}' in raw
    if stored is not None:
        assert first['exit_code'] == stored
    else:
        assert first['exit_code'] != 0

    def forbidden_repeat(*_args, **_kwargs):
        pytest.fail('a committed gate result was rerun after interruption')

    monkeypatch.setattr(gate_execution, 'record', forbidden_repeat)
    resumed = _run(conn, store, project, tmp_path, plan)
    assert resumed['blocking_failures'] == [gate_id]
    after, = gates.blocking_failures(conn, attempt_id)
    assert {k: v for k, v in after.items() if k != 'bundle_id'} == {
        k: v for k, v in first.items() if k != 'bundle_id'}
    stage = projects.stage_row(conn, project['id'], 'requirements')
    with pytest.raises(state.TransitionRefused, match=r'blocking gates did not pass.*live-crash-check=error'):
        review.record_review(conn, store, stage, verdict='pass', defects=[])
    assert not db.q(conn, 'SELECT * FROM review WHERE stage_id=%s', (stage['id'],))
    m3_evidence('crash', {'mode': mode, 'row': after, 'raw': raw, 'review_advance': 'refused'})


@pytest.mark.parametrize('bad', ['stale', 'replay'])
def test_neither_stale_nor_replay_can_replace_a_pinned_result(conn, store, project, tmp_path, bad):
    manifest = _load(FIXTURE)
    _registry(conn, manifest.data)
    expect = json.loads((FIXTURE / 'expected.json').read_text())['gates']
    plan = pack_gates.bind(conn, manifest, FIXTURE, stage_key='requirements',
                          expected={k: v['version'] for k, v in expect.items()},
                          inputs=CLEAN, tool_version=_python_version())
    result = _run(conn, store, project, tmp_path, plan)
    # Plant substitution in detached evidence, not by rewriting immutable persisted history.
    rows = gates.results_for_bundle(conn, result['bundle_id'])
    if bad == 'stale':
        rows[0]['source_tree_hash'] = 'another-tree'
    else:
        rows[0]['tool_version'] = gates.REPLAY_TOOL_VERSION
    with pytest.raises(gates.GateEvidenceError, match='stale, replayed or mismatched'):
        live_gates.assert_pinned_results(conn, rows[0]['attempt_id'], rows)


@pytest.mark.parametrize('variant', [
    'absolute', 'traversal', 'leading-parent', 'nested-parent', 'symlink-outside',
    'symlink-chain-outside', 'directory', 'non-python', 'symlink-inside', 'inside',
])
def test_pack_entrypoint_confinement_at_load_and_after_materialization(
        conn, store, project, tmp_path, monkeypatch, variant):
    root = tmp_path / 'pack'
    shutil.copytree(FIXTURE, root)
    manifest = _load(root).data
    outside = tmp_path / 'outside.py'
    outside.write_text('raise RuntimeError("outside fixture must not run")\n')
    (root / 'plain.txt').write_text('pass')
    path = {'absolute': str(outside), 'traversal': 'gates/../gates/check.py',
            'symlink-outside': 'gates/alias.py', 'symlink-inside': 'gates/alias.py',
            'symlink-chain-outside': 'gates/first.py', 'directory': 'gates',
            'leading-parent': '../outside.py', 'nested-parent': 'gates/../../outside.py',
            'non-python': 'plain.txt', 'inside': 'gates/check.py'}[variant]
    if variant == 'symlink-chain-outside':
        (root / 'gates/first.py').symlink_to('second.py')
        (root / 'gates/second.py').symlink_to(outside)
    elif variant.startswith('symlink'):
        (root / 'gates/alias.py').symlink_to(outside if variant == 'symlink-outside' else 'check.py')
    manifest['gates'][0]['command'][0] = path
    (root / 'manifest.json').write_text(json.dumps(manifest))
    if variant not in ('inside', 'symlink-inside'):
        with pytest.raises(pack_manifest.PackRefused, match=r'gates\[0\].command\[0\].*inside the pack surface'):
            _load(root)
        return
    _registry(conn, manifest)
    expected = {g['id']: g['version'] for g in manifest['gates']}
    plan = pack_gates.bind(conn, _load(root), root, stage_key='requirements', expected=expected,
                          inputs=CLEAN, tool_version=_python_version())
    validation = pack_manifest.surface_path
    seen = []

    def track(name, base, field):
        resolved = validation(name, base, field)
        if 'materialized snapshot' in field:
            assert base != root and resolved.is_relative_to(base) and not (base / name).is_symlink()
            seen.append((name, field))
        return resolved

    monkeypatch.setattr(pack_manifest, 'surface_path', track)
    assert not _run(conn, store, project, tmp_path, plan)['blocking_failures']
    assert len(seen) == 3 and (path, 'contract-check.command[0] in materialized snapshot') in seen


def test_live_initial_and_repair_attempts_prove_round_fingerprint_diff(conn, store, project, tmp_path, m3_evidence):
    argv = ('/usr/bin/python3', '-I', '-B', '/work/tool.py')
    gate_id = 'fingerprint-check'
    db.x(conn, "INSERT INTO gate_def(id,version,stage_key,name,command,parser,blocking) "
               "VALUES (%s,1,'requirements',%s,%s,'json',true)",
         (gate_id, gate_id, json.dumps(list(argv), separators=(',', ':'))))
    db.x(conn, "UPDATE stage_def SET max_inner_repairs=2 WHERE key='requirements'")
    version = _python_version()
    spec = live_gates.GateSpec(gate_id, 1, argv, version, frozenset({1}))

    def finding(rule, line, message):
        return {'rule_id': rule, 'location': f'published.py:{line}', 'severity': 'error', 'message': message}

    first = [finding('same', 5, 'Same finding'), finding('removed', 5, 'Other finding')]
    last = [finding('same', 6, 'Same finding'), finding('added', 5, 'Other finding')]

    def plan(attempt):
        items = last if attempt['inner_index'] == 2 else first
        command = f'print({json.dumps({"findings": items})!r}); raise SystemExit(1)'
        return live_gates.GatePlan((('tool.py', command.encode()),), ((gate_id, 1),), (spec,))

    result = runner.run_stage(conn, store, project['name'], 'requirements',
                              outdir=str(tmp_path), gate_plan=plan)
    assert result['inner_repairs_used'] == 2
    stage = projects.stage_row(conn, project['id'], 'requirements')
    attempts = db.q(conn, 'SELECT id, kind FROM attempt WHERE stage_id=%s ORDER BY inner_index', (stage['id'],))
    assert [a['kind'] for a in attempts] == ['author', 'repair', 'repair']
    persisted = []
    for attempt in attempts:
        r, = gates.results_for_attempt(conn, attempt['id'])
        assert r['tool_version'] == version and r['source_tree_hash'] == runner._run_tree()
        persisted.append({f['rule_id']: f['fingerprint'] for f in gates.findings_for(conn, r['id'])})
    assert persisted[0] == persisted[1] and persisted[1]['same'] == persisted[2]['same']
    assert persisted[1]['removed'] != persisted[2]['added']
    from datetime import datetime, timedelta, timezone

    gates.add_waiver(conn, project_id=project['id'], fingerprint=persisted[1]['same'], reason='fixture waiver',
                     approver='test', expires_at=datetime.now(timezone.utc) + timedelta(hours=1))
    diff = gates.round_finding_diff(conn, previous_attempt_id=attempts[1]['id'],
                                    current_attempt_id=attempts[2]['id'], project_id=project['id'])
    assert diff == {
        'added': [persisted[2]['added']], 'removed': [persisted[1]['removed']],
        'unchanged': [persisted[1]['same']], 'unchanged_waived': [persisted[1]['same']]}
    m3_evidence('fingerprint', {'attempts': attempts, 'stored': persisted, 'diff': diff})


def test_ordinary_cli_refuses_before_authoring_and_scope_names_all_placeholders(
        conn, dsn, store, project, tmp_path, monkeypatch):
    from pipe import cli

    monkeypatch.setenv('PIPE_STORE', str(tmp_path / 'cli-store'))
    with pytest.raises(runner.RunRefused, match='reviewed live gate plan'):
        cli.main(['--dsn', dsn, 'run', project['name'], 'requirements'])
    stage = projects.stage_row(conn, project['id'], 'requirements')
    assert stage['state'] == 'ready' and not db.q(conn, 'SELECT * FROM attempt')
    receipt = pack_gates.scope_receipt(conn)
    # Derived from the catalogue rather than restated: M4 implements gates one at a time, so a
    # literal count here would need editing on every gate and would quietly drift from the fact.
    catalog = json.loads((paths.fixtures_dir() / 'catalog.json').read_text(encoding='utf-8'))
    implemented = sorted(gate['id'] for gate in catalog['gates'] if gate.get('command'))
    assert receipt['gate_definition_count'] == len(catalog['gates'])
    assert receipt['implemented_gate_ids'] == implemented
    assert receipt['implemented_count'] == len(implemented)
    assert receipt['excluded_placeholder_count'] == len(catalog['gates']) - len(implemented)
    assert receipt['excluded_requirements_count'] == sum(
        1 for gate in catalog['gates'] if gate['stage_key'] == 'requirements')
    assert 'No ordinary project' in receipt['scope']


def test_scope_receipt_refuses_a_gate_labelled_implemented_while_its_row_is_a_placeholder(
        conn, monkeypatch):
    """Direction one: the catalogue declares a producer and the row still carries the placeholder."""
    real_q1 = pack_gates.db.q1

    def fake_q1(conn_, query, params=()):
        if params and params[0] == 'G1-01':
            return {'command': 'pipe-gate G1-01 --stage requirements'}
        return real_q1(conn_, query, params)

    monkeypatch.setattr(pack_gates.db, 'q1', fake_q1)
    with pytest.raises(pack_manifest.PackRefused, match='G1-01 is declared implemented'):
        pack_gates.scope_receipt(conn)


def test_scope_receipt_refuses_a_gate_labelled_placeholder_while_its_row_is_a_producer(
        conn, tmp_path, monkeypatch):
    """Direction two: the catalogue drops the command and the row still carries the real producer."""
    fixtures = tmp_path / 'fixtures'
    fixtures.mkdir()
    catalog = json.loads((paths.fixtures_dir() / 'catalog.json').read_text(encoding='utf-8'))
    for gate in catalog['gates']:
        if gate['id'] == 'G1-01':
            gate.pop('command')
            gate.pop('parser')
    (fixtures / 'catalog.json').write_text(json.dumps(catalog), encoding='utf-8')
    monkeypatch.setattr(paths, 'fixtures_dir', lambda: fixtures)
    with pytest.raises(pack_manifest.PackRefused, match='G1-01 is declared placeholder'):
        pack_gates.scope_receipt(conn)


def test_database_refuses_mutating_new_pack_provenance(conn, store, project, tmp_path):
    import psycopg

    manifest = _load(FIXTURE)
    _registry(conn, manifest.data)
    expect = json.loads((FIXTURE / 'expected.json').read_text())['gates']
    plan = pack_gates.bind(conn, manifest, FIXTURE, stage_key='requirements',
                          expected={k: v['version'] for k, v in expect.items()},
                          inputs=CLEAN, tool_version=_python_version())
    result = _run(conn, store, project, tmp_path, plan)
    row = gates.results_for_bundle(conn, result['bundle_id'])[0]
    with pytest.raises(psycopg.errors.RaiseException, match='committed live gate evidence is immutable'):
        db.x(conn, 'UPDATE gate_result SET manifest_sha256=%s WHERE id=%s', ('0' * 64, row['id']))
    with pytest.raises(psycopg.errors.RaiseException, match='attempt live gate plan is immutable'):
        db.x(conn, 'UPDATE attempt_gate_plan SET plan_hash=%s WHERE attempt_id=%s', ('changed', row['attempt_id']))
