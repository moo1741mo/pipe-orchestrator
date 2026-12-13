"""Strict, non-executing reader for the version-1 reviewer-defined pack interface."""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any


class PackRefused(ValueError):
    """A manifest or its bound inputs do not match the pack interface."""


@dataclass(frozen=True)
class Manifest:
    canonical: bytes
    sha256: str

    @property
    def data(self) -> dict[str, Any]:
        payload: dict[str, Any] = json.loads(self.canonical)
        return payload


def _pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
    value = {}
    for key, item in items:
        if key in value:
            raise PackRefused(f'duplicate manifest field {key!r}')
        value[key] = item
    return value


def _shape(data: Any, fields: set[str], name: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise PackRefused(f'{name} must be an object')
    if data.keys() != fields:
        raise PackRefused(f'{name}: missing {sorted(fields - data.keys())}, unknown {sorted(data.keys() - fields)}')
    return data


def _strings(value: Any, field: str) -> list[str]:
    if not isinstance(value, list) or any(not isinstance(item, str) or not item.strip() for item in value):
        raise PackRefused(f'{field} must be a list of nonempty strings')
    return value


def _version(value: Any, field: str) -> None:
    if type(value) is not int or value != 1:
        raise PackRefused(f'{field} must be integer 1')


def surface_path(name: str, root: Path, field: str) -> Path:
    relative = PurePosixPath(name)
    if ('\\' in name or relative.is_absolute() or name != relative.as_posix()
            or any(part == '..' for part in relative.parts) or '\x00' in name):
        raise PackRefused(f'{field} must name a path inside the pack surface: {name!r}')
    try:
        resolved = (root / relative).resolve(strict=True)
    except (OSError, RuntimeError, ValueError) as exc:
        raise PackRefused(f'{field}: pack path {name!r} is unavailable') from exc
    if not resolved.is_file() or not resolved.is_relative_to(root):
        raise PackRefused(f'{field} must name a file inside the pack surface: {name!r}')
    if resolved.suffix != '.py':
        raise PackRefused(f'{field} must resolve to a .py file inside the pack surface: {name!r}')
    return resolved


_ID = re.compile(r'[a-z][a-z0-9-]*')
_CORE = r'(?:0|[1-9][0-9]*)'
_PRERELEASE_ID = rf'(?:{_CORE}|[0-9A-Za-z-]*[A-Za-z-][0-9A-Za-z-]*)'
_SEMVER = re.compile(rf'{_CORE}\.{_CORE}\.{_CORE}(?:-{_PRERELEASE_ID}(?:\.{_PRERELEASE_ID})*)?'
                     r'(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?')


def load(file: Path, *, stages: Collection[str], present_packs: Collection[str]) -> Manifest:
    try:
        raw = json.loads(file.read_bytes().decode('utf-8'), object_pairs_hook=_pairs)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PackRefused('manifest is unreadable JSON') from exc
    doc = _shape(raw, {'manifest_version', 'pack', 'provides', 'requires', 'gates', 'contract'}, 'manifest')
    _version(doc['manifest_version'], 'manifest_version')
    pack = _shape(doc['pack'], {'id', 'version', 'kind'}, 'pack')
    if not isinstance(pack['id'], str) or not _ID.fullmatch(pack['id']):
        raise PackRefused('pack.id must be stable and lower-case')
    if not isinstance(pack['version'], str) or not _SEMVER.fullmatch(pack['version']):
        raise PackRefused('pack.version must be semver')
    if pack['kind'] not in ('pack', 'tool'):
        raise PackRefused('pack.kind must be pack or tool')
    provides = _shape(doc['provides'], {'stages', 'templates'}, 'provides')
    for stage in _strings(provides['stages'], 'provides.stages'):
        if stage not in stages:
            raise PackRefused(f'provides.stages: unknown stage {stage!r}')
    _strings(provides['templates'], 'provides.templates')
    requires = _shape(doc['requires'], {'packs', 'tools'}, 'requires')
    for pack_id in _strings(requires['packs'], 'requires.packs'):
        if pack_id not in present_packs:
            raise PackRefused(f'requires.packs: required pack {pack_id!r} is not present')
    _strings(requires['tools'], 'requires.tools')
    root = file.parent.resolve(strict=True)
    if not isinstance(doc['gates'], list) or not doc['gates']:
        raise PackRefused('gates must be a nonempty list')
    seen = set()
    for index, raw_gate in enumerate(doc['gates']):
        label = f'gates[{index}]'
        gate = _shape(raw_gate, {'id', 'version', 'stage', 'command', 'parser', 'blocking'}, label)
        gate_id = gate['id']
        if not isinstance(gate_id, str) or not gate_id.strip() or gate_id in seen:
            raise PackRefused(f'{label}.id must be a unique nonempty id')
        seen.add(gate_id)
        if type(gate['version']) is not int or gate['version'] < 1:
            raise PackRefused(f'{label}.version must be a positive integer')
        if not isinstance(gate['stage'], str) or gate['stage'] not in stages:
            raise PackRefused(f'{label}.stage: unknown stage {gate["stage"]!r}')
        command = gate['command']
        if (not isinstance(command, list) or not command or not command[0]
                or any(not isinstance(arg, str) or '\x00' in arg for arg in command)):
            raise PackRefused(f'{label}.command must be a nonempty argv list of strings')
        surface_path(command[0], root, f'{label}.command[0]')
        if gate['parser'] not in ('sarif', 'junit', 'json'):
            raise PackRefused(f'{label}.parser must be sarif, junit or json')
        if gate['blocking'] is not True:
            raise PackRefused(f'{label}.blocking must be true')
    contract = _shape(doc['contract'], {'contract_version', 'export', 'hooks'}, 'contract')
    _version(contract['contract_version'], 'contract.contract_version')
    if not isinstance(contract['export'], str):
        raise PackRefused('contract.export must be a path')
    surface_path(contract['export'], root, 'contract.export')
    hooks = _strings(contract['hooks'], 'contract.hooks')
    if len(hooks) != len(set(hooks)):
        raise PackRefused('contract.hooks contains a duplicate')
    producers = {'client_codegen', 'server_stub'}
    known = producers | {'drift_check'}
    if unknown := sorted(set(hooks) - known):
        raise PackRefused(f'contract.hooks: unknown hook {unknown[0]!r}')
    if 'drift_check' not in hooks:
        raise PackRefused("contract.hooks: missing required hook 'drift_check'")
    if pack['kind'] == 'pack' and not producers.intersection(hooks):
        raise PackRefused("contract.hooks: missing required producer hook 'client_codegen' or 'server_stub'")
    if pack['kind'] == 'tool' and (declared := sorted(producers.intersection(hooks))):
        raise PackRefused(f'contract.hooks: tool must not declare producer hook {declared[0]!r}')
    if not contract['export'].endswith('.py'):
        raise PackRefused('contract.export must name a Python module')
    canonical = (json.dumps(doc, sort_keys=True, separators=(',', ':'), ensure_ascii=False) + '\n').encode('utf-8')
    return Manifest(canonical, hashlib.sha256(canonical).hexdigest())
