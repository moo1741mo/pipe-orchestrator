"""The M2 gate rows whose behaviour already exists, wrapped rather than rebuilt.

A gate row is not a transcription of a green test. It carries the numbers the gate is about, the
records it rests on, and the list of what it could not count, and it goes red when the thing it
watches for happens rather than when the harness breaks.

M2-QUOTA is the first of these. The reconciliation arithmetic is budget.reconciliation_verdict's and
the tolerances are rows with their own provenance, so this module only assembles them into a row:

* the tolerance in force for each direction, with its source and, when measured, the run it came
  from;
* every call that reserved an estimate, judged per direction by its own tolerance;
* the calls that could not be counted, named individually, because a call whose provider reported no
  usage is not reconciled and an average that hides it is not a reconciliation.

The row is red when any call could not be counted or fell outside tolerance. That is the planted
negative: an unmeasured call turns the row red for the reason the gate exists.
"""
from __future__ import annotations

from typing import Any

import psycopg

from . import budget, db, quota

GATE_ID = "M2-QUOTA"
GATE_VERSION = 1
GATE_NAME = ("quota accounting and reconciliation inside the recorded tolerance, per direction")


def _table(rows: list[dict[str, Any]], tolerances: dict[str, dict[str, Any]]) -> str:
    lines = [
        f"{GATE_ID} v{GATE_VERSION}: {GATE_NAME}",
        "",
        "tolerance in force, one row per direction with its own provenance:",
    ]
    for direction in ("input", "output"):
        entry = tolerances.get(direction)
        if entry is None:
            lines.append(f"  {direction}: no tolerance recorded")
            continue
        measured = (f", measured from run {entry['measured_from_run']}"
                    if entry["measured_from_run"] else "")
        lines.append(f"  {direction}: {entry['tolerance_pct']}% ({entry['source']}{measured}, "
                     f"set {entry['set_on']}, row {entry['id']})")
    lines.append("")
    lines.append(f"{len(rows)} call(s) reserved an estimate:")
    lines.append("  attempt | estimated in/out | reported in/out | input | output")
    for row in rows:
        verdict = row["verdict"]
        if verdict["status"] == "unavailable":
            reported = "no usage reported"
        else:
            reported = (f"{verdict['directions']['input']['reported']}/"
                        f"{verdict['directions']['output']['reported']}")
        lines.append(
            f"  {row['id']} | {row['tokens_estimated_in']}/{row['tokens_estimated_out']} | "
            f"{reported} | {verdict['directions']['input']['status']} | "
            f"{verdict['directions']['output']['status']}")
    return "\n".join(lines)


def quota_row(conn: psycopg.Connection) -> dict[str, Any]:
    """The M2-QUOTA row: the tolerances, every judged call, and what could not be counted."""
    tolerances = quota.tolerance(conn)
    rows = db.q(
        conn,
        """
        SELECT id, provider_id, model_id, status, tokens_estimated_in, tokens_estimated_out,
               tokens_in, tokens_out, usage_available
          FROM attempt
         WHERE tokens_estimated_in IS NOT NULL OR tokens_estimated_out IS NOT NULL
         ORDER BY id
        """,
    )
    judged: list[dict[str, Any]] = []
    uncounted: list[str] = []
    outside: list[str] = []
    for row in rows:
        verdict = budget.reconciliation_verdict(
            float(tolerances["input"]["tolerance_pct"]),
            float(tolerances["output"]["tolerance_pct"]),
            estimated_in=row["tokens_estimated_in"],
            estimated_out=row["tokens_estimated_out"],
            reported_in=row["tokens_in"],
            reported_out=row["tokens_out"],
            usage_available=bool(row["usage_available"]),
        )
        judged.append({**dict(row), "verdict": verdict})
        if verdict["status"] == "unavailable":
            uncounted.append(str(row["id"]))
            continue
        for direction in ("input", "output"):
            if verdict["directions"][direction]["status"] == "outside_tolerance":
                outside.append(f"{row['id']} ({direction})")

    if not judged:
        return {
            "gate": GATE_ID, "version": GATE_VERSION, "name": GATE_NAME, "status": "fail",
            "raw_output": (f"{GATE_ID}: no call has reserved an estimate, so there is nothing to "
                           "reconcile and the row cannot be earned by an empty table"),
            "findings": [{"kind": "no_calls", "detail": "no attempt carries an estimate"}],
            "uncounted": [], "outside_tolerance": [],
        }

    findings: list[dict[str, Any]] = []
    for attempt_id in uncounted:
        findings.append({
            "kind": "uncounted_call",
            "detail": (f"attempt {attempt_id} reserved an estimate and the provider reported no "
                       "usage, so it is not reconciled: an uncounted call is a call the gate cannot "
                       "vouch for"),
            "attempt_id": attempt_id,
        })
    for entry in outside:
        attempt_id, direction = entry.split(" (")
        findings.append({
            "kind": "outside_tolerance",
            "detail": f"attempt {attempt_id} fell outside the {direction.rstrip(')')} tolerance",
            "attempt_id": attempt_id,
        })
    status = "fail" if findings else "pass"
    table = _table(judged, tolerances)
    if uncounted:
        table += ("\n\ncould not be counted (" + str(len(uncounted)) + "): "
                  + ", ".join(uncounted))
    else:
        table += "\n\ncould not be counted: none"
    return {
        "gate": GATE_ID, "version": GATE_VERSION, "name": GATE_NAME, "status": status,
        "raw_output": table, "findings": findings,
        "uncounted": uncounted, "outside_tolerance": outside,
        "tolerance_ids": {direction: tolerances[direction]["id"] for direction in tolerances},
    }
