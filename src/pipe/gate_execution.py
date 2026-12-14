"""Connect an isolated tool run to the existing immutable gate result writer."""
from __future__ import annotations

import time
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psycopg

from . import gate_parsers, gate_sandbox, gates
from .store import ArtifactStore


def record(conn: psycopg.Connection, store: ArtifactStore, *, attempt_id: str, gate_def: dict[str, Any],
           argv: Sequence[str], workspace: Path, source_tree_hash: str, tool_version: str,
           diagnosis_codes: frozenset[int] = frozenset(),
           limits: gate_sandbox.Limits = gate_sandbox.Limits(),
           mounts: Sequence[tuple[str, str]] = (),
           env: Sequence[tuple[str, str]] = (),
           manifest_sha256: str | None = None, resolved_entrypoint: str | None = None,
           runtime_argv: list[str] | None = None) -> dict[str, Any]:
    """Only a declared diagnostic exit code may produce `fail`; crashes and parser errors block."""
    start = datetime.now(timezone.utc)
    clock = time.monotonic()
    findings: list[dict[str, str]] = []
    try:
        result = gate_sandbox.run(argv, workspace, limits=limits, mounts=mounts, env=env)
    except gate_sandbox.SandboxUnavailable as exc:
        status, code, raw = 'error', 125, f'native exit: unavailable (not launched)\nstderr:\n{exc}'
    else:
        native = result.exit_code
        raw = (f'native exit: {native}; wall timeout: {result.timed_out}\nstdout:\n{result.stdout}'
               f'\nstderr:\n{result.stderr}')
        code = native
        if result.timed_out or native < 0 or (native != 0 and native not in diagnosis_codes):
            status, code = 'error', native or 124
        else:
            try:
                parsed = gate_parsers.parse_report(gate_def['parser'], result.stdout)
                findings = parsed.findings
            except gate_parsers.ParseError as exc:
                status, code = 'error', native or 65
                raw += f'\nParse error: {exc}'
            else:
                if parsed.executed is not None:
                    raw += (f'\nJUnit execution: {parsed.executed} executed, '
                            f'{parsed.skipped} skipped, {parsed.xfail} xfail')
                if parsed.skipped:
                    status, code = 'error', native or 65
                    raw += '\nGate refused: skipped test cases are not proof of execution'
                elif findings:
                    status, code = 'fail', native or 1
                elif native:
                    status = 'error'  # A diagnostic exit without diagnostic evidence is not a valid tool failure.
                else:
                    status = 'pass'
    return gates.record_gate_result(conn, store, attempt_id=attempt_id, gate_def=gate_def,
                                    raw_output=raw, exit_code=code, started_at=start,
                                    tool_version=tool_version, source_tree_hash=source_tree_hash,
                                    status=status, findings=findings, manifest_sha256=manifest_sha256,
                                    resolved_entrypoint=resolved_entrypoint, runtime_argv=runtime_argv,
                                    duration_ms=int((time.monotonic() - clock) * 1000))
