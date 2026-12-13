"""Gate results, findings and waivers (plan section 2.6).

The sandboxed gate runner is M3. This module records what a runner reports: raw
output kept in the artifact store, parsed findings with a stable fingerprint, the
gate definition version that ran, exit status and duration. A gate that errors is
recorded as ``error`` and blocks; it is never recorded as a pass.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from . import db
from .hashing import finding_fingerprint
from .ids import stable_id
from .store import ArtifactStore

SEVERITY_RANK = {"blocker": 0, "major": 1, "minor": 2, "info": 3}


class GateEvidenceError(RuntimeError):
    """A gate result that does not carry the run that produced it."""


def record_gate_result(
    conn: psycopg.Connection,
    store: ArtifactStore,
    *,
    attempt_id: str,
    gate_def: dict[str, Any],
    raw_output: str,
    exit_code: int,
    started_at: datetime,
    tool_version: str,
    source_tree_hash: str,
    status: str | None = None,
    findings: Iterable[dict[str, Any]] = (),
    score: float | None = None,
    duration_ms: int = 0,
    bundle_id: str | None = None,
    manifest_sha256: str | None = None,
    resolved_entrypoint: str | None = None,
    runtime_argv: list[str] | None = None,
) -> dict[str, Any]:
    """Record one gate run.

    The run is the evidence: exit code, start time, tool version and the hash of the
    tree the command ran against are required, and the status is derived from the exit
    code rather than taken from the caller (M1 review D-20). ``status`` may only
    downgrade a non-zero exit to ``error`` (a crash, a timeout), never upgrade it.
    """
    if exit_code is None:
        raise GateEvidenceError(f"gate {gate_def['id']}: no exit code; a result without a run is not evidence")
    if not isinstance(started_at, datetime):
        raise GateEvidenceError(f"gate {gate_def['id']}: no start time")
    if not tool_version.strip():
        raise GateEvidenceError(f"gate {gate_def['id']}: no tool version")
    if not source_tree_hash.strip():
        raise GateEvidenceError(f"gate {gate_def['id']}: no source-tree hash; the result is not tied to a tree")
    if exit_code == 0:
        if status not in (None, "pass"):
            raise GateEvidenceError(
                f"gate {gate_def['id']}: exit code 0 cannot be recorded as {status!r}")
        status = "pass"
    else:
        if status not in (None, "fail", "error"):
            raise GateEvidenceError(
                f"gate {gate_def['id']}: exit code {exit_code} cannot be recorded as {status!r}")
        status = status or "fail"
    result_id = stable_id("gate_result", attempt_id, gate_def["id"], gate_def["version"])
    # D-37: a result that already exists for this attempt is evidence. Re-running the gate
    # after a crash compares against it instead of rewriting what a reviewer was shown.
    existing = db.q1(conn, "SELECT * FROM gate_result WHERE id = %s", (result_id,))
    if existing is not None:
        differing = sorted(
            field for field, value in (("status", status), ("exit_code", exit_code),
                                       ("source_tree_hash", source_tree_hash),
                                       ("tool_version", tool_version),
                                       ("manifest_sha256", manifest_sha256),
                                       ("resolved_entrypoint", resolved_entrypoint),
                                       ("runtime_argv", runtime_argv))
            if existing.get(field) != value)
        if differing:
            raise GateEvidenceError(
                f"gate {gate_def['id']}: a result for this attempt is already recorded with a "
                f"different {', '.join(differing)}; a recorded result is evidence and is not rewritten")
        return existing
    _, raw_ref = store.put(raw_output)
    params: tuple[Any, ...] = (result_id, attempt_id, bundle_id, gate_def["id"], gate_def["version"], status,
              raw_ref, score, duration_ms, exit_code, started_at, tool_version, source_tree_hash)
    manifest_column, manifest_parameter = "", ""
    if manifest_sha256 is not None:
        manifest_column = ", manifest_sha256, resolved_entrypoint, runtime_argv"
        manifest_parameter = ", %s, %s, %s"
        params += (manifest_sha256, resolved_entrypoint, Jsonb(runtime_argv) if runtime_argv is not None else None)
    db.x(
        conn,
        f"""
        INSERT INTO gate_result (id, attempt_id, bundle_id, gate_def_id, gate_def_version, status,
                                 raw_output_ref, score, duration_ms, exit_code, started_at,
                                 tool_version, source_tree_hash{manifest_column})
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s{manifest_parameter})
        """,
        params,
    )
    db.x(conn, "DELETE FROM finding WHERE gate_result_id = %s", (result_id,))
    for index, finding in enumerate(findings):
        fingerprint = finding_fingerprint(
            finding.get("rule_id", gate_def["id"]), finding.get("location", ""), finding.get("message", "")
        )
        db.x(
            conn,
            """
            INSERT INTO finding (id, gate_result_id, severity, rule_id, location, message, fingerprint)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (stable_id("finding", result_id, index), result_id, finding.get("severity", "major"),
             finding.get("rule_id", gate_def["id"]), finding.get("location", ""),
             finding.get("message", ""), fingerprint),
        )
    row = db.q1(conn, "SELECT * FROM gate_result WHERE id = %s", (result_id,))
    assert row is not None
    return row


def attach_results_to_bundle(conn: psycopg.Connection, bundle_id: str, attempt_ids: Iterable[str]) -> None:
    db.x(
        conn,
        "UPDATE gate_result SET bundle_id = %s WHERE attempt_id = ANY(%s)",
        (bundle_id, list(attempt_ids)),
    )


def findings_for(conn: psycopg.Connection, gate_result_id: str) -> list[dict[str, Any]]:
    return db.q(
        conn,
        "SELECT * FROM finding WHERE gate_result_id = %s ORDER BY severity, rule_id, location",
        (gate_result_id,),
    )


def results_for_attempt(conn: psycopg.Connection, attempt_id: str) -> list[dict[str, Any]]:
    return db.q(
        conn,
        """
        SELECT g.*, d.name AS gate_name, d.blocking, d.command, d.thresholds_json
          FROM gate_result g JOIN gate_def d ON d.id = g.gate_def_id AND d.version = g.gate_def_version
         WHERE g.attempt_id = %s ORDER BY g.gate_def_id
        """,
        (attempt_id,),
    )


def results_for_bundle(conn: psycopg.Connection, bundle_id: str) -> list[dict[str, Any]]:
    return db.q(
        conn,
        """
        SELECT g.*, d.name AS gate_name, d.blocking, d.command, d.thresholds_json
          FROM gate_result g JOIN gate_def d ON d.id = g.gate_def_id AND d.version = g.gate_def_version
         WHERE g.bundle_id = %s ORDER BY g.gate_def_id
        """,
        (bundle_id,),
    )


def counts(conn: psycopg.Connection, gate_result_id: str) -> dict[str, int]:
    rows = db.q(
        conn,
        "SELECT severity, count(*) AS n FROM finding WHERE gate_result_id = %s GROUP BY severity",
        (gate_result_id,),
    )
    out = {"blocker": 0, "major": 0, "minor": 0, "info": 0}
    for row in rows:
        out[row["severity"]] = row["n"]
    return out


def blocking_failures(conn: psycopg.Connection, attempt_id: str) -> list[dict[str, Any]]:
    return [
        row
        for row in results_for_attempt(conn, attempt_id)
        if row["blocking"] and row["status"] in ("fail", "error")
    ]


def add_waiver(conn: psycopg.Connection, *, project_id: str, fingerprint: str, reason: str,
               approver: str, expires_at: datetime) -> dict[str, Any]:
    if not reason.strip():
        raise ValueError("a waiver needs a written reason")
    waiver_id = stable_id("waiver", project_id, fingerprint)
    db.x(
        conn,
        """
        INSERT INTO waiver (id, project_id, finding_fingerprint, reason, approver, expires_at)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (id) DO UPDATE SET reason = EXCLUDED.reason, approver = EXCLUDED.approver,
            expires_at = EXCLUDED.expires_at
        """,
        (waiver_id, project_id, fingerprint, reason, approver, expires_at),
    )
    row = db.q1(conn, "SELECT * FROM waiver WHERE id = %s", (waiver_id,))
    assert row is not None
    return row


def active_waivers(conn: psycopg.Connection, project_id: str) -> list[dict[str, Any]]:
    return db.q(
        conn,
        "SELECT * FROM waiver WHERE project_id = %s AND expires_at > now() "
        "ORDER BY finding_fingerprint",
        (project_id,),
    )

def evidence_hashes(conn: psycopg.Connection, attempt_id: str) -> set[str]:
    """The distinct source-tree hashes behind one attempt's gate results."""
    rows = db.q(conn, "SELECT DISTINCT source_tree_hash FROM gate_result WHERE attempt_id = %s",
                (attempt_id,))
    return {row["source_tree_hash"] for row in rows}


def stale_evidence(conn: psycopg.Connection, bundle_id: str, expected_tree_hash: str) -> list[dict[str, Any]]:
    """Gate results attached to a bundle that ran against a different tree."""
    return db.q(
        conn,
        "SELECT gate_def_id, source_tree_hash FROM gate_result "
        "WHERE bundle_id = %s AND source_tree_hash <> %s ORDER BY gate_def_id",
        (bundle_id, expected_tree_hash),
    )


REPLAY_TOOL_VERSION = "stub-gate-replay/1 (M1 stub agents: no command ran)"

# What a live gate row's tool version looks like. scripts/m1_gates.py records the first line of
# the tool's own version probe, which is a single-token tool name followed by a dotted version
# ("pytest 9.2.0", "python 3.10.12", "ruff 0.17.6", "mypy 2.4.1 (compiled: yes)"). One token,
# so a description like "stub replay 1.0" is not a tool version; the replay marker, the 0004
# backfill marker and a marker one character off the replay do not match either. A future tool
# whose name contains a space reads as unknown, which is the safe direction and is visible in the
# header rather than silent.
LIVE_TOOL_VERSION = re.compile(r"^[A-Za-z][\w.+-]* \d+(\.\d+)+")


def is_live_tool_version(tool_version: str | None) -> bool:
    """Whether this tool version is one the gate battery writes when a command ran."""
    if not tool_version or tool_version == REPLAY_TOOL_VERSION:
        return False
    return LIVE_TOOL_VERSION.match(tool_version) is not None


def live_validation_state(rows: Sequence[Mapping[str, Any]]) -> tuple[str, list[str]]:
    """What a set of gate rows can support as a live-validation claim, and why not.

    The states, strongest first:

    ``none``
        no rows at all.
    ``replay``
        every row is a stub replay, so no command ran.
    ``partial``
        some rows are stub replays, so the bundle cannot be validated as a whole.
    ``unknown``
        no replays, but at least one row carries a tool version the battery does not write, or
        lacks the exit code or start time a run records. Nothing in this state is counted as
        validated, which is the difference between an unrecognised row and a live one.
    ``live``
        every row is a recognised live run: a probe-shaped tool version, an exit code and a
        start time.
    """
    if not rows:
        return "none", ["no gate rows"]
    replay = [row for row in rows if row["tool_version"] == REPLAY_TOOL_VERSION]
    if len(replay) == len(rows):
        return "replay", [f"every one of the {len(rows)} gate rows is a stub replay"]
    reasons: list[str] = []
    if replay:
        reasons.append(f"{len(replay)} of {len(rows)} gate rows are stub replays")
    unrecognised = sorted({str(row["tool_version"]) for row in rows
                           if row["tool_version"] != REPLAY_TOOL_VERSION
                           and not is_live_tool_version(row["tool_version"])})
    if unrecognised:
        reasons.append("unrecognised tool version " + ", ".join(repr(value) for value in unrecognised))
    incomplete = sorted(row["gate_def_id"] for row in rows
                        if row["tool_version"] != REPLAY_TOOL_VERSION
                        and is_live_tool_version(row["tool_version"])
                        and (row.get("exit_code") is None or row.get("started_at") is None))
    if incomplete:
        reasons.append("no exit code or start time on " + ", ".join(incomplete[:4])
                       + (" and others" if len(incomplete) > 4 else ""))
    if replay:
        return "partial", reasons
    if unrecognised or incomplete:
        return "unknown", reasons
    return "live", [f"{len(rows)} gate rows, each a live run with an exit code and a start time"]


def replay_only(conn: psycopg.Connection, bundle_id: str) -> list[dict[str, Any]]:
    """Gate results on this bundle whose evidence is a replay: no command ran.

    A replay row carries the stub tool version, so the row itself says the gate was
    simulated. It can be evidence that the pipeline reached the gate; it cannot be
    evidence that a command passed on this tree.
    """
    return db.q(
        conn,
        "SELECT gate_def_id, tool_version, source_tree_hash FROM gate_result "
        "WHERE bundle_id = %s AND tool_version = %s ORDER BY gate_def_id",
        (bundle_id, REPLAY_TOOL_VERSION),
    )


def assert_live_validation(conn: psycopg.Connection, bundle_id: str,
                           expected_tree_hash: str) -> str:
    """Refuse a live-validation claim this bundle's evidence cannot support.

    Two ways to fail, and the second is the one that matters: the evidence may name
    another tree, or it may name this tree and still be a replay, because a stub gate
    records the tree it was replayed for. A matching tree hash is not a live run, so a
    tree match alone never licenses the claim.
    """
    rows = db.q(conn, "SELECT gate_def_id, tool_version, source_tree_hash FROM gate_result "
                      "WHERE bundle_id = %s ORDER BY gate_def_id", (bundle_id,))
    if not rows:
        raise GateEvidenceError(f"bundle {bundle_id} carries no gate results; nothing to validate")
    stale = stale_evidence(conn, bundle_id, expected_tree_hash)
    if stale:
        raise GateEvidenceError(
            f"evidence is from tree {sorted({row['source_tree_hash'] for row in stale})} but the "
            f"claim is for tree {expected_tree_hash} (stale gates: "
            f"{', '.join(row['gate_def_id'] for row in stale)})")
    replay = replay_only(conn, bundle_id)
    if replay:
        raise GateEvidenceError(
            f"replay-only evidence: {len(replay)} of {len(rows)} gate results are stubs "
            f"({REPLAY_TOOL_VERSION}), so no command ran; this bundle cannot claim live "
            f"validation on tree {expected_tree_hash} even though its rows name that tree "
            f"(replayed gates: {', '.join(row['gate_def_id'] for row in replay[:4])}"
            f"{', ...' if len(replay) > 4 else ''})")
    return expected_tree_hash


def round_finding_diff(conn: psycopg.Connection, *, previous_attempt_id: str,
                       current_attempt_id: str, project_id: str) -> dict[str, list[str]]:
    """Compare stored findings for two attempts of the same project stage."""
    rows = db.q(conn, 'SELECT a.id, a.stage_id, s.project_id FROM attempt a '
                      'JOIN stage s ON s.id=a.stage_id WHERE a.id = ANY(%s::uuid[])',
                ([previous_attempt_id, current_attempt_id],))
    if (len(rows) != 2 or {r['project_id'] for r in rows} != {project_id}
            or len({r['stage_id'] for r in rows}) != 1):
        raise GateEvidenceError('finding comparison requires two attempts of the same project stage')

    def fingerprints(attempt: str) -> set[str]:
        return {row['fingerprint'] for row in db.q(
            conn, 'SELECT f.fingerprint FROM finding f JOIN gate_result g ON g.id=f.gate_result_id '
                  'WHERE g.attempt_id=%s', (attempt,))}

    before, after = fingerprints(previous_attempt_id), fingerprints(current_attempt_id)
    unchanged = before & after
    waived = {row['finding_fingerprint'] for row in active_waivers(conn, project_id)}
    return {'added': sorted(after - before), 'removed': sorted(before - after), 'unchanged': sorted(unchanged),
            'unchanged_waived': sorted(unchanged & waived)}
