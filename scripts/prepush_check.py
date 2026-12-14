"""Run the `fast gates` job's steps here, in the job's order, before a push.

The job at .github/workflows/ci.yml:367 runs, in order: typecheck (`python -m mypy src`), the
inventory check, the whole suite with the JUnit report, the M4 captures regenerated and diffed
against `docs/m4/evidence`, and the claims gate. A typecheck failure hides everything after it, so a
red run is a slow way to learn something a local run would have said in seconds. This script is the
local run: same steps, same order, and it stops at the first one that fails.

It is deliberately not a summary of the job. If the job changes, this file changes with it; when the
two disagree, this file is the one that is wrong.

Two modes:

- default: every step, including the whole suite and the claims gate. This is the pre-push check.
- `--fast`: the same first four steps, with the M4 live tests and the tree guards instead of the whole
  suite, and no claims gate because the claims gate reads the full suite's JUnit report. For a quick
  loop while editing; not a substitute for the default before a push.

Usage:
    python scripts/prepush_check.py [--fast]
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAST_TESTS = (
    'tests/test_m4_g1_01_live.py',
    'tests/test_m4_g1_02_live.py',
    'tests/test_m4_g1_03_live.py',
    'tests/test_m4_g1_04_live.py',
    'tests/test_m4_g1_05_live.py',
    'tests/test_m4_g1_06_live.py',
    'tests/test_m4_g1_07_live.py',
    'tests/test_m4_g1_08_live.py',
    'tests/test_m4_stage1_artifact.py',
    'tests/test_bundles_and_review.py',
    'tests/test_inspection_fails_closed.py',
    'tests/test_workflow_validator.py',
)


def _run(name: str, argv: list[str], env_extra: dict[str, str] | None = None) -> bool:
    print(f'== {name}: {" ".join(argv)}', flush=True)
    env = {**os.environ, **env_extra} if env_extra else None
    result = subprocess.run(argv, cwd=ROOT, env=env)
    ok = result.returncode == 0
    print(f'   {name}: {"ok" if ok else f"FAILED (exit {result.returncode})"}', flush=True)
    return ok


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--fast', action='store_true')
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix='prepush-') as tmp:
        junit = str(Path(tmp) / 'junit.xml')
        steps: list[tuple[str, list[str], dict[str, str] | None]] = [
            ('typecheck - M1-TYPECHECK', [sys.executable, '-m', 'mypy', 'src'], None),
            ('inventory - M1-INVENTORY',
             [sys.executable, 'scripts/m1_checklist_evidence.py', '--check-inventory'], None),
            ('the suite', [sys.executable, '-m', 'pytest', '-q', '--no-header',
                           '-p', 'no:cacheprovider',
                           *(FAST_TESTS if args.fast else ()), f'--junitxml={junit}'],
             {'PYTHONPATH': 'src'}),
            ('the M4 captures are the ones this tree produces',
             [sys.executable, 'scripts/m4_capture_gate.py'], {'PYTHONPATH': 'src'}),
            ('the captures did not change',
             ['git', 'diff', '--exit-code', '--', 'docs/m4/evidence'], None),
        ]
        if not args.fast:
            steps.append(('claims - M1-CLAIMS',
                          [sys.executable, 'scripts/verify_claims.py',
                           '--changelog', 'fixtures/m1_changelog.json', '--junit', junit], None))

        results: list[tuple[str, bool]] = []
        for name, argv, env_extra in steps:
            ok = _run(name, argv, env_extra)
            results.append((name, ok))
            if not ok:
                print('\nstopped at the first failing step, in the job\'s order:', flush=True)
                for step_name, step_ok in results:
                    print(f'  {"ok  " if step_ok else "FAIL"} {step_name}', flush=True)
                print('  (not run: '
                      + ', '.join(step[0] for step in steps[len(results):]) + ')', flush=True)
                return 1

    print('\nevery step the fast gates job runs passed:', flush=True)
    for name, _ in results:
        print(f'  ok   {name}', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
