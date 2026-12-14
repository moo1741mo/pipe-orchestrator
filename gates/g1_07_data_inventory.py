"""G1-07, data inventory: every entity states a PII class and a retention rule.

The artifact's fields are the schema's: each entity carries `name`, `pii` and `retention`. `pii` is a
list, and an empty list is a statement rather than a gap - it says this entity holds no personal data -
so the check is that the list is present and its entries are non-empty names, not that it is non-empty.
`retention` is a sentence, and a blank one is the absence of a rule: "we keep it" is not a retention
policy, so a whitespace-only value fails.

What this gate does not decide: whether the stated class or period is the right one. It reads for a
statement, and the row's rule is that every entity has one.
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
        print(f'G1-07: input is not valid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}',
              file=sys.stderr)
        return 65
    findings: list[dict[str, str]] = []

    entities = document.get('entities')
    if not isinstance(entities, list):
        findings.append(_finding('/entities', 'the PRD has no entities list, so no data inventory '
                                              'can be shown'))
    elif not entities:
        findings.append(_finding('/entities', 'the data inventory is empty, so it states nothing '
                                              'about any entity'))
    else:
        for index, entity in enumerate(entities):
            if not isinstance(entity, dict):
                findings.append(_finding(f'/entities/{index}',
                                         f'entity #{index} is not an object'))
                continue
            name = entity.get('name')
            label = name.strip() if isinstance(name, str) and name.strip() else f'#{index}'
            pii = entity.get('pii')
            if not isinstance(pii, list):
                findings.append(_finding(
                    f'/entities/{index}/pii',
                    f'entity {label!r} states no PII class: the inventory needs an explicit list, '
                    f'and an empty list is how an entity says it holds no personal data'))
            else:
                for position, item in enumerate(pii):
                    if not _text(item):
                        findings.append(_finding(
                            f'/entities/{index}/pii/{position}',
                            f'entity {label!r} carries an empty PII entry at position {position}, '
                            f'which names no class'))
            if not _text(entity.get('retention')):
                findings.append(_finding(
                    f'/entities/{index}/retention',
                    f'entity {label!r} states no retention rule: how long the data is kept and why '
                    f'is what the rule asks for'))

    print(json.dumps({'findings': findings}, indent=2, sort_keys=True))
    return 0


def _finding(path: str, message: str) -> dict[str, str]:
    return {'rule_id': 'G1-07', 'location': f'prd.json#{path}', 'message': message,
            'severity': 'blocker'}


if __name__ == '__main__':
    sys.exit(main())
