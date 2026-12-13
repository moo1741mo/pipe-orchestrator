"""Validate and exercise a toy pack without assigning a production pack status."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from pipe import gate_parsers, gate_sandbox


class PackRefused(ValueError):
    """The declared pack, expected gate set or planted defect does not match."""


def _object(value: Any, keys: set[str], label: str) -> dict[str, Any]:
    if not isinstance(value, dict) or value.keys() != keys:
        raise PackRefused(f'{label} fields must be {sorted(keys)}')
    return value


def _ident(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r'[a-z][a-z0-9-]{1,63}', value):
        raise PackRefused('expected a stable lower-case id')
    return value


def _input_path(value: Any) -> str:
    if not isinstance(value, str) or re.fullmatch(r'[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9_-]+)?', value) is None:
        raise PackRefused('toy pack input must be a relative basename')
    return value


def load(manifest: Path) -> dict[str, Any]:
    """Read the narrow v1 JSON toy-pack manifest, not the future general pack format."""
    try:
        payload = json.loads(manifest.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise PackRefused('toy pack manifest is unreadable') from exc
    doc = _object(payload, {'schema_version', 'pack_id', 'contract', 'gates'}, 'manifest')
    if type(doc['schema_version']) is not int or doc['schema_version'] != 1:
        raise PackRefused('toy pack manifest version is not recognized')
    _ident(doc['pack_id'])
    contract = _object(doc['contract'], {'source', 'export'}, 'contract')
    _input_path(contract['source'])
    _ident(contract['export'])
    if not isinstance(doc['gates'], list) or not doc['gates']:
        raise PackRefused('manifest must declare blocking gates')
    seen = set()
    for gate_raw in doc['gates']:
        gate = _object(gate_raw, {'id', 'version', 'blocking', 'parser', 'scope'}, 'gate')
        name = _ident(gate['id'])
        if name in seen:
            raise PackRefused(f'duplicate gate {name}')
        if type(gate['version']) is not int or gate['version'] < 1 or gate['blocking'] is not True:
            raise PackRefused(f'{name} must name a positive version and be blocking')
        if gate['parser'] != 'json' or gate['scope'] not in ('contract', 'readme', 'config'):
            raise PackRefused(f'{name} does not name a supported toy gate')
        seen.add(name)
    return doc


def _run(workspace: Path, gate: dict[str, Any], contract: dict[str, Any]) -> list[dict[str, str]]:
    report = gate_sandbox.run(['/usr/bin/python3', '/work/tool.py', gate['scope'],
                               contract['source'], contract['export']], workspace)
    if report.timed_out or report.exit_code not in (0, 1):
        raise PackRefused(f"{gate['id']} tool error or timeout: {report.stderr}")
    try:
        parsed = gate_parsers.parse_report(gate['parser'], report.stdout)
        findings = parsed.findings
        if parsed.skipped:
            raise PackRefused(f"{gate['id']} skipped {parsed.skipped} test cases; certification refused")
    except gate_parsers.ParseError as exc:
        raise PackRefused(f"{gate['id']} malformed tool report") from exc
    if (report.exit_code == 1) != bool(findings):
        raise PackRefused(f"{gate['id']} exit code disagrees with findings")
    return findings


def certify(manifest_file: Path, expected_file: Path, clean: Path,
            cases: dict[str, Path]) -> dict[str, Any]:
    """Require every independent expected gate and demonstrate a distinct planted defect for each."""
    try:
        gate_sandbox.require_launcher()
    except gate_sandbox.SandboxUnavailable as exc:
        raise PackRefused(f'pack certification refused: {exc}') from exc
    manifest = load(manifest_file)
    expectation = json.loads(expected_file.read_text(encoding='utf-8'))
    expect = _object(expectation, {'pack_id', 'gates'}, 'independent expectation')
    expected = _object(expect['gates'], set(cases), 'expected gate set')
    gates = {gate['id']: gate for gate in manifest['gates']}
    if expect['pack_id'] != manifest['pack_id'] or set(expected) != set(gates):
        raise PackRefused('pack does not match the independent expected gate set')
    for key, rule in expected.items():
        item = _object(rule, {'version', 'rule_id'}, 'expected gate')
        if type(item['version']) is not int or item['version'] != gates[key]['version']:
            raise PackRefused(f'{key} version does not match the independent gate set')
        _ident(item['rule_id'])
    for gate in gates.values():
        if _run(clean, gate, manifest['contract']):
            raise PackRefused(f"clean pack fails {gate['id']}")
    results = {}
    for planted, workspace in cases.items():
        found = {key: _run(workspace, gate, manifest['contract']) for key, gate in gates.items()}
        active = {k for k, findings in found.items() if findings}
        if active != {planted} or [row['rule_id'] for row in found[planted]] != [expected[planted]['rule_id']]:
            raise PackRefused(f'planted case {planted} did not fail only the expected gate and rule')
        results[planted] = found[planted][0]
    return {'pack_id': manifest['pack_id'], 'gates': sorted(gates), 'local_certification_cases': results}
