"""G2-08, traceability: every requirement has a screen, and every screen has a requirement.

The row's rule has two directions and both are checked, because either one alone is satisfiable by doing
nothing: a PRD whose stories have no screen is a design that has not started, and a screen that maps to no
story is a screen nobody asked for.

Requirements are the PRD's story ids. A screen's `requirements` list must be non-empty, every id in it must
resolve to a story in the PRD, and every story id must appear in at least one screen. An id that does not
resolve is a finding about the mapping rather than about the PRD, and the message says which.

What it does not do: judge whether the mapping is good, or whether a screen covers a story's criteria. It
proves the two lists refer to each other and to the artifact, which is what the row asks.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _load(path: str, label: str) -> tuple[dict | None, int]:
    try:
        return json.loads(Path(path).read_text(encoding='utf-8')), 0
    except json.JSONDecodeError as exc:
        print(f'G2-08: {label} is not valid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}',
              file=sys.stderr)
        return None, 65
    except OSError as exc:
        print(f'G2-08: cannot read {label}: {exc}', file=sys.stderr)
        return None, 65


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--screens', required=True)
    parser.add_argument('--prd', required=True)
    args = parser.parse_args()
    manifest, code = _load(args.screens, 'the screen manifest')
    if manifest is None:
        return code
    prd, code = _load(args.prd, 'the PRD')
    if prd is None:
        return code

    stories = prd.get('stories')
    if not isinstance(stories, list) or not stories:
        print('G2-08: the PRD lists no stories, so no requirement can be traced', file=sys.stderr)
        return 65
    story_ids = [story.get('id') for story in stories if isinstance(story, dict) and story.get('id')]
    screens = manifest.get('screens')
    if not isinstance(screens, list) or not screens:
        print('G2-08: the manifest lists no screens, so a pass would mean nothing', file=sys.stderr)
        return 65

    findings: list[dict[str, str]] = []
    mapped: set[str] = set()
    for index, screen in enumerate(screens):
        identifier = screen.get('id') or f'#{index}'
        requirements = list(screen.get('requirements') or [])
        if not requirements:
            findings.append(_finding(f'/screens/{index}/requirements',
                                     f'screen {identifier} maps to no requirement: a screen nobody asked '
                                     f'for is a screen to delete or a story to write'))
            continue
        for requirement in requirements:
            if requirement not in story_ids:
                findings.append(_finding(f'/screens/{index}/requirements',
                                         f'screen {identifier} maps to {requirement!r}, which is not a story '
                                         f'in the PRD ({", ".join(story_ids)})'))
            else:
                mapped.add(requirement)
    for story_id in story_ids:
        if story_id not in mapped:
            findings.append(_finding('',
                                     f'story {story_id} maps to no screen: the design does not answer it'))

    print(json.dumps({'findings': findings, 'stories': story_ids,
                      'screens': [screen.get('id') for screen in screens]}, indent=2, sort_keys=True))
    return 0


def _finding(path: str, message: str) -> dict[str, str]:
    return {'rule_id': 'G2-08', 'location': f'screens.json#{path}', 'message': message,
            'severity': 'blocker'}


if __name__ == '__main__':
    sys.exit(main())
