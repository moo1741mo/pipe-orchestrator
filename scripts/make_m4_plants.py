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
# The control is the stage-1 artifact itself: the PRD the requirements stub produces. Copying it
# rather than authoring a second PRD is what makes a green gate a statement about stage output.
CONTROL_SOURCE = ROOT / 'fixtures/stubs/requirements/files/prd.json'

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
    source = CONTROL_SOURCE.read_bytes()
    for plant, (control_name, section) in PLANT_SPECS.items():
        control = PLANTS / control_name
        control.mkdir(parents=True, exist_ok=True)
        (control / 'prd.json').write_bytes(source)
        if (control / 'prd.json').read_bytes() != source:
            raise SystemExit(f'{control}: the control is not the stage-1 artifact byte for byte')
        document = derive(control, section)
        target = PLANTS / plant
        target.mkdir(parents=True, exist_ok=True)
        (target / 'prd.json').write_text(json.dumps(document, indent=2, sort_keys=True) + '\n',
                                         encoding='utf-8')
        print(f'wrote {target / "prd.json"} (control {control_name}, removed {section})')


if __name__ == '__main__':
    main()
