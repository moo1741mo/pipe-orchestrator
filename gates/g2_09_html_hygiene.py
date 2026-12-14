"""G2-09, HTML hygiene: no external network reference, no placeholder text, and tags that balance.

Three checks on the files as written rather than as rendered, which is the point of the row's plant: a
`<script src="https://...">` is invisible in a screenshot and obvious in the bytes, so a gate that passes
it is reading a rendered page rather than the file.

1. No external reference. Any `src`, `href`, `action`, `formaction` or `srcset` whose value is a URL with a
   scheme (http, https, //) is refused. A mockup that reaches the network is a mockup that cannot be
   shown in a sandbox with no network, and it is also a request the reader did not ask for.
2. No placeholder text. "lorem ipsum", "dolor sit amet", "TODO", "TBD", "FIXME" and "xxx" are refused,
   case-insensitively, because a screen that ships placeholder copy is a screen nobody read.
3. Tags balance. A small parser walk refuses an unclosed or stray end tag and reports the line, so a
   malformed document fails here rather than at the browser's discretion.

What it does not do: full HTML validation against the specification. The row names html-validate, which is
not in this image; the catalogue's rule text says what this producer does rather than borrowing the tool's
name for a different check.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

URL_ATTRIBUTE = re.compile(r'\b(?:src|href|action|formaction|srcset)\s*=\s*"([^"]*)"', re.IGNORECASE)
PLACEHOLDER = re.compile(r'lorem ipsum|dolor sit amet|\bTODO\b|\bTBD\b|\bFIXME\b|\bxxx\b', re.IGNORECASE)
VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param',
        'source', 'track', 'wbr'}


class _Balance(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, int]] = []
        self.problems: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag not in VOID:
            self.stack.append((tag, self.getpos()[0]))

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID:
            return
        if not self.stack:
            self.problems.append(f'stray </{tag}> at line {self.getpos()[0]}')
            return
        open_tag, line = self.stack.pop()
        if open_tag != tag:
            self.problems.append(f'</{tag}> at line {self.getpos()[0]} closes <{open_tag}> opened at '
                                 f'line {line}')

    def close(self) -> None:  # type: ignore[override]
        super().close()
        for tag, line in self.stack:
            self.problems.append(f'<{tag}> opened at line {line} is never closed')


def check(path: Path) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    text = path.read_text(encoding='utf-8')
    for number, line in enumerate(text.splitlines(), start=1):
        for match in URL_ATTRIBUTE.finditer(line):
            value = match.group(1).strip()
            if re.match(r'^(?:[a-z][a-z0-9+.-]*:|//)', value, re.IGNORECASE):
                findings.append(_finding(f'{path.name}#L{number}',
                                         f'external reference {value!r} at line {number}: a mockup may not '
                                         f'reach the network'))
        for match in PLACEHOLDER.finditer(line):
            findings.append(_finding(f'{path.name}#L{number}',
                                     f'placeholder text {match.group(0)!r} at line {number}'))
    parser = _Balance()
    parser.feed(text)
    parser.close()
    for problem in parser.problems:
        findings.append(_finding(f'{path.name}', problem))
    return findings


def _finding(location: str, message: str) -> dict[str, str]:
    return {'rule_id': 'G2-09', 'location': location, 'message': message, 'severity': 'blocker'}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', required=True)
    args = parser.parse_args()
    root = Path(args.root)
    if not root.is_dir():
        print(f'G2-09: {args.root} is not a directory', file=sys.stderr)
        return 65
    targets = sorted(path for path in root.rglob('*') if path.is_file() and path.suffix in ('.html', '.htm'))
    if not targets:
        print(f'G2-09: {args.root} holds no html, so a pass would mean nothing', file=sys.stderr)
        return 65
    findings: list[dict[str, str]] = []
    for path in targets:
        findings.extend(check(path))
    print(f'G2-09: {len(targets)} file(s) checked, {len(findings)} finding(s)', file=sys.stderr)
    print(json.dumps({'findings': findings, 'checked': [p.name for p in targets]}, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
