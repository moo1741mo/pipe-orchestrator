"""G1-08, REQ-STACK: the chosen pack pair is one the registry can build.

The definition says this row applies "the same rule the intake uses", so the rule is read from the
intake rather than invented here. `src/pipe/projects.py:39-48` refuses a project when a pack is
unknown, when its kind is not the side it is on, when its status is not `available`, or when the pair
is not certified. This producer checks the same four things against the registry fixture, because a
gate runs in a sandbox with no database to ask.

The registry is a repository file, passed as `--registry`, and the refusal names the pack, its kind,
its status and the pair, so a reader can see which of the four rules fired without opening the
registry.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SIDES = (('frontend', 'frontend'), ('backend', 'backend'))


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ''


def _load(path: str, label: str) -> tuple[dict | None, int]:
    try:
        return json.loads(Path(path).read_text(encoding='utf-8')), 0
    except json.JSONDecodeError as exc:
        print(f'G1-08: {label} is not valid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}',
              file=sys.stderr)
        return None, 65


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--prd', required=True)
    parser.add_argument('--registry', required=True)
    args = parser.parse_args()
    document, code = _load(args.prd, 'the PRD')
    if document is None:
        return code
    registry, code = _load(args.registry, 'the registry')
    if registry is None:
        return code
    findings: list[dict[str, str]] = []

    packs = {}
    for pack in registry.get('packs') or []:
        if isinstance(pack, dict) and _text(pack.get('id')):
            packs[_text(pack.get('id'))] = pack
    pairs = set()
    for pair in registry.get('pairs') or []:
        if isinstance(pair, dict):
            pairs.add((_text(pair.get('frontend')), _text(pair.get('backend'))))

    stack = document.get('stack')
    if not isinstance(stack, dict):
        findings.append(_finding('/stack', 'the PRD has no stack object, so the chosen pair cannot '
                                           'be checked against the registry'))
    else:
        chosen: dict[str, str] = {}
        for side, expected_kind in SIDES:
            pack_id = _text(stack.get(side))
            if not pack_id:
                findings.append(_finding(f'/stack/{side}', f'the PRD names no {side} pack'))
                continue
            chosen[side] = pack_id
            pack = packs.get(pack_id)
            if pack is None:
                findings.append(_finding(
                    f'/stack/{side}',
                    f'{side} pack {pack_id!r} is not in the registry, so it cannot be built'))
                continue
            if _text(pack.get('kind')) != expected_kind:
                findings.append(_finding(
                    f'/stack/{side}',
                    f'{side} pack {pack_id!r} is a {_text(pack.get("kind"))} pack, not a '
                    f'{expected_kind} pack'))
            status = _text(pack.get('status')) or 'unstated'
            if status != 'available':
                findings.append(_finding(
                    f'/stack/{side}',
                    f'{side} pack {pack_id!r} is {status}, not available, so the intake would refuse '
                    f'the pair'))
        if len(chosen) == 2 and (chosen['frontend'], chosen['backend']) not in pairs:
            findings.append(_finding(
                '/stack',
                f'the pair {chosen["frontend"]} + {chosen["backend"]} is not a certified pair in the '
                f'registry, so nothing has built them together'))

    print(json.dumps({'findings': findings}, indent=2, sort_keys=True))
    return 0


def _finding(path: str, message: str) -> dict[str, str]:
    return {'rule_id': 'G1-08', 'location': f'prd.json#{path}', 'message': message,
            'severity': 'blocker'}


if __name__ == '__main__':
    sys.exit(main())
