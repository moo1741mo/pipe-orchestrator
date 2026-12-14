"""G1-02, testable criteria: every story carries at least one Given/When/Then criterion.

A story whose criteria cannot be turned into a test is the defect this gate exists to catch, so the
check is on the shape of the criterion rather than on the story's prose. Each refusal names the story
id, the index of the offending criterion and what a usable one needs, so a repair brief can act on it
without reading the whole PRD.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# Given <state>, when <action>, then <observable outcome>. The order is fixed because a criterion
# that names an outcome before a state cannot be read as a test.
SHAPE = re.compile(r'\bgiven\b.+\bwhen\b.+\bthen\b', re.IGNORECASE | re.DOTALL)


def check_story(story: object, index: int, out: list[dict[str, str]]) -> None:
    if not isinstance(story, dict):
        out.append(_finding(f'/stories/{index}', 'story is not an object, so it cannot carry criteria'))
        return
    story_id = story.get('id') or f'#{index}'
    criteria = story.get('criteria')
    if not isinstance(criteria, list) or not criteria:
        out.append(_finding(f'/stories/{index}/criteria',
                            f'story {story_id} has no criteria; at least one Given/When/Then '
                            f'criterion is required'))
        return
    usable = [criterion for criterion in criteria
              if isinstance(criterion, str) and SHAPE.search(criterion)]
    if usable:
        return
    out.append(_finding(f'/stories/{index}/criteria',
                        f'story {story_id} has {len(criteria)} criterion/criteria and none is a '
                        f'Given/When/Then statement, so no test can be derived from it'))


def _finding(location: str, message: str) -> dict[str, str]:
    return {'rule_id': 'G1-02', 'location': f'prd.json#{location}', 'message': message,
            'severity': 'blocker'}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--prd', required=True)
    args = parser.parse_args()
    try:
        document = json.loads(Path(args.prd).read_text(encoding='utf-8'))
    except json.JSONDecodeError as exc:
        # Malformed input is an error, not a fail and never a pass: no finding, no stdout, exit 65.
        print(f'G1-02: input is not valid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}',
              file=sys.stderr)
        return 65
    stories = document.get('stories')
    findings: list[dict[str, str]] = []
    if not isinstance(stories, list):
        findings.append(_finding('/stories', 'the PRD has no stories list to check criteria against'))
    else:
        for index, story in enumerate(stories):
            check_story(story, index, findings)
    print(json.dumps({'findings': findings}, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
