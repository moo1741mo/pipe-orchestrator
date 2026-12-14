"""Compute the contrast matrix from the token file, rather than reading a table someone filled in.

A contrast table that lists pairs without ratios is a claim, not evidence: nobody can check it and it
cannot go stale in a way anybody notices. This script takes `design/tokens.json`, computes the WCAG 2.2
relative luminance of every colour the pairs name, prints the ratio beside the threshold each pair must
meet, writes the matrix to `design/contrast-matrix.json`, and exits non-zero naming every pair below its
threshold.

The formula is WCAG 2.2's, not an approximation:

    channel c in [0,1]: c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
    L = 0.2126 R + 0.7152 G + 0.0722 B
    ratio = (Lmax + 0.05) / (Lmin + 0.05)

Usage: python scripts/contrast_matrix.py [--tokens PATH] [--out PATH]
Exit: 0 when every pair meets its threshold, 1 when any pair is below it, 65 when the input is unusable.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _channel(value: int) -> float:
    c = value / 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_colour: str) -> float:
    text = hex_colour.strip().lstrip('#')
    if len(text) != 6:
        raise ValueError(f'{hex_colour!r} is not a six-digit hex colour')
    try:
        red, green, blue = (int(text[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError as exc:
        raise ValueError(f'{hex_colour!r} is not a hex colour: {exc}') from exc
    return 0.2126 * _channel(red) + 0.7152 * _channel(green) + 0.0722 * _channel(blue)


def ratio(fg: str, bg: str) -> float:
    a, b = relative_luminance(fg), relative_luminance(bg)
    lighter, darker = max(a, b), min(a, b)
    return (lighter + 0.05) / (darker + 0.05)


def build(tokens: dict) -> tuple[dict, list[dict]]:
    colours = tokens.get('colors')
    thresholds = tokens.get('thresholds')
    pairs = tokens.get('pairs')
    if not isinstance(colours, dict) or not isinstance(thresholds, dict) or not isinstance(pairs, list):
        raise ValueError('the token file needs colors, thresholds and pairs')
    rows: list[dict] = []
    failures: list[dict] = []
    for pair in pairs:
        name = pair.get('id')
        usage = pair.get('usage')
        if usage not in thresholds:
            raise ValueError(f'pair {name!r} uses {usage!r}, which is not a threshold')
        try:
            fg_hex, bg_hex = colours[pair['fg']], colours[pair['bg']]
        except KeyError as missing:
            raise ValueError(f'pair {name!r} names a token that is not in colors: {missing}') from missing
        measured = round(ratio(fg_hex, bg_hex), 2)
        threshold = float(thresholds[usage])
        row = {'id': name, 'fg': pair['fg'], 'fg_hex': fg_hex, 'bg': pair['bg'], 'bg_hex': bg_hex,
               'usage': usage, 'threshold': threshold, 'ratio': measured,
               'passes': measured >= threshold, 'used_by': pair.get('used_by', [])}
        rows.append(row)
        if not row['passes']:
            failures.append(row)
    matrix = {
        'source': 'design/tokens.json',
        'formula': 'WCAG 2.2 relative luminance, ratio = (Lmax + 0.05) / (Lmin + 0.05)',
        'thresholds': thresholds,
        'pairs': sorted(rows, key=lambda row: (row['usage'], row['id'])),
        'failures': [row['id'] for row in failures],
    }
    return matrix, failures


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--tokens', default=str(ROOT / 'design/tokens.json'))
    parser.add_argument('--out', default=str(ROOT / 'design/contrast-matrix.json'))
    args = parser.parse_args()
    try:
        tokens = json.loads(Path(args.tokens).read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        print(f'contrast: cannot read {args.tokens}: {exc}', file=sys.stderr)
        return 65
    try:
        matrix, failures = build(tokens)
    except ValueError as exc:
        print(f'contrast: {exc}', file=sys.stderr)
        return 65

    width = max(len(row['id']) for row in matrix['pairs'])
    print(f'{"pair".ljust(width)}  {"usage":6}  {"ratio":>6}  {"threshold":>9}  verdict')
    for row in matrix['pairs']:
        verdict = 'pass' if row['passes'] else 'BELOW THRESHOLD'
        print(f'{row["id"].ljust(width)}  {row["usage"]:6}  {row["ratio"]:6.2f}  {row["threshold"]:9.2f}  '
              f'{verdict}')
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(matrix, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    print(f'\n{len(matrix["pairs"])} pairs, {len(failures)} below threshold; matrix written to {args.out}')
    for row in failures:
        print(f'contrast: {row["id"]} ({row["fg"]} on {row["bg"]}) measures {row["ratio"]:.2f}:1 against '
              f'a {row["threshold"]:.2f}:1 threshold', file=sys.stderr)
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
