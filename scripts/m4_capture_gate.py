"""Capture a producer's real sandbox output to files that travel with the evidence.

The point is that a reader can see the tool's own text instead of a summary of it: the clean run's
empty findings, the plant's single finding, and the malformed-input refusal, each with the exit code
and the exact command that produced it.
"""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'docs/m4/evidence'
CASES = {
    'g1-01-clean': ROOT / 'fixtures/m4/plants/g1_01_clean/prd.json',
    'g1-01-plant': ROOT / 'fixtures/m4/plants/g1_01_missing_roles/prd.json',
}


def run(prd: bytes) -> dict:
    import sys
    sys.path.insert(0, str(ROOT / 'src'))
    from pipe import gate_sandbox

    with tempfile.TemporaryDirectory(prefix='m4-capture-') as directory:
        workspace = Path(directory)
        (workspace / 'gates').mkdir()
        (workspace / 'schemas').mkdir()
        shutil.copyfile(ROOT / 'gates/g1_01_prd_schema.py', workspace / 'gates/g1_01_prd_schema.py')
        shutil.copyfile(ROOT / 'schemas/prd.schema.json', workspace / 'schemas/prd.schema.json')
        (workspace / 'prd.json').write_bytes(prd)
        argv = ['/usr/bin/python3', '-I', '-B', '/work/gates/g1_01_prd_schema.py',
                '--prd', '/work/prd.json', '--schema', '/work/schemas/prd.schema.json']
        result = gate_sandbox.run(argv, workspace)
        return {'argv': argv, 'exit_code': result.exit_code, 'timed_out': result.timed_out,
                'stdout': result.stdout, 'stderr': result.stderr}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, prd in CASES.items():
        record = run(prd.read_bytes())
        (OUT / f'{name}.json').write_text(json.dumps(record, indent=2, sort_keys=True) + '\n',
                                         encoding='utf-8')
        print(name, 'exit', record['exit_code'], 'stdout bytes', len(record['stdout']))
    malformed = run(b'{"roles": [')
    (OUT / 'g1-01-malformed.json').write_text(json.dumps(malformed, indent=2, sort_keys=True) + '\n',
                                             encoding='utf-8')
    print('g1-01-malformed exit', malformed['exit_code'], 'stdout bytes', len(malformed['stdout']))


if __name__ == '__main__':
    main()
