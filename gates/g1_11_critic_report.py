"""G1-11, the critic report: any blocker blocks, absence is never a pass, and every cited id must resolve.

The definition (v1.5, M4-G1-RULES) rules that this gate reads the critic's report, and lists six conditions.
This producer implements them in the order they can fail:

1. A missing report is refused. It is a finding, not a pass: a gate that reads a report passes silently when
   there is nothing to read.
2. A report that does not validate against A.2's shape is an error (exit 65), not a finding and never a pass.
   A malformed report is indistinguishable from a clean one to a reader, so the gate must not resolve that
   ambiguity toward green. The shape is `model_id`, `report_sha256`, `defects` (each with id, severity,
   location, defect, why_it_matters, required_fix, verification), `unverifiable_items`,
   `gate_gap_suggestions` and `checks_ran`. `report_sha256` is the SHA-256 of the report's canonical JSON
   with that field removed, because a file cannot contain its own hash; the gate recomputes it and refuses a
   report that names a hash which is not its own.
3. Any blocker-severity defect refuses whatever its subject. Every story id its `location` cites is named in
   the refusal, and each must resolve to a story in the PRD: an id that does not exist is an error about the
   report rather than a finding about the PRD, because otherwise "names both ids" is satisfiable with
   invented ids. Non-blocker defects are reported in the output but do not block, which is what "any
   blocker-severity item blocks" says and no more.
4. The checks-ran line is required on every report, clean or not, which v1.5 makes stricter than Appendix A's
   letter and states the reason for: one line is what distinguishes a critic that looked from one that
   returned what it was primed to return. A report without it fails.

What this cannot prove, stated here as the definition states it: no provider call happens in M4, so the
critic runs on the stub model. A green G1-11 proves the gate's refusal over a report shape; it does not
prove that a model finds a semantic contradiction. The report carries the critic's `model_id` so that the
same row can be re-read unchanged when a real provider runs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

SEVERITIES = ('blocker', 'major', 'minor')
DEFECT_FIELDS = ('id', 'severity', 'location', 'defect', 'why_it_matters', 'required_fix', 'verification')
STORY_ID = re.compile(r'\bS\d+\b')


def _canonical(report: dict) -> bytes:
    body = {key: value for key, value in report.items() if key != 'report_sha256'}
    return json.dumps(body, sort_keys=True, separators=(',', ':')).encode('utf-8')


def _shape_problem(report: object) -> str | None:
    if not isinstance(report, dict):
        return 'the report is not a JSON object'
    for key in ('model_id', 'report_sha256'):
        if not isinstance(report.get(key), str) or not report[key].strip():
            return f'the report has no {key}'
    for key in ('defects', 'unverifiable_items', 'gate_gap_suggestions', 'checks_ran'):
        if not isinstance(report.get(key), list):
            return f'the report has no {key} list'
    for index, defect in enumerate(report['defects']):
        if not isinstance(defect, dict):
            return f'defect #{index} is not an object'
        for field in DEFECT_FIELDS:
            if not isinstance(defect.get(field), str) or not defect[field].strip():
                return f'defect #{index} has no {field}'
        if defect['severity'] not in SEVERITIES:
            return (f'defect #{index} has severity {defect["severity"]!r}, which is not one of '
                    f'{", ".join(SEVERITIES)}')
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--report', required=True)
    parser.add_argument('--prd', required=True)
    args = parser.parse_args()

    path = Path(args.report)
    if not path.is_file():
        print(json.dumps({'findings': [_finding('critic_report.json',
                                                'there is no critic report, so the gate has nothing to '
                                                'read and refuses rather than passing on an absence')]},
                         indent=2, sort_keys=True))
        return 0
    try:
        report = json.loads(path.read_text(encoding='utf-8'))
    except json.JSONDecodeError as exc:
        print(f'G1-11: the critic report is not valid JSON: {exc.msg} at line {exc.lineno} column '
              f'{exc.colno}', file=sys.stderr)
        return 65
    problem = _shape_problem(report)
    if problem is not None:
        print(f'G1-11: the critic report does not validate against A.2s shape: {problem}', file=sys.stderr)
        return 65
    actual = hashlib.sha256(_canonical(report)).hexdigest()
    if report['report_sha256'] != actual:
        print(f'G1-11: the report names sha256 {report["report_sha256"][:12]} and hashes to {actual[:12]}; '
              f'a report that does not name itself cannot bind a gate result to it', file=sys.stderr)
        return 65

    try:
        prd = json.loads(Path(args.prd).read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        print(f'G1-11: cannot read the PRD: {exc}', file=sys.stderr)
        return 65
    stories = prd.get('stories')
    story_ids = {story.get('id') for story in stories or [] if isinstance(story, dict)}
    if not story_ids:
        print('G1-11: the PRD lists no stories, so a cited id cannot be resolved', file=sys.stderr)
        return 65

    findings: list[dict[str, str]] = []
    reported: list[dict[str, str]] = []
    for defect in report['defects']:
        cited = STORY_ID.findall(defect['location'])
        unresolved = [story for story in cited if story not in story_ids]
        if unresolved:
            print(f'G1-11: defect {defect["id"]} cites {", ".join(unresolved)}, which is not a story in the '
                  f'PRD ({", ".join(sorted(story_ids))}); that is an error about the report rather than a '
                  f'finding about the PRD', file=sys.stderr)
            return 65
        if defect['severity'] == 'blocker':
            names = f' citing {", ".join(cited)}' if cited else ''
            findings.append(_finding(f'critic_report.json#/defects/{report["defects"].index(defect)}',
                                     f'blocker {defect["id"]}{names}: {defect["defect"]} '
                                     f'(required fix: {defect["required_fix"]})'))
        else:
            reported.append({'id': defect['id'], 'severity': defect['severity'], 'location': defect['location']})
    if not report['checks_ran']:
        findings.append(_finding('critic_report.json#/checks_ran',
                                 'the report does not name the checks it ran; a clean report without that '
                                 'line is a critic that may not have looked'))

    print(json.dumps({'findings': findings,
                      'critic': {'model_id': report['model_id'],
                                 'report_sha256': report['report_sha256'],
                                 'checks_ran': report['checks_ran']},
                      'reported_not_blocking': reported,
                      'unverifiable_items': report['unverifiable_items'],
                      'gate_gap_suggestions': report['gate_gap_suggestions']},
                     indent=2, sort_keys=True))
    return 0


def _finding(path: str, message: str) -> dict[str, str]:
    return {'rule_id': 'G1-11', 'location': f'{path}', 'message': message, 'severity': 'blocker'}


if __name__ == '__main__':
    sys.exit(main())
