"""G2-02, token lint: no colour, font size or spacing is hard-coded outside the design tokens.

The clean control for this gate is clean by construction: `design/app.css` is generated from the tokens by
`scripts/build_design_css.py`, so the only place a colour value exists in the tree is the generated
`:root` block, and the screens and components carry class names only. This producer enforces that on the
files it is given:

- a colour literal (`#abc`, `#aabbcc`, `rgb(...)`, `hsl(...)`) in a screen or component;
- an inline `style` attribute, which is where a hard-coded value usually hides;
- a numeric CSS property (`font-size`, `margin`, `padding`, `gap`, `width`, `height` and the like) with a
  `px`/`rem`/`em` value, in a style attribute or a `<style>` block, because a spacing value that is not a
  token is the same defect as a colour that is not a token.

Every finding names the file, the line and the literal, so a repair acts on a place rather than on a
verdict. The generated sheet needs no exemption clause: this lints `.html` only, and the sheet is `.css`,
so the exemption is structural rather than a rule someone has to remember.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

COLOUR = re.compile(r'#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})\b|\brgba?\([^)]*\)|\bhsla?\([^)]*\)')
INLINE_STYLE = re.compile(r'\sstyle\s*=')
NUMERIC_PROPERTY = re.compile(
    r'\b(?:font-size|margin|margin-(?:top|right|bottom|left)|padding|padding-(?:top|right|bottom|left)|'
    r'gap|row-gap|column-gap|width|height|min-height|min-width|max-width|line-height|border-radius)'
    r'\s*:\s*[^;{}"]*?\b\d+(?:\.\d+)?(?:px|rem|em)\b')
STYLE_BLOCK = re.compile(r'<style[^>]*>(.*?)</style>', re.DOTALL)


def lint(path: Path) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    text = path.read_text(encoding='utf-8')
    for number, line in enumerate(text.splitlines(), start=1):
        for match in COLOUR.finditer(line):
            findings.append({'rule_id': 'G2-02', 'location': f'{path.name}#L{number}',
                             'message': f'hard-coded colour {match.group(0)} at line {number}; colours come '
                                        f'from the design tokens',
                             'severity': 'blocker'})
        if INLINE_STYLE.search(line):
            findings.append({'rule_id': 'G2-02', 'location': f'{path.name}#L{number}',
                             'message': f'inline style attribute at line {number}; styling comes from the '
                                        f'generated sheet',
                             'severity': 'blocker'})
        numeric = NUMERIC_PROPERTY.search(line)
        if numeric:
            findings.append({'rule_id': 'G2-02', 'location': f'{path.name}#L{number}',
                             'message': f'hard-coded dimension {numeric.group(0).strip()!r} at line {number}; '
                                        f'spacing and type come from the design tokens',
                             'severity': 'blocker'})
    for block in STYLE_BLOCK.finditer(text):
        start = text[:block.start()].count('\n') + 1
        for offset, line in enumerate(block.group(1).splitlines()):
            numeric = NUMERIC_PROPERTY.search(line)
            if numeric:
                findings.append({'rule_id': 'G2-02', 'location': f'{path.name}#L{start + offset}',
                                 'message': f'hard-coded dimension {numeric.group(0).strip()!r} in a style '
                                            f'block; spacing and type come from the design tokens',
                                 'severity': 'blocker'})
    return findings


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', required=True, help='directory of screens and components to lint')
    args = parser.parse_args()
    root = Path(args.root)
    if not root.is_dir():
        print(f'G2-02: {args.root} is not a directory', file=sys.stderr)
        return 65
    targets = sorted(path for path in root.rglob('*')
                     if path.is_file() and path.suffix in ('.html', '.htm'))
    if not targets:
        print(f'G2-02: {args.root} holds no html to lint, so a pass would mean nothing', file=sys.stderr)
        return 65
    findings: list[dict[str, str]] = []
    for path in targets:
        findings.extend(lint(path))
    print(f'G2-02: {len(targets)} file(s) linted, {len(findings)} finding(s)', file=sys.stderr)
    import json
    print(json.dumps({'findings': findings, 'linted': [p.name for p in targets]}, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
