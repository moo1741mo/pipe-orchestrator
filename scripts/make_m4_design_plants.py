"""Derive every M4 design-content plant from the committed design tokens, by one named mutation.

Same discipline as `scripts/make_m4_plants.py` for the PRD: a plant written by hand can differ from its
control in ways nobody enumerated, so the diff is the evidence and regeneration is byte-identical. The
control here is `design/tokens.json` itself, copied rather than restated, so a green contrast check is a
statement about the tokens the design stage ships.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / 'fixtures/m4/design'
CONTROL_SOURCE = ROOT / 'design/tokens.json'
CONTROL = DESIGN / 'clean'

PLANT_SPECS: dict[str, dict] = {
    # Secondary text at 3.10:1 on white: a body-text pair under the 4.5:1 threshold, and the plant for
    # G2-03. Nothing else changes, so the only pair below threshold is the one this mutation makes.
    'contrast_below': {'set': {'path': ['colors', 'text.secondary'], 'value': '#929292'}},
}


def derive(control: dict, spec: dict) -> dict:
    document = json.loads(json.dumps(control))
    mutation = spec['set']
    node: object = document
    for step in mutation['path'][:-1]:
        node = node[step]  # type: ignore[index]
    node[mutation['path'][-1]] = mutation['value']  # type: ignore[index]
    return document


def main() -> None:
    source = CONTROL_SOURCE.read_bytes()
    CONTROL.mkdir(parents=True, exist_ok=True)
    (CONTROL / 'tokens.json').write_bytes(source)
    if (CONTROL / 'tokens.json').read_bytes() != source:
        raise SystemExit(f'{CONTROL}: the control is not design/tokens.json byte for byte')
    control = json.loads(source)
    for plant, spec in PLANT_SPECS.items():
        target = DESIGN / plant
        target.mkdir(parents=True, exist_ok=True)
        (target / 'tokens.json').write_text(
            json.dumps(derive(control, spec), indent=2, sort_keys=True) + '\n', encoding='utf-8')
        print(f'wrote {target / "tokens.json"} from clean ({spec})')


if __name__ == '__main__':
    main()
