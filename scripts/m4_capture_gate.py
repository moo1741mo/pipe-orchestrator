"""Capture a producer's real sandbox output to files that travel with the evidence.

The point is that a reader can see the tool's own text instead of a summary of it. Each record holds
the exact argv, the producer's process exit code, the exact stdout bytes and the stderr, so the
producer's own numbers are separable from the recorded gate_result's numbers.

Two different exit numbers appear in the M4 evidence and they belong to different layers:

- the producer's process exit code, recorded here: 0 when it judged the document and emitted findings,
  65 when the input was not valid JSON;
- the recorded gate_result's status and exit_code, which `gate_execution.record` derives: findings
  with a clean process exit is `fail`, and the recorded code is `native or 1`, so 0 becomes 1. A
  process exit that is not a declared diagnosis code is `error`, never `fail`.
"""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'docs/m4/evidence'
PLANTS = ROOT / 'fixtures/m4/plants'

CASES = {
    'g1-01-clean': ('gates/g1_01_prd_schema.py',
                    ['--prd', '/work/prd.json', '--schema', '/work/schemas/prd.schema.json'],
                    PLANTS / 'clean/prd.json', ['schemas/prd.schema.json']),
    'g1-01-plant': ('gates/g1_01_prd_schema.py',
                    ['--prd', '/work/prd.json', '--schema', '/work/schemas/prd.schema.json'],
                    PLANTS / 'g1_01_missing_section/prd.json', ['schemas/prd.schema.json']),
    'g1-02-clean': ('gates/g1_02_testable_criteria.py', ['--prd', '/work/prd.json'],
                    PLANTS / 'clean/prd.json', []),
    'g1-02-plant': ('gates/g1_02_testable_criteria.py', ['--prd', '/work/prd.json'],
                    PLANTS / 'g1_02_untestable_criterion/prd.json', []),
    'g1-03-clean': ('gates/g1_03_vague_words.py', ['--prd', '/work/prd.json'],
                    PLANTS / 'clean/prd.json', []),
    'g1-03-plant': ('gates/g1_03_vague_words.py', ['--prd', '/work/prd.json'],
                    PLANTS / 'g1_03_vague_criterion/prd.json', []),
    'g1-04-clean': ('gates/g1_04_numeric_nfrs.py', ['--prd', '/work/prd.json'],
                    PLANTS / 'clean/prd.json', []),
    'g1-04-plant': ('gates/g1_04_numeric_nfrs.py', ['--prd', '/work/prd.json'],
                    PLANTS / 'g1_04_vague_nfr/prd.json', []),
    'g1-05-clean': ('gates/g1_05_open_questions.py', ['--prd', '/work/prd.json'],
                    PLANTS / 'clean/prd.json', []),
    'g1-05-plant': ('gates/g1_05_open_questions.py', ['--prd', '/work/prd.json'],
                    PLANTS / 'g1_05_unresolved_question/prd.json', []),
    'g1-06-clean': ('gates/g1_06_role_coverage.py', ['--prd', '/work/prd.json'],
                    PLANTS / 'clean/prd.json', []),
    'g1-06-plant': ('gates/g1_06_role_coverage.py', ['--prd', '/work/prd.json'],
                    PLANTS / 'g1_06_unknown_role/prd.json', []),
    'g1-07-clean': ('gates/g1_07_data_inventory.py', ['--prd', '/work/prd.json'],
                    PLANTS / 'clean/prd.json', []),
    'g1-07-plant': ('gates/g1_07_data_inventory.py', ['--prd', '/work/prd.json'],
                    PLANTS / 'g1_07_no_retention/prd.json', []),
    'g1-08-clean': ('gates/g1_08_req_stack.py',
                    ['--prd', '/work/prd.json', '--registry', '/work/fixtures/registry.json'],
                    PLANTS / 'clean/prd.json', ['fixtures/registry.json']),
    'g1-08-plant': ('gates/g1_08_req_stack.py',
                    ['--prd', '/work/prd.json', '--registry', '/work/fixtures/registry.json'],
                    PLANTS / 'g1_08_unavailable_stack/prd.json', ['fixtures/registry.json']),
    'g1-09-clean': ('gates/g1_09_feasibility_decisions.py', ['--prd', '/work/prd.json'],
                    PLANTS / 'clean/prd.json', []),
    'g1-09-plant': ('gates/g1_09_feasibility_decisions.py', ['--prd', '/work/prd.json'],
                    PLANTS / 'g1_09_undecided_flag/prd.json', []),
    'g1-10-clean': ('gates/g1_10_standard_requirements.py', ['--prd', '/work/prd.json'],
                    PLANTS / 'clean/prd.json', []),
    'g1-10-plant': ('gates/g1_10_standard_requirements.py', ['--prd', '/work/prd.json'],
                    PLANTS / 'g1_10_no_deletion/prd.json', []),
    'g2-08-clean': ('gates/g2_08_traceability.py',
                    ['--screens', '/work/design/screens.json', '--prd', '/work/prd.json'],
                    ROOT / 'fixtures/m4/plants/clean/prd.json',
                    ['design/screens.json'], 'prd.json'),
    'g2-08-plant': ('gates/g2_08_traceability.py',
                    ['--screens', '/work/fixtures/m4/design/screen_unmapped/screens.json',
                     '--prd', '/work/prd.json'],
                    ROOT / 'fixtures/m4/plants/clean/prd.json',
                    ['fixtures/m4/design/screen_unmapped/screens.json'], 'prd.json'),
    'g2-09-clean': ('gates/g2_09_html_hygiene.py', ['--root', '/work/design/screens'],
                    ROOT / 'design/screens/orders-list.html', ['design/screens'],
                    'design/screens/orders-list.html'),
    'g2-09-plant': ('gates/g2_09_html_hygiene.py',
                    ['--root', '/work/fixtures/m4/design/external_script/screens'],
                    ROOT / 'design/screens/orders-list.html',
                    ['fixtures/m4/design/external_script/screens'],
                    'design/screens/orders-list.html'),
    'g2-07-clean': ('gates/g2_07_state_manifest.py',
                    ['--screens', '/work/design/screens.json', '--root', '/work/design/screens'],
                    ROOT / 'design/screens.json', ['design/screens.json', 'design/screens'],
                    'design/screens.json'),
    'g2-07-plant': ('gates/g2_07_state_manifest.py',
                    ['--screens', '/work/design/screens.json',
                     '--root', '/work/fixtures/m4/design/screen_no_error/screens'],
                    ROOT / 'design/screens.json',
                    ['design/screens.json', 'fixtures/m4/design/screen_no_error/screens'],
                    'design/screens.json'),
    'g2-02-clean': ('gates/g2_02_token_lint.py', ['--root', '/work/design'],
                    ROOT / 'design/screens/orders-list.html', ['design'], 'design/screens/orders-list.html'),
    'g2-02-plant': ('gates/g2_02_token_lint.py', ['--root', '/work/design'],
                    ROOT / 'fixtures/m4/design/token_literal/screens/orders-list.html', ['design'],
                    'design/screens/orders-list.html'),
    'g2-03-clean': ('gates/g2_03_contrast.py',
                    ['--tokens', '/work/tokens.json', '--helper', '/work/scripts/contrast_matrix.py'],
                    ROOT / 'design/tokens.json', ['scripts/contrast_matrix.py'], 'tokens.json'),
    'g2-03-plant': ('gates/g2_03_contrast.py',
                    ['--tokens', '/work/tokens.json', '--helper', '/work/scripts/contrast_matrix.py'],
                    ROOT / 'fixtures/m4/design/contrast_below/tokens.json',
                    ['scripts/contrast_matrix.py'], 'tokens.json'),
}


def _report(payload: dict, model_id: str = 'stub-critic-v1') -> bytes:
    """A critic report that names its own hash, which is what G1-11 recomputes."""
    import hashlib
    report = {**payload, 'model_id': model_id}
    body = {key: value for key, value in report.items() if key != 'report_sha256'}
    report['report_sha256'] = hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()
    return (json.dumps(report, indent=2, sort_keys=True) + '\n').encode('utf-8')


def _defect(**overrides: object) -> dict:
    defect = {'id': 'C1', 'severity': 'blocker', 'location': 'prd.json#/stories/S1',
              'defect': 'S1 says the export is immediate and S2 says it is batched',
              'why_it_matters': 'two stories cannot both be the contract',
              'required_fix': 'state which one holds', 'verification': 'read both stories'}
    defect.update(overrides)
    return defect


def run(producer: str, extra: list[str], prd: bytes, repo_files: list[str],
        input_name: str = 'prd.json', also: dict[str, bytes] | None = None) -> dict:
    import sys
    sys.path.insert(0, str(ROOT / 'src'))
    from pipe import gate_sandbox

    with tempfile.TemporaryDirectory(prefix='m4-capture-') as directory:
        workspace = Path(directory)
        (workspace / producer).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / producer, workspace / producer)
        for relative in repo_files:
            source = ROOT / relative
            if source.is_dir():
                for child in sorted(source.rglob('*')):
                    if child.is_file():
                        target = workspace / child.relative_to(ROOT)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(child, target)
                continue
            (workspace / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / relative, workspace / relative)
        (workspace / input_name).parent.mkdir(parents=True, exist_ok=True)
        (workspace / input_name).write_bytes(prd)
        for relative, content in (also or {}).items():
            (workspace / relative).parent.mkdir(parents=True, exist_ok=True)
            (workspace / relative).write_bytes(content)
        argv = ['/usr/bin/python3', '-I', '-B', f'/work/{producer}', *extra]
        try:
            result = gate_sandbox.run(argv, workspace)
        except gate_sandbox.SandboxUnavailable as exc:
            # A sandbox that never started is recorded as exactly that, and write_record refuses it, so the
            # failure lands at write time rather than being read as a producer result later.
            return {'argv': argv, 'producer_started': 'sandbox-failed', 'producer_exit_code': None,
                    'timed_out': False, 'stdout': '', 'stdout_bytes': 0, 'stderr': str(exc)}
        return {'argv': argv, 'producer_started': result.start,
                'producer_exit_code': result.exit_code, 'timed_out': result.timed_out,
                'stdout': result.stdout, 'stdout_bytes': len(result.stdout.encode()),
                'stderr': result.stderr}


def write_record(out_dir: Path, name: str, record: dict) -> Path:
    """Write one capture, refusing anything whose producer did not actually start.

    Thirty-one records in this directory were captures of bwrap failing to create a namespace, filed as
    producer evidence because exit 1 from a tool that never launched looks exactly like exit 1 from a tool
    that ran and failed. The launch marker is what tells them apart, and this is where it is enforced.
    """
    if record.get('producer_started') != 'started':
        raise RuntimeError(
            f'{name}: the producer never started ({record.get("producer_started")}); '
            f'{record.get("stderr", "")!r} is a sandbox failure, not producer evidence')
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f'{name}.json'
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return path


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, case in CASES.items():
        producer, extra, prd, repo_files = case[:4]
        input_name = case[4] if len(case) > 4 else 'prd.json'
        record = run(producer, extra, prd.read_bytes(), repo_files, input_name)
        write_record(OUT, name, record)
        print(name, 'producer exit', record['producer_exit_code'],
              'stdout bytes', record['stdout_bytes'])
    g1_11 = ['--report', '/work/critic_report.json', '--prd', '/work/prd.json']
    clean_prd = (PLANTS / 'clean/prd.json').read_bytes()
    g1_11_cases = {
        'g1-11-clean': _report({'defects': [], 'unverifiable_items': [], 'gate_gap_suggestions': [],
                                'checks_ran': ['prd.contradictions', 'prd.evidence']}),
        'g1-11-blocker': _report({'defects': [_defect(location='prd.json#/stories/S1 and S2')],
                                  'unverifiable_items': [], 'gate_gap_suggestions': [],
                                  'checks_ran': ['prd.contradictions']}),
        'g1-11-invented-id': _report({'defects': [_defect(location='prd.json#/stories/S9')],
                                      'unverifiable_items': [], 'gate_gap_suggestions': [],
                                      'checks_ran': ['prd.contradictions']}),
        'g1-11-malformed': _report({'defects': [_defect(severity='catastrophic')],
                                    'unverifiable_items': [], 'gate_gap_suggestions': [],
                                    'checks_ran': ['prd.contradictions']}),
        'g1-11-no-checks-ran': _report({'defects': [], 'unverifiable_items': [],
                                        'gate_gap_suggestions': [], 'checks_ran': []}),
    }
    for name, report in g1_11_cases.items():
        record = run('gates/g1_11_critic_report.py', g1_11, clean_prd, [],
                     also={'critic_report.json': report})
        write_record(OUT, name, record)
        print(name, 'producer exit', record['producer_exit_code'],
              'stdout bytes', record['stdout_bytes'])
    malformed = run('gates/g1_01_prd_schema.py',
                    ['--prd', '/work/prd.json', '--schema', '/work/schemas/prd.schema.json'],
                    b'{"roles": [', ['schemas/prd.schema.json'])
    write_record(OUT, 'g1-01-malformed', malformed)
    print('g1-01-malformed producer exit', malformed['producer_exit_code'],
          'stdout bytes', malformed['stdout_bytes'])


if __name__ == '__main__':
    main()
