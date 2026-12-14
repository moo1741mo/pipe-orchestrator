"""G1-03, vague-word lint: flag a banned term that no number quantifies.

The catalogue's list is lexical, so the check is too: a banned term in a string that carries no digit
is unquantified and is flagged; the same term beside a number is left alone, because the rule is about
vagueness rather than about the word. Each finding names the term, the JSON location and the text it
appeared in, so a repair can act without re-reading the PRD.

The plant this gate is proved with contains no digit at all, so it cannot also trip G1-04's numeric
check: one defect, one component.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# The catalogue's own list (fixtures/catalog.json, G1-03), not a wider one of my choosing.
BANNED = ('fast', 'user-friendly', 'intuitive', 'scalable', 'robust', 'seamless', 'modern',
          'secure', 'etc.', 'and/or', 'as needed', 'appropriate', 'tbd')
PATTERNS = tuple((term, re.compile(rf'(?<![\w-]){re.escape(term)}(?![\w-])', re.IGNORECASE))
                 for term in BANNED)


def _walk(node: object, path: str, out: list[dict[str, str]]) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            _walk(value, f'{path}/{key}', out)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            _walk(value, f'{path}/{index}', out)
    elif isinstance(node, str):
        quantified = any(character.isdigit() for character in node)
        for term, pattern in PATTERNS:
            if pattern.search(node) and not quantified:
                out.append(_finding(path, term, node))


def _finding(path: str, term: str, text: str) -> dict[str, str]:
    return {'rule_id': 'G1-03', 'location': f'prd.json#{path}', 'severity': 'blocker',
            'message': f'the banned term {term!r} is unquantified: no number appears in {text!r}'}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--prd', required=True)
    args = parser.parse_args()
    try:
        document = json.loads(Path(args.prd).read_text(encoding='utf-8'))
    except json.JSONDecodeError as exc:
        print(f'G1-03: input is not valid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}',
              file=sys.stderr)
        return 65
    findings: list[dict[str, str]] = []
    _walk(document, '', findings)
    print(json.dumps({'findings': findings}, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
