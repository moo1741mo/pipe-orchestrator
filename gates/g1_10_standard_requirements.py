"""G1-10, standard requirements: the five that every build needs are named, as a story or a non-goal.

The definition's rule is "auth, audit trail, deletion and export, error handling, notifications each
present as a story or an explicit non-goal". The clause that does the work is "explicit": a PRD that
never mentions deletion has not decided to leave it out, it has forgotten it, and the difference only
shows when someone has to answer for the product later.

This is a lexical check over the stories' text and criteria and the non-goals, with the word list
stated here rather than hidden:

- auth: sign in, log in, authentication, authorization, password, single sign-on, session;
- audit trail: audit log, audit trail, the words "audit" or "who changed";
- deletion and export: both halves must appear, deletion (delete, deletion, erase, right to be
  forgotten) and export (export, data portability), because the requirement is a pair and half of it
  is a different product decision;
- error handling: error message, error handling, error state, validation error, typed error, a 4xx
  status;
- notifications: notification, notify, email alert, push notification, reminder.

What it does not do: judge whether the story or non-goal is good. It proves the requirement is named
somewhere a reader will meet it. A well-written requirement that uses none of these words would be
refused, and that is the cost of a lexical rule, stated here rather than discovered at review.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

TOPICS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ('auth', (r'sign[- ]?in', r'log[- ]?in', r'authenticat', r'authori[sz]at', r'\bpassword\b',
              r'single sign-on', r'\bsso\b', r'\bsession\b')),
    ('audit trail', (r'audit log', r'audit trail', r'\baudit', r'who changed')),
    ('deletion', (r'delet', r'\berase\b', r'right to be forgotten')),
    ('export', (r'\bexport', r'data portability')),
    ('error handling', (r'error message', r'error handling', r'error state', r'validation error',
                        r'typed error', r'\b4\d\d\b')),
    ('notifications', (r'notif', r'email alert', r'push notification', r'\breminder')),
)
# "deletion and export" is one requirement of the definition, so its two halves are reported as one
# finding when either is missing, and the message names which half.
PAIRED = ('deletion', 'export')


def _corpus(document: dict) -> list[tuple[str, str]]:
    """Every string a reader of the PRD would meet the requirement in, with where it came from."""
    out: list[tuple[str, str]] = []
    stories = document.get('stories')
    if isinstance(stories, list):
        for index, story in enumerate(stories):
            if not isinstance(story, dict):
                continue
            for key in ('story', 'title'):
                text = story.get(key)
                if isinstance(text, str) and text.strip():
                    out.append((f'/stories/{index}/{key}', text))
            criteria = story.get('criteria')
            if isinstance(criteria, list):
                for position, text in enumerate(criteria):
                    if isinstance(text, str) and text.strip():
                        out.append((f'/stories/{index}/criteria/{position}', text))
    non_goals = document.get('non_goals')
    if isinstance(non_goals, list):
        for index, text in enumerate(non_goals):
            if isinstance(text, str) and text.strip():
                out.append((f'/non_goals/{index}', text))
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--prd', required=True)
    args = parser.parse_args()
    try:
        document = json.loads(Path(args.prd).read_text(encoding='utf-8'))
    except json.JSONDecodeError as exc:
        print(f'G1-10: input is not valid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}',
              file=sys.stderr)
        return 65
    findings: list[dict[str, str]] = []
    corpus = _corpus(document)
    if not corpus:
        findings.append(_finding('/stories', 'the PRD has no story text, no criteria and no non-goals, '
                                             'so none of the five standard requirements can be shown'))

    def found(patterns: tuple[str, ...]) -> tuple[str, str] | None:
        for path, text in corpus:
            for pattern in patterns:
                if re.search(pattern, text, flags=re.IGNORECASE):
                    return path, text
        return None

    matched = {topic: found(patterns) for topic, patterns in TOPICS}
    reported: set[str] = set()
    for topic, _ in TOPICS:
        if topic in PAIRED:
            missing = [half for half in PAIRED if matched[half] is None]
            if missing:
                key = 'deletion and export'
                if key in reported:
                    continue
                reported.add(key)
                findings.append(_finding(
                    '', f'no story and no non-goal addresses {" or ".join(missing)}: the requirement is '
                        f'"deletion and export", and a PRD that is silent about it has forgotten it '
                        f'rather than decided against it'))
            continue
        if matched[topic] is None:
            findings.append(_finding(
                '', f'no story and no non-goal addresses {topic}: every build needs it named, as a '
                    f'story or as an explicit non-goal'))

    print(json.dumps({'findings': findings}, indent=2, sort_keys=True))
    return 0


def _finding(path: str, message: str) -> dict[str, str]:
    return {'rule_id': 'G1-10', 'location': f'prd.json#{path}', 'message': message,
            'severity': 'blocker'}


if __name__ == '__main__':
    sys.exit(main())
