"""Repair brief generator (plan section 4.5 and Appendix A.3).

On FAIL the orchestrator rejects the bundle's versions and hands the author a brief
with the previous artifact version, the defect list and the six constraints. The
brief is a file and is also stored, so it can be shown to the reviewer later.
"""
from __future__ import annotations

from typing import Any

import psycopg

from . import artifacts, bundles, db, paths, protected
from .store import ArtifactStore

CONSTRAINTS = [
    "Fix only the listed defects. No unrelated refactors.",
    "Never touch protected paths ({protected_paths}). Doing so fails the attempt.",
    "For a behavioral bug, write the failing test first, then the fix.",
    "Add no dependency without listing it with a justification.",
    "Run all gates before resubmitting.",
    "Return a change log for every defect id.",
]


def _rejected_versions(conn: psycopg.Connection, stage: dict[str, Any]) -> list[dict[str, Any]]:
    """The versions the reviewer rejected: the current bundle's set."""
    current = bundles.current_bundle(conn, stage["id"])
    if current is None:
        return []
    return artifacts.describe(conn, current["version_ids"])


def build_repair_brief(
    conn: psycopg.Connection,
    store: ArtifactStore,
    stage: dict[str, Any],
    *,
    protected_paths: list[str] | None = None,
    checklist_gaps: list[str] | None = None,
) -> dict[str, Any]:
    """Brief for the next author attempt.

    Two sources: a failing review (outer loop) or failing gate results (inner loop).
    Both are recorded in the same shape, so the author prompt does not change.
    """
    review = db.q1(
        conn,
        "SELECT * FROM review WHERE stage_id = %s AND verdict <> 'pass' "
        "ORDER BY created_at DESC LIMIT 1",
        (stage["id"],),
    )
    defects: list[dict[str, Any]] = []
    if review is not None:
        defects = db.q(
            conn,
            "SELECT local_id AS id, severity, location, description, required_fix FROM defect "
            "WHERE review_id = %s AND state <> 'verified' ORDER BY local_id",
            (review["id"],),
        )
    attempt = db.q1(
        conn,
        "SELECT * FROM attempt WHERE stage_id = %s AND outer_round = %s AND kind <> 'critic' "
        "ORDER BY inner_index DESC, started_at DESC LIMIT 1",
        (stage["id"], stage["outer_round"]),
    )
    gate_findings: list[dict[str, Any]] = []
    if attempt is not None:
        gate_findings = db.q(
            conn,
            """
            SELECT f.severity, f.rule_id, f.location, f.message, f.fingerprint, g.gate_def_id
              FROM finding f JOIN gate_result g ON g.id = f.gate_result_id
             WHERE g.attempt_id = %s AND g.status IN ('fail', 'error')
             ORDER BY g.gate_def_id, f.fingerprint
            """,
            (attempt["id"],),
        )
    gaps = list(checklist_gaps or [])
    if not defects and not gate_findings and not gaps:
        raise ValueError(f"{stage['stage_key']}: nothing to repair (no failing review and no failing gate)")

    versions = _rejected_versions(conn, stage)
    # D-43: the brief listed eight hard-coded patterns while the check enforces about
    # sixty. The author read one list and was failed by another, so the brief now carries
    # the list the check actually uses, for this project's packs.
    if protected_paths is None:
        project = db.q1(conn, "SELECT * FROM project WHERE id = %s", (stage["project_id"],))
        protected_paths = protected.protected_paths_for(conn, project) if project else []
    patterns = list(protected_paths)
    lines = [
        "ROLE",
        "You are repairing a rejected submission. Fix only what is listed.",
        "",
        "INPUTS",
        "previous artifact versions:",
    ]
    for version in versions:
        lines.append(f"- {version['logical_name']} v{version['version_no']} ({version['content_hash'][:12]})")
    lines.append("")
    # D-43: 4.5 says the brief carries the previous version, not only its name. An author
    # that has to guess what it wrote is repairing from memory.
    for version in versions:
        lines.append(f"--- previous content: {version['logical_name']} v{version['version_no']} ---")
        lines.append(store.get(version["storage_ref"]).rstrip("\n"))
        lines.append(f"--- end {version['logical_name']} v{version['version_no']} ---")
        lines.append("")
    lines.append("defect list:")
    if defects:
        for defect in defects:
            lines.append(
                f"- {defect['id']} | {defect['severity']} | {defect['location']} | "
                f"{defect['description']} | required fix: {defect['required_fix']}"
            )
    else:
        lines.append("- <none from a reviewer: this repair round answers gate findings>")
    lines.append("")
    lines.append("gate findings with fingerprints:")
    for finding in gate_findings:
        lines.append(
            f"- {finding['gate_def_id']} | {finding['severity']} | {finding['location']} | "
            f"{finding['message']} | fp:{finding['fingerprint']}"
        )
    if not gate_findings:
        lines.append("- <none>")
    if gaps:
        lines.append("checklist items this submission did not answer, each needing status, cited "
                     "evidence and a reason:")
        for gap in gaps:
            lines.append(f"- {gap}")
    lines.append("")
    lines.append("RULES")
    for index, rule in enumerate(CONSTRAINTS, start=1):
        lines.append(f"{index}. " + rule.format(protected_paths=", ".join(patterns)))
    lines.append("")
    lines.append("OUTPUT (JSON only)")
    lines.append("{ files: [{path, content}],")
    lines.append("  change_log: [{id, status: fixed|cannot_fix|disagree, change, verification, reason}] }")

    text = "\n".join(lines) + "\n"
    _, text_ref = store.put(text)
    directory = paths.briefs_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{stage['stage_key']}-r{stage['outer_round']}-brief.md"
    path.write_text(text, encoding="utf-8")
    return {
        "path": str(path),
        "text_ref": text_ref,
        "review_id": review["id"] if review else None,
        "defect_ids": [d["id"] for d in defects] or [f["fingerprint"] for f in gate_findings],
        "text": text,
    }
