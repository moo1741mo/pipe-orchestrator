"""G2-07, state manifest: every screen declares its states and renders them, and the required ones are there.

The row asks that every screen declare and render empty, loading, error, success and forbidden "where
applicable", and the empty-pass boundary warns about a manifest nothing checks. So this gate does two
things and states the second one's rule rather than leaving "applicable" to taste:

1. declared equals rendered. Every state a screen declares must appear in its render as
   `data-screen-state`, and every `data-screen-state` in the render must be declared. A declared state
   nobody rendered is a promise; a rendered state nobody declared is an undocumented surface.
2. the states that are always required are required: `error` and `success` on every screen, because every
   screen can fail and every screen can succeed. `empty` and `loading` are required on a screen that
   renders a table, because a list surface with no empty state shows a blank page to a new account.
   `forbidden` is required on a screen whose manifest says `role_gated`, which is the screen admitting
   that some roles cannot use it.

That is a narrower rule than "where applicable" read loosely, and it is checkable, which the loose reading
is not. What it does not do: judge whether a state is well designed, or whether a screen that is not
role-gated should be.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ALWAYS = ('error', 'success')
TABLE_STATES = ('empty', 'loading')
ROLE_STATES = ('forbidden',)
SCREEN_STATE = re.compile(r'data-screen-state="([^"]+)"')


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--screens', required=True, help='the screen manifest')
    parser.add_argument('--root', required=True, help='directory holding the rendered screens')
    args = parser.parse_args()
    try:
        manifest = json.loads(Path(args.screens).read_text(encoding='utf-8'))
    except json.JSONDecodeError as exc:
        print(f'G2-07: the manifest is not valid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}',
              file=sys.stderr)
        return 65
    except OSError as exc:
        print(f'G2-07: cannot read {args.screens}: {exc}', file=sys.stderr)
        return 65
    root = Path(args.root)
    screens = manifest.get('screens')
    if not isinstance(screens, list) or not screens:
        print('G2-07: the manifest lists no screens, so a pass would mean nothing', file=sys.stderr)
        return 65

    findings: list[dict[str, str]] = []
    for index, screen in enumerate(screens):
        identifier = screen.get('id') or f'#{index}'
        render_name = str(screen.get('render') or '')
        render = root / Path(render_name).name
        if not render.is_file():
            findings.append(_finding(f'/screens/{index}', f'screen {identifier} names no render that exists '
                                                            f'in {root}'))
            continue
        text = render.read_text(encoding='utf-8')
        declared = list(screen.get('states') or [])
        rendered = SCREEN_STATE.findall(text)
        for state in declared:
            if state not in rendered:
                findings.append(_finding(f'/screens/{index}/states',
                                         f'screen {identifier} declares {state!r} and does not render it'))
        for state in rendered:
            if state not in declared:
                findings.append(_finding(f'/screens/{index}/states',
                                         f'screen {identifier} renders {state!r} and does not declare it'))
        required = list(ALWAYS)
        if '<table' in text:
            required += TABLE_STATES
        if screen.get('role_gated'):
            required += ROLE_STATES
        for state in required:
            if state not in declared:
                why = ('every screen can fail and every screen can succeed' if state in ALWAYS
                       else 'a list surface with no empty state shows a blank page to a new account'
                       if state in TABLE_STATES else 'a role-gated screen must say what a refused role sees')
                findings.append(_finding(f'/screens/{index}/states',
                                         f'screen {identifier} does not declare {state!r}: {why}'))

    print(json.dumps({'findings': findings, 'screens': [s.get('id') for s in screens]},
                     indent=2, sort_keys=True))
    return 0


def _finding(path: str, message: str) -> dict[str, str]:
    return {'rule_id': 'G2-07', 'location': f'screens.json#{path}', 'message': message,
            'severity': 'blocker'}


if __name__ == '__main__':
    sys.exit(main())
