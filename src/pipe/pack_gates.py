"""Bind a reviewed pack to the real stage gate dispatcher without interpreting its arguments."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path

import psycopg

from . import db, gate_sandbox, live_gates, pack_manifest, paths

_CONTRACT_DRIVE = b'''import importlib.util
import json
import sys
from pathlib import Path

export, *declared = sys.argv[1:]
root = Path('/work')
spec = importlib.util.spec_from_file_location('_pipe_pack_export', root / export)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
hooks = getattr(module, 'HOOKS', None)
if not isinstance(hooks, dict):
    raise ValueError('contract.export HOOKS must be a dict')
for name in declared:
    if name not in hooks:
        raise ValueError(f'contract.export HOOKS: missing required hook {name}')
for name, hook in hooks.items():
    if name not in declared or not callable(hook):
        raise ValueError(f'contract.export HOOKS: invalid entry {name}')
not_called = sorted(name for name, value in vars(module).items()
                    if not name.startswith('_') and callable(value) and value not in hooks.values())
print(json.dumps({'declared': declared, 'not_called': not_called}))
'''


def _python(path: str, *args: str) -> tuple[str, ...]:
    return ('/usr/bin/python3', '-I', '-B', f'/work/{path}', *args)


def bind(conn: psycopg.Connection, manifest: pack_manifest.Manifest, root: Path, *, stage_key: str,
         expected: Mapping[str, int], inputs: Mapping[str, bytes],
         tool_version: str) -> live_gates.GatePlan:
    """Read only approved named files; runtime and exit policy come from the runner, never the pack."""
    doc = manifest.data
    stage_gates = [g for g in doc['gates'] if g['stage'] == stage_key]
    versioned = {g['id']: g['version'] for g in stage_gates}
    if versioned != dict(expected):
        missing = sorted(expected.keys() - versioned.keys())
        extra = sorted(versioned.keys() - expected.keys())
        changed = sorted(k for k in versioned.keys() & expected.keys() if versioned[k] != expected[k])
        raise pack_manifest.PackRefused(f'gates: missing {missing}, unexpected {extra}, version mismatch {changed}')
    specs = []
    files = dict(inputs)
    root = root.resolve(strict=True)
    protected = {doc['contract']['export'], *(g['command'][0] for g in stage_gates)}
    if protected.intersection(files):
        raise pack_manifest.PackRefused('inputs cannot replace a protected pack entrypoint or export')
    for name in protected:
        files[name] = pack_manifest.surface_path(name, root, 'pack entrypoint').read_bytes()
    for gate in stage_gates:
        gate_id, version = gate['id'], gate['version']
        row = db.q1(conn, 'SELECT * FROM gate_def WHERE id=%s AND version=%s AND stage_key=%s',
                    (gate_id, version, stage_key))
        reviewed_command = json.dumps(gate['command'], separators=(',', ':'))
        if (row is None or row['parser'] != gate['parser'] or row['command'] != reviewed_command
                or not row['blocking'] or row['pack_id'] != doc['pack']['id']):
            raise pack_manifest.PackRefused(f'gates: {gate_id} v{version} disagrees with registered gate_def')
        specs.append(live_gates.GateSpec(gate_id, version, _python(*gate['command']), tool_version,
                                       frozenset({1}), reviewed_command=reviewed_command,
                                      entrypoint=gate['command'][0]))
    return live_gates.GatePlan(tuple(sorted(files.items())), tuple(sorted(expected.items())), tuple(specs),
                               manifest_sha256=manifest.sha256)


def check_contract(manifest: pack_manifest.Manifest, snapshot: Path) -> dict[str, list[str]]:
    """Import only in the existing sandbox; add the trusted drive in a separate scratch snapshot."""
    import tempfile

    contract = manifest.data['contract']
    name = contract['export']
    entrypoint = pack_manifest.surface_path(name, snapshot.resolve(strict=True), 'contract.export')
    with tempfile.TemporaryDirectory(prefix='pipe-pack-contract-') as directory:
        workspace = Path(directory)
        export = workspace / name
        export.parent.mkdir(parents=True, exist_ok=True)
        export.write_bytes(entrypoint.read_bytes())
        (workspace / '_pipe_contract_drive.py').write_bytes(_CONTRACT_DRIVE)
        contract_argv = _python('_pipe_contract_drive.py', name, *contract['hooks'])
        result = gate_sandbox.run(contract_argv, workspace)
        if result.exit_code != 0 or result.timed_out:
            raise pack_manifest.PackRefused(f'contract.export refused: {result.stderr}')
        summary: dict[str, list[str]] = json.loads(result.stdout)
        if summary.keys() != {'declared', 'not_called'} or summary['declared'] != contract['hooks']:
            raise pack_manifest.PackRefused('contract.export did not emit the declared hook result')
        called = []
        for hook in contract['hooks']:
            output = gate_sandbox.run(_python(name, hook), workspace)
            if output.exit_code != 0 or output.timed_out:
                raise pack_manifest.PackRefused(f'contract.hooks: {hook} failed: {output.stderr}')
            called.append(hook)
    return {'called': called, 'not_called': summary['not_called']}


def sarif_evidence_mode(gate_parsers: Mapping[str, str], native_producers: set[str]) -> str:
    """A signed SARIF definition requires its own actual producer, not a converter or fixture."""
    required = {gate_id for gate_id, parser in gate_parsers.items() if parser == 'sarif'}
    if missing := sorted(required - native_producers):
        raise pack_manifest.PackRefused(f'SARIF native producer evidence required for {", ".join(missing)}')
    return 'native producer' if required else 'fixture-only'


def catalog_parser_receipt() -> dict[str, str]:
    """Bind the fixture-only status to the actual versioned catalog bytes."""
    source = paths.fixtures_dir() / 'catalog.json'
    catalog = source.read_bytes()
    commands = {f"{g['id']}@{g['version']}": g.get('parser', 'json') for g in json.loads(catalog)['gates']}
    return {'catalog_sha256': hashlib.sha256(catalog).hexdigest(),
            'SARIF': sarif_evidence_mode(commands, set())}


def scope_receipt(conn: psycopg.Connection) -> dict[str, object]:
    """Derive the excluded ordinary-stage scope from the signed catalog and its actual registry rows."""
    catalog = json.loads((paths.fixtures_dir() / 'catalog.json').read_bytes())
    by_stage: dict[str, list[dict[str, object]]] = {}
    for gate in catalog['gates']:
        row = db.q1(conn, 'SELECT command FROM gate_def WHERE id=%s AND version=%s AND stage_key=%s',
                    (gate['id'], gate['version'], gate['stage_key']))
        placeholder = f"pipe-gate {gate['id']} --stage {gate['stage_key']}"
        # A gate is implemented when the catalogue declares a command and the row carries exactly it;
        # it is a placeholder when neither declares one. Anything else is a label that drifted from the
        # fact, in either direction, and is refused rather than counted.
        declared = gate.get('command')
        expected = json.dumps(list(declared), separators=(',', ':')) if declared else placeholder
        if row is None or row['command'] != expected:
            state = 'implemented' if declared else 'placeholder'
            raise pack_manifest.PackRefused(
                f"scope changed: {gate['id']} is declared {state} but its gate_def row is not {expected!r}")
        by_stage.setdefault(gate['stage_key'], []).append(
            {'id': gate['id'], 'version': gate['version'], 'command': row['command'],
             'implemented': bool(declared), 'placeholder': not declared})
    count = sum(map(len, by_stage.values()))
    implemented = sum(1 for gates_ in by_stage.values() for gate_ in gates_ if gate_['implemented'])
    requirements = len(by_stage.get('requirements', []))
    return {'scope': (f'M3 proves the mechanism on an in-house toy pack in a disposable database with no '
                      f'provider. Of the shipped catalog\'s {count} stage gate definitions, {implemented} '
                      f'carry a real producer and {count - implemented} remain placeholders, including '
                      f'{requirements} ordinary requirements definitions of which '
                      f'{sum(1 for g_ in by_stage.get("requirements", []) if not g_["implemented"])} are '
                      f'placeholders. No ordinary project can be certified on the strength of this record.'),
            'gate_definition_count': count, 'implemented_count': implemented,
            'excluded_placeholder_count': count - implemented, 'excluded_requirements_count': requirements,
            'implemented_gate_ids': sorted(str(g_['id']) for gates_ in by_stage.values()
                                           for g_ in gates_ if g_['implemented']),
            'placeholders_by_stage': by_stage}
