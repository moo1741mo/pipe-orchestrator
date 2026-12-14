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

# plant directory -> the single mutation that turns the control into that plant
PLANT_SPECS: dict[str, dict] = {
    # The G2-02 plant: one screen with a hard-coded colour in a style attribute, which is exactly the
    # defect the row names. The token mutation below is the G2-03 plant.
    # The G2-07 plant: the orders screen stops rendering its error state while the manifest still
    # declares it, which is the "declared but not rendered" defect the row names.
    # The G2-08 plant: the create screen is mapped to the list story as well, so S1 maps to no screen.
    # One mutation, one finding, and the other direction of the rule stays satisfied.
    'screen_unmapped': {'manifest_set': {'screen': 'order-create', 'key': 'requirements', 'value': ['S2']}},
    'screen_no_error': {'screen_replace': {'screen': 'orders-list',
                                           'needle': 'data-screen-state="error"',
                                           'value': 'data-section="error"'}},
    # The G2-09 plant: an external script in a screen, which is invisible in a screenshot and obvious in
    # the bytes, so a gate that passes it is reading a rendered page rather than the file.
    'external_script': {'screen_insert': {
        'screen': 'orders-list', 'needle': '</main>',
        'value': '  <script src="https://cdn.example.com/widget.js"></script>\n  </main>'}},
    # The G2-05 plant: the create screen's form traps Tab inside itself, so focus returns to the first
    # control while the fields after it are never reached. Nothing else about the screen changes, and the
    # trap is the only finding this mutation can produce.
    'keyboard_trap': {'screen_insert': {
        'screen': 'order-create', 'needle': '</main>',
        'value': '''  <script>
    (function () {
      var form = document.querySelector('form');
      if (!form) { return; }
      form.addEventListener('keydown', function (event) {
        if (event.key !== 'Tab') { return; }
        var controls = Array.prototype.slice.call(
          form.querySelectorAll('input:not([disabled]), button:not([disabled]), a[href]'));
        if (controls.length < 2) { return; }
        var first = controls[0];
        var last = controls[controls.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault(); last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault(); first.focus();
        }
      });
    }());
  </script>
  </main>'''}},
    # The G2-04 plant: one block wider than the 360px viewport, which is horizontal overflow and nothing
    # else. The width is a layout value, not a colour, so the token lint is unaffected.
    # The G2-04 plant: one unbroken token wider than the 360px viewport, which is horizontal extent
    # and nothing else. The first version of this plant used an inline style attribute and tripped the
    # token lint as well, because an inline style is exactly what that gate refuses; a plant that
    # mutates two properties is not evidence about either of them.
    'overflow_360': {'screen_insert': {
        'screen': 'orders-list', 'needle': '</main>',
        'value': '  <p class="summary-note">' + 'REF' * 60 + '</p>\n  </main>'}},
    'token_literal': {'screen_insert': {'screen': 'orders-list',
                                        'needle': '<h1 class="page-title">Orders</h1>',
                                        'value': '<style>.page-title { color: #1a73e8; }</style>\n    '
                                        '<h1 class="page-title">Orders</h1>'}},
    # Secondary text at 3.10:1 on white: a body-text pair under the 4.5:1 threshold, and the plant for
    # G2-03. Nothing else changes, so the only pair below threshold is the one this mutation makes.
    'contrast_below': {'set': {'path': ['colors', 'text.secondary'], 'value': '#929292'}},
}


def _copy_screens(target: Path) -> None:
    """Every plant ships the whole screens directory, so the only difference is the named mutation."""
    destination = target / 'screens'
    destination.mkdir(parents=True, exist_ok=True)
    for source in sorted((ROOT / 'design/screens').glob('*.html')):
        (destination / source.name).write_bytes(source.read_bytes())


def derive_screen_replace(spec: dict) -> str:
    screen = ROOT / 'design/screens' / f'{spec["screen_replace"]["screen"]}.html'
    text = screen.read_text(encoding='utf-8')
    needle = spec['screen_replace']['needle']
    if text.count(needle) != 1:
        raise SystemExit(f'{screen}: expected exactly one {needle!r}, found {text.count(needle)}')
    return text.replace(needle, spec['screen_replace']['value'])


def derive_screen_drop(spec: dict) -> str:
    screen = ROOT / 'design/screens' / f'{spec["screen_drop"]["screen"]}.html'
    lines = screen.read_text(encoding='utf-8').splitlines(keepends=True)
    kept = [line for line in lines if spec['screen_drop']['matching'] not in line]
    if len(kept) == len(lines):
        raise SystemExit(f'{screen}: nothing matched {spec["screen_drop"]["matching"]!r} to drop')
    return ''.join(kept)


def derive_screen(spec: dict) -> str:
    screen = ROOT / 'design/screens' / f'{spec["screen_insert"]["screen"]}.html'
    text = screen.read_text(encoding='utf-8')
    needle = spec['screen_insert']['needle']
    if text.count(needle) != 1:
        raise SystemExit(f'{screen}: expected exactly one {needle!r} to replace, found {text.count(needle)}')
    return text.replace(needle, spec['screen_insert']['value'])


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
        if 'manifest_set' in spec:
            manifest = json.loads((ROOT / 'design/screens.json').read_text(encoding='utf-8'))
            for screen in manifest['screens']:
                if screen['id'] == spec['manifest_set']['screen']:
                    screen[spec['manifest_set']['key']] = spec['manifest_set']['value']
            (target / 'screens.json').write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n',
                                                encoding='utf-8')
            print(f'wrote {target / "screens.json"} from design/screens.json ({spec})')
            continue
        if 'screen_replace' in spec:
            screen = spec['screen_replace']['screen']
            _copy_screens(target)
            (target / 'screens' / f'{screen}.html').write_text(derive_screen_replace(spec), encoding='utf-8')
            print(f'wrote {target / "screens" / (screen + ".html")} from design/screens ({spec})')
            continue
        if 'screen_drop' in spec:
            screen = spec['screen_drop']['screen']
            _copy_screens(target)
            (target / 'screens' / f'{screen}.html').write_text(derive_screen_drop(spec), encoding='utf-8')
            print(f'wrote {target / "screens" / (screen + ".html")} from design/screens ({spec})')
            continue
        if 'screen_insert' in spec:
            screen = spec['screen_insert']['screen']
            _copy_screens(target)
            (target / 'screens' / f'{screen}.html').write_text(derive_screen(spec), encoding='utf-8')
            print(f'wrote {target / "screens" / (screen + ".html")} from design/screens ({spec})')
            continue
        (target / 'tokens.json').write_text(
            json.dumps(derive(control, spec), indent=2, sort_keys=True) + '\n', encoding='utf-8')
        print(f'wrote {target / "tokens.json"} from clean ({spec})')


if __name__ == '__main__':
    main()
