"""Build a live gate plan for an ordinary stage from the catalogue's declared commands.

A gate is implemented when the catalogue declares its command. This module turns those declarations
into the plan the live dispatcher executes: the producer files named by a `/work/...` argument are
read from the repository and hashed into the plan receipt, the stage's artifacts are added as inputs,
and the expected set is exactly the declared gates so a missing or extra result cannot pass as
complete. Gates still carrying the placeholder are not declared and are not run.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from . import live_gates, paths


def declared_gates(stage_key: str) -> list[dict[str, Any]]:
    """The catalogue's implemented gates for a stage, in catalogue order."""
    catalog = json.loads((paths.fixtures_dir() / 'catalog.json').read_text(encoding='utf-8'))
    return [gate for gate in catalog['gates']
            if gate['stage_key'] == stage_key and gate.get('command')]


def plan_for_stage(stage_key: str, artifacts: Mapping[str, bytes], *,
                   tool_version: str) -> live_gates.GatePlan:
    """A pinned plan over the declared gates and the exact artifact bytes they judge."""
    files: dict[str, bytes] = {}
    specs: list[live_gates.GateSpec] = []
    for name, data in artifacts.items():
        files[name] = data
    for gate in declared_gates(stage_key):
        argv = tuple(gate['command'])
        if not argv or not argv[0].startswith('/usr/bin/'):
            raise ValueError(f'{gate["id"]}: declared command must start with a preinstalled /usr/bin tool')
        for argument in argv:
            if not argument.startswith('/work/'):
                continue
            relative = argument[len('/work/'):]
            if relative in files:
                continue  # an artifact of the stage, already supplied
            source = paths.ROOT / relative
            if source.is_dir():
                # A declared directory input is copied whole, so a gate that judges a tree of files (the
                # design screens, say) can name the directory once instead of listing every file and going
                # stale when one is added. Each file is still hashed into the plan receipt individually.
                entries = sorted(child for child in source.rglob('*') if child.is_file())
                if not entries:
                    raise ValueError(f'{gate["id"]}: {relative} is a directory with no files in it')
                for child in entries:
                    files[str(child.relative_to(paths.ROOT))] = child.read_bytes()
                continue
            if not source.is_file():
                raise ValueError(f'{gate["id"]}: {relative} is neither a repository file nor a '
                                 f'supplied artifact, so the gate could not read its input')
            files[relative] = source.read_bytes()
        specs.append(live_gates.GateSpec(gate['id'], gate['version'], argv, tool_version))
    if not specs:
        raise ValueError(f'{stage_key}: no gate in the catalogue declares a command')
    expected = tuple((spec.gate_id, spec.version) for spec in specs)
    return live_gates.GatePlan(files=tuple(sorted(files.items())), expected=expected, specs=tuple(specs))
