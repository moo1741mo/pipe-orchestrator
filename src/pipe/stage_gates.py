"""Build a live gate plan for an ordinary stage from the catalogue's declared commands.

A gate is implemented when the catalogue declares its command. This module turns those declarations
into the plan the live dispatcher executes: the producer files named by a `/work/...` argument are
read from the repository and hashed into the plan receipt, the stage's artifacts are added as inputs,
and the expected set is exactly the declared gates so a missing or extra result cannot pass as
complete. Gates still carrying the placeholder are not declared and are not run.
"""
from __future__ import annotations

import dataclasses
import json
from collections.abc import Mapping
from typing import Any

from . import gate_sandbox, live_gates, paths, toolchain


def declared_gates(stage_key: str) -> list[dict[str, Any]]:
    """The catalogue's implemented gates for a stage, in catalogue order."""
    catalog = json.loads((paths.fixtures_dir() / 'catalog.json').read_text(encoding='utf-8'))
    return [gate for gate in catalog['gates']
            if gate['stage_key'] == stage_key and gate.get('command')]


def _declared_runtime(gate: dict[str, Any],
                      tool_version: str) -> tuple[gate_sandbox.Limits, tuple[tuple[str, str], ...], str,
                                                  tuple[tuple[str, str], ...]]:
    """The limits, mounts and tool string a catalogue entry declares for its own gate.

    A rendered gate declares a toolchain, and then its tool string is read from the installed tree rather
    than passed in: the versions and the lock hash belong to the gate that needed the engine, and a plan
    built for a stage whose other gates are pure Python still has to name them per gate. Limits are
    declared by the entry rather than defaulted, because the sandbox defaults cannot host a browser.
    """
    declared = gate.get('limits') or {}
    known = {field.name for field in dataclasses.fields(gate_sandbox.Limits)}
    unknown = sorted(set(declared) - known)
    if unknown:
        raise ValueError(f'{gate["id"]}: limits name {unknown} which the sandbox does not implement')
    limits = gate_sandbox.Limits(**declared) if declared else gate_sandbox.Limits()
    if not gate.get('toolchain'):
        return limits, (), tool_version, ()
    return limits, toolchain.mounts(), toolchain.describe(), toolchain.env()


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
        spec_limits, spec_mounts, spec_tool_version, spec_env = _declared_runtime(gate, tool_version)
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
        specs.append(live_gates.GateSpec(gate['id'], gate['version'], argv, spec_tool_version,
                                         limits=spec_limits, mounts=spec_mounts, env=spec_env))
    if not specs:
        raise ValueError(f'{stage_key}: no gate in the catalogue declares a command')
    expected = tuple((spec.gate_id, spec.version) for spec in specs)
    return live_gates.GatePlan(files=tuple(sorted(files.items())), expected=expected, specs=tuple(specs))
