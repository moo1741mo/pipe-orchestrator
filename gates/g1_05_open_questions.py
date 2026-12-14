"""G1-05, open questions closed: nothing may be left open, and every assumption has an owner and a date.

An open question is a decision the client has not made, so a PRD that still carries one is not ready to
build against. An assumption is allowed, but only as a decision someone owns by a date: an assumption
with no owner is nobody's, and one with no confirm-by date is never revisited.

The refusals name the question id or the assumption's text, so a repair can act on the specific item.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--prd', required=True)
    args = parser.parse_args()
    try:
        document = json.loads(Path(args.prd).read_text(encoding='utf-8'))
    except json.JSONDecodeError as exc:
        print(f'G1-05: input is not valid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}',
              file=sys.stderr)
        return 65
    findings: list[dict[str, str]] = []

    questions = document.get('open_questions')
    if not isinstance(questions, list):
        findings.append(_finding('/open_questions',
                                 'the PRD has no open_questions list, so "none left open" cannot be '
                                 'shown'))
    else:
        for index, question in enumerate(questions):
            identifier = question.get('id') if isinstance(question, dict) else None
            label = identifier or f'#{index}'
            if not isinstance(question, dict):
                findings.append(_finding(f'/open_questions/{index}',
                                         f'open question {label} is not an object'))
                continue
            if not _text(question.get('answer')):
                findings.append(_finding(f'/open_questions/{index}/answer',
                                         f'open question {label} is unresolved: it has no answer, so '
                                         f'the PRD is not ready to build against'))
            elif not _text(question.get('question')):
                findings.append(_finding(f'/open_questions/{index}/question',
                                         f'open question {label} has an answer but no question text'))

    assumptions = document.get('assumptions')
    if not isinstance(assumptions, list):
        findings.append(_finding('/assumptions',
                                 'the PRD has no assumptions list; an empty list is the shape that '
                                 'says there are none'))
    else:
        for index, assumption in enumerate(assumptions):
            label = (assumption.get('text') if isinstance(assumption, dict) else None) or f'#{index}'
            if not isinstance(assumption, dict):
                findings.append(_finding(f'/assumptions/{index}',
                                         f'assumption {label} is not an object'))
                continue
            if not _text(assumption.get('owner')):
                findings.append(_finding(f'/assumptions/{index}/owner',
                                         f'assumption {label!r} has no owner, so nobody is answerable '
                                         f'for it'))
            if not _text(assumption.get('confirm_by')):
                findings.append(_finding(f'/assumptions/{index}/confirm_by',
                                         f'assumption {label!r} has no confirm-by date, so it is never '
                                         f'revisited'))

    print(json.dumps({'findings': findings}, indent=2, sort_keys=True))
    return 0


def _finding(path: str, message: str) -> dict[str, str]:
    return {'rule_id': 'G1-05', 'location': f'prd.json#{path}', 'message': message,
            'severity': 'blocker'}


if __name__ == '__main__':
    sys.exit(main())
