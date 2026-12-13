"""Derive fixtures/stubs/requirements/files/feasibility.json from the PRD's own feasibility section.

The PRD is the one home for a feasibility flag and its decision; the sibling file is a view of it,
so G1-01 (schema) and G1-09 (feasibility decisions) cannot pass on two copies that disagree.
Regeneration is byte-identical, so a hand-edited view shows up as a diff.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRD = ROOT / 'fixtures/stubs/requirements/files/prd.json'
VIEW = ROOT / 'fixtures/stubs/requirements/files/feasibility.json'


def build(prd: dict) -> dict:
    flags = prd.get('feasibility')
    if not isinstance(flags, list):
        raise SystemExit(f'{PRD}: the PRD has no feasibility list to derive the view from')
    return {'flags': flags}


def main() -> None:
    prd = json.loads(PRD.read_text(encoding='utf-8'))
    VIEW.write_text(json.dumps(build(prd), indent=2) + '\n', encoding='utf-8')
    print(f'wrote {VIEW} flags={len(build(prd)["flags"])}')


if __name__ == '__main__':
    main()
