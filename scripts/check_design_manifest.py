"""Check the design manifest against what is actually rendered, rather than trusting either one.

The empty-pass boundary in M4-DESIGN-SYSTEM names this exact hole: a component set whose "states" are
declared in a manifest that nothing checks against the rendered component is a claim, not evidence. So
this reads `design/components.json` and, when it exists, `design/screens.json`, and for every entry:

- the render file named in the manifest must exist;
- the `data-state` values in that file must equal the declared states exactly, because a declared state
  nobody rendered is a promise and a rendered state nobody declared is an undocumented surface;
- every token the entry names must exist in `design/tokens.json`;
- the render must not carry a hex colour literal or an inline `style` attribute, which is the same rule
  G2-02 will enforce, checked here so the clean control is clean by construction rather than by luck;
- every pair in the token file must name at least one component or screen that uses it, and every name
  it gives must exist, so "every pair the component set uses" is a claim with a check behind it.

Usage: python scripts/check_design_manifest.py [--design DIR]
Exit: 0 when every check holds, 1 with findings, 65 when an input cannot be read.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEX = re.compile(r'#[0-9a-fA-F]{3,8}\b')
INLINE_STYLE = re.compile(r'\sstyle\s*=')
DATA_STATE = re.compile(r'data-state="([^"]+)"')
DATA_SCREEN_STATE = re.compile(r'data-screen-state="([^"]+)"')


def _states_in(path: Path, pattern: re.Pattern[str] = DATA_STATE) -> list[str]:
    return pattern.findall(path.read_text(encoding='utf-8'))


def check(design: Path) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    tokens = json.loads((design / 'tokens.json').read_text(encoding='utf-8'))
    colour_names = set(tokens['colors'])
    entries: list[tuple[str, dict]] = []
    for kind, name in (('component', 'components.json'), ('screen', 'screens.json')):
        path = design / name
        if not path.exists():
            if kind == 'component':
                findings.append({'where': name, 'message': 'the component manifest is missing'})
            continue
        manifest = json.loads(path.read_text(encoding='utf-8'))
        key = 'components' if kind == 'component' else 'screens'
        for entry in manifest.get(key, []):
            entries.append((kind, entry))

    ids = {entry['id'] for _, entry in entries}
    for kind, entry in entries:
        label = f'{kind} {entry.get("id")}'
        # Manifest paths are repository-relative ('design/components/...'); they are resolved under the
        # design directory this run was given, so a copy of the tree can be checked without editing the
        # manifest, which is what makes the mutation tests below meaningful.
        relative = str(entry.get('render', ''))
        if relative.startswith('design/'):
            relative = relative[len('design/'):]
        render = design / relative
        if not entry.get('render') or not render.is_file():
            findings.append({'where': label, 'message': f'the render file {entry.get("render")!r} does not exist'})
            continue
        text = render.read_text(encoding='utf-8')
        declared = list(entry.get('states') or [])
        if not declared:
            findings.append({'where': label, 'message': 'the entry declares no states'})
        rendered = _states_in(render, DATA_STATE if kind == 'component' else DATA_SCREEN_STATE)
        missing = [state for state in declared if state not in rendered]
        undeclared = [state for state in rendered if state not in declared]
        if missing:
            findings.append({'where': label,
                             'message': f'declared but not rendered: {", ".join(missing)}'})
        if undeclared:
            findings.append({'where': label,
                             'message': f'rendered but not declared: {", ".join(undeclared)}'})
        if kind == 'screen' and not (entry.get('requirements') or []):
            findings.append({'where': label, 'message': 'maps to no requirement'})
        for token in entry.get('tokens') or []:
            if token not in colour_names:
                findings.append({'where': label, 'message': f'names token {token!r}, which is not in tokens.json'})
        literal = HEX.search(text)
        if literal:
            findings.append({'where': label,
                             'message': f'carries the colour literal {literal.group(0)}; colours come from tokens'})
        if INLINE_STYLE.search(text):
            findings.append({'where': label,
                             'message': 'carries an inline style attribute; styling comes from the sheet'})

    for pair in tokens.get('pairs', []):
        users = pair.get('used_by') or []
        if not users:
            findings.append({'where': f'pair {pair.get("id")}',
                             'message': 'no component or screen uses this pair'})
        for user in users:
            if user not in ids:
                findings.append({'where': f'pair {pair.get("id")}',
                                 'message': f'names {user!r} as a user, which is not a component or screen'})
    return findings


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--design', default=str(ROOT / 'design'))
    args = parser.parse_args()
    try:
        findings = check(Path(args.design))
    except (OSError, json.JSONDecodeError) as exc:
        print(f'design manifest: cannot read the design directory: {exc}', file=sys.stderr)
        return 65
    if not findings:
        print('design manifest: every declared state is rendered, every token exists, every pair has a user')
        return 0
    for finding in findings:
        print(f'design manifest: {finding["where"]}: {finding["message"]}', file=sys.stderr)
    print(f'design manifest: {len(findings)} finding(s)', file=sys.stderr)
    return 1


if __name__ == '__main__':
    sys.exit(main())
