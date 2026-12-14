"""Pin and execute an exact reviewed gate plan, independently of model transport.

A plan is built by trusted orchestration from a reviewed gate registry and verified artifact
versions. It is an internal execution input, not a pack manifest format or an editable CLI input.
"""
from __future__ import annotations

import hashlib
import json
import re
import tempfile
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

import psycopg

from . import db, gate_execution, gate_sandbox, gates, pack_manifest
from .hashing import canonical_hash
from .store import ArtifactStore


@dataclass(frozen=True)
class GateSpec:
    gate_id: str
    version: int
    argv: tuple[str, ...]
    tool_version: str
    diagnosis_codes: frozenset[int] = frozenset()
    limits: gate_sandbox.Limits = field(default_factory=gate_sandbox.Limits)
    reviewed_command: str | None = None
    entrypoint: str | None = None
    # Read-only binds beyond the workspace, as (host source, in-sandbox target). A rendered gate's
    # toolchain is too large to travel as plan bytes, so it is mounted and pinned by the tool string.
    mounts: tuple[tuple[str, str], ...] = ()
    # Variables the gate needs inside the sandbox, which starts with an empty environment.
    env: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class GatePlan:
    # Paths are confined to the scratch snapshot; bytes are copied, never host-bound.
    files: tuple[tuple[str, bytes], ...]
    expected: tuple[tuple[str, int], ...]
    specs: tuple[GateSpec, ...]
    manifest_sha256: str | None = None
    # Set only when a plant was injected through gate_plans.PlantOverride, naming the file and the reason.
    # A run with no plant carries None, so the evidence can say which runs were production input.
    plant: str | None = None
    # (logical_name, version_or_plant, content_hash) for every input the gates actually judged. On an
    # overridden file the version is `plant:<sha256>` and the hash is the plant's, so the record never
    # claims the production artifact was judged when it was not.
    sources: tuple[tuple[str, str, str], ...] = ()
    # (logical_name, production_version_id, production_hash, reason) per injected plant: the artifact that
    # would have been judged, kept so neither a plant run can be read as a production one nor the
    # production version be lost from the record.
    overrides: tuple[tuple[str, str, str, str], ...] = ()


PlanForAttempt = Callable[[dict[str, Any]], GatePlan]


def _relative(name: str) -> bool:
    path = PurePosixPath(name)
    return bool(path.parts and name == path.as_posix() and not path.is_absolute()
                and all(re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', part) for part in path.parts))


def _prepare(conn: psycopg.Connection, stage_key: str,
             plan: GatePlan) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    declared = [(spec.gate_id, spec.version) for spec in plan.specs]
    if not declared or len({key for key, _ in declared}) != len(declared) or sorted(declared) != sorted(plan.expected):
        raise gates.GateEvidenceError(f'live gate set mismatch: missing {sorted(set(plan.expected) - set(declared))}; '
            f'unexpected {sorted(set(declared) - set(plan.expected))}')
    if plan.manifest_sha256 is not None and not re.fullmatch(r'[a-f0-9]{64}', plan.manifest_sha256):
        raise gates.GateEvidenceError('invalid pack manifest digest')
    names = [name for name, _ in plan.files]
    if len(names) != len(set(names)) or any(not _relative(n) for n in names):
        raise gates.GateEvidenceError('live gate plan has an unsafe or duplicate input name')
    definitions = []
    for spec in plan.specs:
        definition = db.q1(conn, 'SELECT * FROM gate_def WHERE id=%s AND version=%s AND stage_key=%s',
                           (spec.gate_id, spec.version, stage_key))
        if not definition or not definition['blocking'] or not spec.argv or not spec.argv[0].startswith('/usr/bin/'):
            raise gates.GateEvidenceError(f'{spec.gate_id}: unbound gate or invalid command')
        command = json.dumps(list(spec.argv), separators=(',', ':'))
        if plan.manifest_sha256 is not None:
            if spec.entrypoint is None or spec.reviewed_command is None:
                raise gates.GateEvidenceError(f'{spec.gate_id}: pack command[0] has no bound entrypoint')
            declared_command = json.loads(spec.reviewed_command)
            if declared_command != [spec.entrypoint, *spec.argv[4:]] or spec.argv[:4] != (
                '/usr/bin/python3', '-I', '-B', f'/work/{spec.entrypoint}'
            ):
                raise gates.GateEvidenceError(f'{spec.gate_id}: command[0] does not match the isolated entrypoint')
            command = spec.reviewed_command
        elif spec.entrypoint is not None or spec.reviewed_command is not None:
            raise gates.GateEvidenceError(f'{spec.gate_id}: pack entrypoint has no manifest digest')
        if definition['command'] != command:
            raise gates.GateEvidenceError(f'{spec.gate_id}: command does not match the pinned gate definition')
        if not gates.is_live_tool_version(spec.tool_version) or 0 in spec.diagnosis_codes:
            raise gates.GateEvidenceError(f'{spec.gate_id}: invalid live tool metadata')
        definitions.append(definition)
    receipt: dict[str, Any] = {
        'stage': stage_key,
        'manifest_sha256': plan.manifest_sha256,
        'plant': plan.plant,
        'sources': [{'logical_name': name, 'version': version, 'content_hash': content_hash}
                    for name, version, content_hash in plan.sources],
        'overrides': [{'logical_name': name, 'production_version_id': version_id,
                       'production_content_hash': content_hash, 'reason': reason}
                      for name, version_id, content_hash, reason in plan.overrides],
        'files': sorted((name, hashlib.sha256(content).hexdigest()) for name, content in plan.files),
        'gates': [{'definition': definition, 'argv': spec.argv, 'tool': spec.tool_version,
                   'diagnosis_codes': sorted(spec.diagnosis_codes), 'limits': asdict(spec.limits),
                   'entrypoint': spec.entrypoint,
                   'mounts': [{'source': source, 'target': target} for source, target in spec.mounts],
                   'env': [{'name': name, 'value': value} for name, value in spec.env]}
                  for definition, spec in sorted(zip(definitions, plan.specs, strict=True),
                                                  key=lambda pair: pair[1].gate_id)],
    }
    return definitions, receipt


def _mounted(entrypoint: str | None) -> str | None:
    return None if entrypoint is None else f'/work/{entrypoint}'


def _lock_attempt(conn: psycopg.Connection, attempt_id: str, stage_key: str) -> None:
    row = db.q1(conn, 'SELECT a.id FROM attempt a JOIN stage s ON s.id=a.stage_id '
                      'WHERE a.id=%s AND s.stage_key=%s FOR UPDATE OF a', (attempt_id, stage_key))
    if row is None:
        raise gates.GateEvidenceError('live gate attempt does not belong to the named stage')


def _observed(conn: psycopg.Connection, attempt_id: str, source: str,
              plan: GatePlan, *, complete: bool) -> dict[tuple[str, int], dict[str, Any]]:
    rows = gates.results_for_attempt(conn, attempt_id)
    expected = {(s.gate_id, s.version): s for s in plan.specs}
    found = {}
    for row in rows:
        key = (row['gate_def_id'], row['gate_def_version'])
        if (key in found or key not in expected or row['source_tree_hash'] != source
                or row['tool_version'] != expected[key].tool_version or row['exit_code'] is None
                or row['manifest_sha256'] != plan.manifest_sha256 or row['started_at'] is None
                or row['runtime_argv'] != (list(expected[key].argv) if plan.manifest_sha256 else None)
                or row['resolved_entrypoint'] != _mounted(expected[key].entrypoint)):
            raise gates.GateEvidenceError('attempt carries stale, replayed, duplicate or unexpected gate evidence')
        found[key] = row
    if complete and found.keys() != expected.keys():
        raise gates.GateEvidenceError('attempt does not carry the complete expected live gate set')
    return found


def record(conn: psycopg.Connection, store: ArtifactStore, *, stage_key: str, attempt_id: str,
           source_tree_hash: str, plan: GatePlan,
           after_result: Callable[[], None] | None = None) -> list[dict[str, Any]]:
    """Never rerun or overwrite a completed result; one transaction commits each result and findings."""
    definitions, receipt = _prepare(conn, stage_key, plan)
    identity = canonical_hash(receipt)
    with conn.transaction():
        _lock_attempt(conn, attempt_id, stage_key)
        previous = db.q1(conn, 'SELECT source_tree_hash, plan_hash FROM attempt_gate_plan WHERE attempt_id=%s',
                         (attempt_id,))
        if previous is None:
            if gates.results_for_attempt(conn, attempt_id):
                raise gates.GateEvidenceError('unbound gate evidence cannot be adopted as a live run')
            db.x(conn, 'INSERT INTO attempt_gate_plan VALUES (%s,%s,%s,%s::jsonb)',
                 (attempt_id, source_tree_hash, identity, json.dumps(receipt)))
        elif previous != {'source_tree_hash': source_tree_hash, 'plan_hash': identity}:
            raise gates.GateEvidenceError('attempt live gate plan or source changed after it was pinned')
    with tempfile.TemporaryDirectory(prefix='pipe-live-gates-') as directory:
        workspace = Path(directory)
        for name, data in plan.files:
            target = workspace / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        # Validation on the source pack cannot authorize a path in the new mount. Compare real paths
        # again after copying into the private directory, and before handing anything to the launcher.
        for spec in plan.specs:
            if spec.entrypoint is not None:
                pack_manifest.surface_path(spec.entrypoint, workspace.resolve(strict=True),
                                           f'{spec.gate_id}.command[0] in materialized snapshot')
        for definition, spec in zip(definitions, plan.specs, strict=True):
            with conn.transaction():
                _lock_attempt(conn, attempt_id, stage_key)
                observed = _observed(conn, attempt_id, source_tree_hash, plan, complete=False)
                if (spec.gate_id, spec.version) not in observed:
                    gate_execution.record(conn, store, attempt_id=attempt_id, gate_def=definition,
                                          argv=spec.argv, workspace=workspace, source_tree_hash=source_tree_hash,
                                          tool_version=spec.tool_version, diagnosis_codes=spec.diagnosis_codes,
                                          limits=spec.limits, mounts=spec.mounts, env=spec.env,
                                          manifest_sha256=plan.manifest_sha256,
                                          resolved_entrypoint=_mounted(spec.entrypoint),
                                          runtime_argv=list(spec.argv) if plan.manifest_sha256 else None)
            if after_result is not None:
                after_result()
    return list(_observed(conn, attempt_id, source_tree_hash, plan, complete=True).values())


def assert_pinned_results(conn: psycopg.Connection, attempt_id: str,
                          rows: list[dict[str, Any]]) -> bool:
    """True for an exact live attempt; legacy bundle callers retain their existing expected-set guard."""
    pin = db.q1(conn, 'SELECT * FROM attempt_gate_plan WHERE attempt_id=%s', (attempt_id,))
    if pin is None:
        if any(row.get('manifest_sha256') is not None for row in rows):
            raise gates.GateEvidenceError('pack results have no pinned live plan')
        return False
    receipt = pin['plan_json']
    if canonical_hash(receipt) != pin['plan_hash']:
        raise gates.GateEvidenceError('live gate plan receipt does not match its digest')
    expected = {(g['definition']['id'], g['definition']['version']): g for g in receipt['gates']}
    observed = {(r['gate_def_id'], r['gate_def_version']): r for r in rows if r['attempt_id'] == attempt_id}
    if len(observed) != len(rows) or expected.keys() != observed.keys():
        raise gates.GateEvidenceError('bundle is missing or mixing expected live gate results')
    for key, row in observed.items():
        definition = expected[key]['definition']
        if (row['source_tree_hash'] != pin['source_tree_hash'] or row['tool_version'] != expected[key]['tool']
                or not gates.is_live_tool_version(row['tool_version']) or row['started_at'] is None
                or row['exit_code'] is None or row['manifest_sha256'] != receipt['manifest_sha256']
                or row['runtime_argv'] != (expected[key]['argv'] if receipt['manifest_sha256'] else None)
                or row['resolved_entrypoint'] != _mounted(expected[key]['entrypoint'])
                or any(row[field] != definition[field] for field in ('blocking', 'thresholds_json', 'command'))):
            raise gates.GateEvidenceError('bundle carries stale, replayed or mismatched live gate evidence')
    return True
