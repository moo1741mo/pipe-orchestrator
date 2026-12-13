"""Normalize declared diagnostic formats without inventing findings on malformed reports."""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .hashing import finding_fingerprint

_LEVELS = {'error': 'major', 'warning': 'minor', 'note': 'info', 'none': 'info',
           'blocker': 'blocker', 'major': 'major', 'minor': 'minor', 'info': 'info'}


@dataclass(frozen=True)
class Parsed:
    findings: list[dict[str, str]]
    skipped: int = 0
    executed: int | None = None
    xfail: int = 0


class ParseError(ValueError):
    """Output is absent, malformed, ambiguous, or not recognized."""


def _object(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ParseError('expected a diagnostic object')
    return value


def _array(value: Any) -> list[Any]:
    if not isinstance(value, list):
        raise ParseError('expected a diagnostic array')
    return value


def _text(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ParseError('expected a nonempty diagnostic string')
    return value.strip()


def _finding(rule: Any, location: Any, message: Any, level: Any) -> dict[str, str]:
    r, loc, msg, lv = map(_text, (rule, location, message, level))
    if lv not in _LEVELS:
        raise ParseError(f'unknown diagnostic severity {lv!r}')
    return {'rule_id': r, 'location': loc, 'message': msg, 'severity': _LEVELS[lv],
            'fingerprint': finding_fingerprint(r, loc, msg)}


def _json_findings(doc: Mapping[str, Any]) -> list[dict[str, str]]:
    out = []
    for item in _array(doc.get('findings')):
        r = _object(item)
        out.append(_finding(r.get('rule_id'), r.get('location'), r.get('message'), r.get('severity')))
    return out


def _sarif(doc: Mapping[str, Any]) -> list[dict[str, str]]:
    if doc.get('version') != '2.1.0':
        raise ParseError('expected SARIF version 2.1.0')
    runs = _array(doc.get('runs'))
    if not runs:
        raise ParseError('SARIF has no tool run')
    out = []
    for run_raw in runs:
        run = _object(run_raw)
        for raw in _array(run.get('results')):
            r = _object(raw)
            physical = _array(r.get('locations'))
            if not physical:
                raise ParseError('SARIF result has no location')
            loc = _object(_object(physical[0]).get('physicalLocation'))
            uri = _text(_object(loc.get('artifactLocation')).get('uri'))
            region = _object(loc.get('region', {}))
            if isinstance(region.get('startLine'), int):
                uri += f":{region['startLine']}"
                if isinstance(region.get('startColumn'), int):
                    uri += f":{region['startColumn']}"
            out.append(_finding(r.get('ruleId'), uri, _object(r.get('message')).get('text'),
                                r.get('level', 'warning')))
    return out


def _junit(text: str) -> Parsed:
    if re.search(r'<!\s*(?:DOCTYPE|ENTITY)\b', text, re.IGNORECASE):
        raise ParseError('JUnit DTDs and entities are forbidden')
    root = ET.fromstring(text)
    if root.tag not in ('testsuites', 'testsuite'):
        raise ParseError('expected a JUnit testsuite')
    cases = list(root.iter('testcase'))
    if not cases:
        raise ParseError('JUnit has no test cases')
    out = []
    skip_nodes = [child for case in cases if (child := case.find("skipped")) is not None]
    xfail = sum(node.get("type") == "pytest.xfail" for node in skip_nodes)
    skipped = len(skip_nodes) - xfail
    for case in cases:
        case_id = '.'.join(filter(None, (case.get('classname'), _text(case.get('name')))))
        if case.find('skipped') is not None:
            if case.find('error') is not None or case.find('failure') is not None:
                raise ParseError('JUnit testcase claims both skipped and failed')
            continue
        for result in case:
            if result.tag in ('error', 'failure'):
                message = result.get('message') or result.text or result.tag
                out.append(_finding(f'junit.{result.tag}', case_id, message,
                                    'blocker' if result.tag == 'error' else 'major'))
    return Parsed(out, skipped=skipped, executed=len(cases) - skipped, xfail=xfail)


def parse_report(kind: str, text: str) -> Parsed:
    """Read stdout or report bytes already captured by the caller; never fetch references."""
    try:
        if kind == 'junit':
            return _junit(text)
        if kind in ('json', 'sarif'):
            doc = _object(json.loads(text))
            return Parsed(_json_findings(doc) if kind == 'json' else _sarif(doc))
    except (ValueError, ET.ParseError) as exc:
        if isinstance(exc, ParseError):
            raise
        raise ParseError(f'malformed {kind} diagnostic output') from exc
    raise ParseError(f'unrecognized diagnostic format {kind!r}')


def parse(kind: str, text: str) -> list[dict[str, str]]:
    """Findings-only access for inspection, not a gate verdict."""
    return parse_report(kind, text).findings
