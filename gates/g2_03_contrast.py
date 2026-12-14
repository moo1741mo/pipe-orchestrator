"""G2-03, contrast: every pair the component set uses is measured, and the measurement is printed.

The row's rule is that every text and background token pair meets WCAG AA, and the plan adds the part that
makes it checkable: the measured ratio is printed next to the threshold. A gate that prints a verdict is
the one a reviewer cannot check, so this producer's findings carry three numbers - the measured ratio, the
threshold it was measured against, and the usage that set that threshold - and its clean run prints the
weakest pair with its ratio rather than only saying "pass".

The computation is `scripts/contrast_matrix.py`'s, imported rather than re-implemented, so the gate, the
committed matrix and the tests all measure with one formula.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path


def _matrix_module(helper: str):
    path = Path(helper)
    spec = importlib.util.spec_from_file_location('contrast_matrix', path)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise SystemExit(f'G2-03: cannot load {path}')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--tokens', required=True)
    parser.add_argument('--helper', default=str(Path(__file__).resolve().parents[1]
                                               / 'scripts/contrast_matrix.py'))
    args = parser.parse_args()
    try:
        tokens = json.loads(Path(args.tokens).read_text(encoding='utf-8'))
    except json.JSONDecodeError as exc:
        print(f'G2-03: input is not valid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}',
              file=sys.stderr)
        return 65
    except OSError as exc:
        print(f'G2-03: cannot read {args.tokens}: {exc}', file=sys.stderr)
        return 65
    try:
        matrix, _failures = _matrix_module(args.helper).build(tokens)
    except ValueError as exc:
        print(f'G2-03: {exc}', file=sys.stderr)
        return 65

    findings = [{'rule_id': 'G2-03',
                 'location': f'tokens.json#/pairs/{index}',
                 'message': (f'{row["id"]}: {row["fg"]} on {row["bg"]} measures {row["ratio"]:.2f}:1 '
                             f'against a {row["threshold"]:.2f}:1 threshold for {row["usage"]}'),
                 'severity': 'blocker'}
                for index, row in enumerate(matrix['pairs']) if not row['passes']]
    weakest = min(matrix['pairs'], key=lambda row: row['ratio'] / row['threshold'])
    print(json.dumps({'findings': findings,
                      'measured': {'pairs': len(matrix['pairs']),
                                   'weakest_pair': weakest['id'],
                                   'weakest_ratio': weakest['ratio'],
                                   'weakest_threshold': weakest['threshold']}},
                     indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
