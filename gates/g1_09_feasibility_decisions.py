"""G1-09, feasibility decisions: every flag carries one of the three decisions, and nothing else.

The definition's rule is "every flag has accept, scope out or reject". A flag is a thing the intake
raised as hard or out of scope; a flag with no decision is a question the PRD has quietly answered by
saying nothing, which is the failure mode this gate exists for. So the check is two-sided: a missing or
blank `decision` fails, and a value outside the three fails, because "pending" and "TBD" are the shapes
a missing decision takes when someone fills the field to make a linter stop complaining.

The artifact keeps the feasibility flags in the PRD's own `feasibility` list (the stub's
`feasibility.json` is generated from it by `scripts/gen_feasibility_view.py`), so this reads the PRD and
does not take a second input.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DECISIONS = ('accept', 'scope out', 'reject')


def _text(value: object) -> str:
    return ' '.join(value.split()).lower() if isinstance(value, str) else ''


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--prd', required=True)
    args = parser.parse_args()
    try:
        document = json.loads(Path(args.prd).read_text(encoding='utf-8'))
    except json.JSONDecodeError as exc:
        print(f'G1-09: input is not valid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}',
              file=sys.stderr)
        return 65
    findings: list[dict[str, str]] = []

    flags = document.get('feasibility')
    if not isinstance(flags, list):
        findings.append(_finding('/feasibility',
                                 'the PRD has no feasibility list, so no flag can be shown to have a '
                                 'decision'))
    else:
        for index, flag in enumerate(flags):
            if not isinstance(flag, dict):
                findings.append(_finding(f'/feasibility/{index}',
                                         f'feasibility flag #{index} is not an object'))
                continue
            label = flag.get('id')
            label = label.strip() if isinstance(label, str) and label.strip() else f'#{index}'
            decision = _text(flag.get('decision'))
            if not decision:
                findings.append(_finding(
                    f'/feasibility/{index}/decision',
                    f'flag {label} has no decision: it must be one of accept, scope out or reject, and '
                    f'saying nothing is not a fourth option'))
            elif decision not in DECISIONS:
                findings.append(_finding(
                    f'/feasibility/{index}/decision',
                    f'flag {label} is decided as {flag.get("decision")!r}, which is not one of accept, '
                    f'scope out or reject; an undecided flag wearing a status is still undecided'))

    print(json.dumps({'findings': findings}, indent=2, sort_keys=True))
    return 0


def _finding(path: str, message: str) -> dict[str, str]:
    return {'rule_id': 'G1-09', 'location': f'prd.json#{path}', 'message': message,
            'severity': 'blocker'}


if __name__ == '__main__':
    sys.exit(main())
