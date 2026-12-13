"""Derive every M4 seeded-defect plant from its clean control by removing exactly one section.

A plant written by hand can differ from its control in ways nobody enumerated, which makes the
"exactly one component fired" claim unverifiable. Deriving the plant makes the diff the evidence:
one key removed, nothing else touched. Regeneration is byte-identical, so a hand-edited plant shows
up as a diff rather than passing as derived.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLANTS = ROOT / 'fixtures/m4/plants'

# plant directory -> (control directory, the single section removed)
PLANT_SPECS = {
    'g1_01_missing_roles': ('g1_01_clean', 'roles'),
}


def derive(control: Path, section: str) -> dict:
    document = json.loads((control / 'prd.json').read_text(encoding='utf-8'))
    if section not in document:
        raise SystemExit(f'{control}: cannot remove {section!r}, it is not in the control PRD')
    document.pop(section)
    return document


def main() -> None:
    for plant, (control_name, section) in PLANT_SPECS.items():
        control = PLANTS / control_name
        document = derive(control, section)
        target = PLANTS / plant
        target.mkdir(parents=True, exist_ok=True)
        (target / 'prd.json').write_text(json.dumps(document, indent=2, sort_keys=True) + '\n',
                                         encoding='utf-8')
        print(f'wrote {target / "prd.json"} (control {control_name}, removed {section})')


if __name__ == '__main__':
    main()
