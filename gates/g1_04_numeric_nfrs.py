"""G1-04, numeric NFRs: each named NFR carries a number or names a standard.

The catalogue's rule lists the NFRs that must be quantified: p95 latency, availability, RPO and RTO,
peak concurrent users, data retention, and WCAG 2.2 AA. A value with no digit and no named standard is
the defect this gate exists to catch, so a missing key and an unquantified value are both refusals, and
each names the NFR and what it needs.

The plant this gate is proved with uses a value that is vague but is not on G1-03's lexical list, so
exactly one component fires.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# key -> the NFR the catalogue's rule names, in the rule's order
REQUIRED = (
    ('p95_latency_ms', 'p95 latency'),
    ('availability', 'availability'),
    ('rpo_minutes', 'RPO'),
    ('rto_minutes', 'RTO'),
    ('peak_concurrent_users', 'peak concurrent users'),
    ('retention', 'data retention'),
    ('accessibility', 'WCAG 2.2 AA'),
)

# A named standard counts as a quantification even when the number is inside the standard's name.
STANDARD = re.compile(r'\b(WCAG|ISO|IEC|SOC\s?2|GDPR|PCI[- ]DSS|RFC)\b', re.IGNORECASE)


def _quantified(value: object) -> bool:
    if isinstance(value, bool) or value is None:
        return False
    if isinstance(value, (int, float)):
        return True
    text = str(value)
    return any(character.isdigit() for character in text) or bool(STANDARD.search(text))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--prd', required=True)
    args = parser.parse_args()
    try:
        document = json.loads(Path(args.prd).read_text(encoding='utf-8'))
    except json.JSONDecodeError as exc:
        print(f'G1-04: input is not valid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}',
              file=sys.stderr)
        return 65
    nfrs = document.get('nfrs')
    findings: list[dict[str, str]] = []
    if not isinstance(nfrs, dict):
        findings.append(_finding('/nfrs', 'the PRD has no NFR object, so no NFR can carry a number'))
    else:
        for key, label in REQUIRED:
            if key not in nfrs:
                findings.append(_finding(f'/nfrs/{key}',
                                         f'the {label} NFR is missing; it must carry a number or a '
                                         f'named standard'))
            elif not _quantified(nfrs[key]):
                findings.append(_finding(f'/nfrs/{key}',
                                         f'the {label} NFR reads {nfrs[key]!r}, which carries no '
                                         f'number and names no standard'))
    print(json.dumps({'findings': findings}, indent=2, sort_keys=True))
    return 0


def _finding(path: str, message: str) -> dict[str, str]:
    return {'rule_id': 'G1-04', 'location': f'prd.json#{path}', 'message': message,
            'severity': 'blocker'}


if __name__ == '__main__':
    sys.exit(main())
