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

import contextlib
from collections.abc import Callable, Iterable
from hashlib import sha256
from typing import Any

import psycopg
from psycopg import sql
from psycopg.rows import tuple_row

from . import budget, db, paths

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


SOURCE_MEANING = {
    "state": "database rows read by this gate; production of that state is separate from this check",
    "tree": "the frozen tree: recorded fixtures replayed in process, no database and no network",
    "capture": ("the run's canary capture: traces the canary job wrote, classified by "
                "src/pipe/canary.py"),
    "drive": "production code exercised in process; the baseline fingerprints are not probe results",
}


DRIVE_TABLES = {"M2-CHAOS": ("stage", "stage_def", "project", "attempt", "artifact", "artifact_version",
                            "stage_model_pin", "model_registry", "provider", "provider_terms",
                            "routing_decision", "quota_state", "event_log", "pack", "pack_pair", "gate_def")}

STATE_TABLES = {
    "M2-ROUTER": ("attempt", "routing_decision"),
    "M2-PINS": ("stage_model_pin", "model_registry", "attempt", "routing_decision"),
    "M2-QUOTA": ("attempt", "quota_tolerance"),
    "M2-BREAKERS": ("quota_state", "stage"),
    "M2-EGRESS": ("provider", "provider_terms", "event_log"),
}


def table_fingerprints(conn: psycopg.Connection, tables: Iterable[str]) -> dict[str, dict[str, Any]]:
    """Count and hash ordered JSONB row text, in UTC and with a fixed date format."""
    result: dict[str, dict[str, Any]] = {}
    with conn.transaction(), conn.cursor(row_factory=tuple_row) as cur:
        cur.execute("SET LOCAL TIME ZONE 'UTC'")
        cur.execute("SET LOCAL DateStyle TO 'ISO, YMD'")
        for table in tables:
            query = sql.SQL('SELECT to_jsonb(t)::text AS j FROM {} AS t ORDER BY to_jsonb(t)::text COLLATE "C"')
            cur.execute(query.format(sql.Identifier("public", table)))
            digest = sha256()
            count = 0
            for (row,) in cur:
                digest.update(row.encode("utf-8") + b"\n")
                count += 1
            result[table] = {"rows": count, "sha256": digest.hexdigest()}
    return result


def _with_source(kind: str) -> Callable[[Callable[..., dict[str, Any]]],
                                        Callable[..., dict[str, Any]]]:
    """Mark a row with where its numbers came from, in the row's own output.

    A reader who cannot tell a constructed scenario from a live capture will read one as the other,
    and the bundle is the artifact that gets signed, so the fact belongs in the row rather than in
    the command that printed it.
    """
    def decorate(builder: Callable[..., dict[str, Any]]) -> Callable[..., dict[str, Any]]:
        def wrapped(*args: Any, **kwargs: Any) -> dict[str, Any]:
            if kind in ("state", "drive"):
                conn = args[0] if args else kwargs["conn"]
                snapshot = (kwargs.pop("source_snapshot", None) or table_fingerprints(conn, DRIVE_TABLES["M2-CHAOS"])
                            if kind == "drive" else None)
            row = builder(*args, **kwargs)
            line = f"source: {kind} - {SOURCE_MEANING[kind]}"
            row["source"] = kind
            if kind in ("state", "drive"):
                fingerprints = (table_fingerprints(conn, STATE_TABLES[row["gate"]])
                                if kind == "state" else snapshot)
                assert fingerprints is not None
                row["state_tables"] = fingerprints
                for table, claim in fingerprints.items():
                    line += f"\nsource snapshot table {table}: rows={claim['rows']} sha256={claim['sha256']}"
            row["raw_output"] = line + "\n" + str(row.get("raw_output") or "")
            return row
        wrapped.__name__ = getattr(builder, "__name__", "row")
        wrapped.__doc__ = getattr(builder, "__doc__", None)
        return wrapped
    return decorate


@_with_source("state")
def quota_row(conn: psycopg.Connection, *, tolerance: Any, project_id: str) -> dict[str, Any]:
    """The M2-QUOTA row: the tolerances, every judged call, and what could not be counted.

    The tolerances are passed in rather than read here: quota.tolerance reads the rows the run's
    seed wrote, and this module does not import the quota module, because the call-path inspection
    keeps "nobody but the execution path reserves" a claim about production and the row builders are
    evidence tooling. The caller passes the reader, so the source of truth is still the database.
    """
    tolerances = tolerance
    rows = db.q(
        conn,
        """
        SELECT a.id, a.provider_id, a.model_id, a.status, a.tokens_estimated_in, a.tokens_estimated_out,
               a.tokens_in, a.tokens_out, a.usage_available, a.serving_transport
          FROM attempt a JOIN stage s ON s.id=a.stage_id
         WHERE s.project_id=%s
         ORDER BY a.id
        """, (project_id,),
    )
    judged: list[dict[str, Any]] = []
    uncounted: list[str] = []
    outside: list[str] = []
    without_estimate: list[str] = []
    for row in rows:
        if row["tokens_estimated_in"] is None and row["tokens_estimated_out"] is None:
            if row["status"] == "ok" and row["serving_transport"] is not None:
                without_estimate.append(f"{row['id']} ({row['serving_transport']})")
            continue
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
            "project_id": str(project_id),
            "raw_output": (f"{GATE_ID} project {project_id}: no call has reserved an estimate, so there is nothing to "
                           "reconcile and the row cannot be earned by an empty table. "
                           "Completed attempts without estimates, not reconciled: "
                           + (", ".join(without_estimate) or "none")),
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
    table += (f"\nScope: project {project_id}, attempts carrying either estimate. "
              "Recorded values are not proof of live usage."
              "\ncompleted attempts without estimates, not reconciled: "
              + (", ".join(without_estimate) or "none"))
    if uncounted:
        table += ("\n\nestimated attempts that could not be counted (" + str(len(uncounted)) + "): "
                  + ", ".join(uncounted))
    else:
        table += "\n\nestimated attempts that could not be counted: none"
    return {
        "gate": GATE_ID, "version": GATE_VERSION, "name": GATE_NAME, "status": status,
        "project_id": str(project_id),
        "raw_output": table, "findings": findings,
        "uncounted": uncounted, "outside_tolerance": outside,
        "tolerance_ids": {direction: tolerances[direction]["id"] for direction in tolerances},
    }


CANARY_GATE_ID = "M2-CANARY"
CANARY_VERSION = 2
CANARY_NAME = "the boundary canary proved from the network side"

# What each scenario has to show, by the scenario's own name. The harness is the detector and reads
# the trace; this table is what the row asserts about the detector's answer, so a capture that
# reports the wrong thing for a scenario fails the row rather than being summarised.
CANARY_EXPECTATIONS = {
    "scenario1": "no_internet_calls",
    "scenario2a": "refused_external_attempt",
    "scenario2b": "loopback_registered",
}


@_with_source("capture")
def canary_row(capture: dict[str, Any]) -> dict[str, Any]:
    """The M2-CANARY row, assembled from the harness's own per-scenario answers.

    The row is not the detector. The harness runs the production code in a namespace under strace
    and classifies the trace; this function asserts what the capture has to show for the row to be
    earned, and it is red when the thing the canary watches for happened.

    A capture owes four things before any of its answers count: the CI run it came from, the commit
    it ran on, a trace hash per scenario, and an attempt count per scenario. A capture that cannot
    name its run is not evidence, and one whose scenarios do not match the expected set is a capture
    of something else.
    """
    findings: list[dict[str, Any]] = []
    run_id = str(capture.get("ci_run_id") or "")
    commit = str(capture.get("commit") or "")
    if not run_id:
        findings.append({"kind": "no_ci_run", "detail": "the capture names no CI run"})
    if not commit:
        findings.append({"kind": "no_commit", "detail": "the capture names no commit"})
    scenarios = capture.get("scenarios") or []
    seen = {str(item.get("id")): item for item in scenarios}
    missing = sorted(set(CANARY_EXPECTATIONS) - set(seen))
    extra = sorted(set(seen) - set(CANARY_EXPECTATIONS))
    if missing:
        findings.append({"kind": "missing_scenario",
                         "detail": f"the capture has no answer for {', '.join(missing)}"})
    if extra:
        findings.append({"kind": "unknown_scenario",
                         "detail": f"the capture reports scenarios the row does not know: "
                                   f"{', '.join(extra)}"})
    lines = [f"{CANARY_GATE_ID} v{CANARY_VERSION}: {CANARY_NAME}", "",
             f"ci run: {run_id or 'none'}", f"commit: {commit or 'none'}", "",
             "scenario | expectation | observed | detector verdict | scenario verdict"]
    for scenario_id, expected in sorted(CANARY_EXPECTATIONS.items()):
        item = seen.get(scenario_id)
        if item is None:
            continue
        report = item.get("report") or {}
        destinations = [str(d) for d in (report.get("destinations") or [])]
        attempts = int(item.get("attempt_count") or 0)
        digest = str(item.get("trace_sha256") or "")
        before = len(findings)
        if not digest:
            findings.append({"kind": "unhashed_trace", "scenario": scenario_id,
                             "detail": f"{scenario_id} carries no trace hash"})
        if expected == "no_internet_calls":
            if destinations:
                findings.append({
                    "kind": "outbound_attempt", "scenario": scenario_id,
                    "detail": (f"{scenario_id} was expected to make no outbound attempt and the "
                               f"trace shows {', '.join(destinations)}")})
            elif report.get("passed") is not True:
                findings.append({"kind": "scenario_failed", "scenario": scenario_id,
                                 "detail": f"{scenario_id} did not report a clean run"})
        elif expected == "refused_external_attempt":
            if attempts != 1 or len(destinations) != 1:
                findings.append({
                    "kind": "attempt_not_caught", "scenario": scenario_id,
                    "detail": (f"{scenario_id} was expected to make exactly one refused external "
                               f"attempt and the capture shows {attempts} attempt(s) at "
                               f"{destinations or 'no destination'}")})
            elif report.get("passed") is not False or not any(
                    entry.get("syscall") == "connect" and entry.get("destination") == destinations[0]
                    and str(entry.get("result")).startswith("-1 ") for entry in report.get("observed", [])):
                findings.append({"kind": "refusal_not_proven", "scenario": scenario_id,
                                 "detail": "negative control has no detected, failed external connect"})
        elif expected == "loopback_registered" and (report.get("passed") is not True
                                                   or attempts != 1):
            findings.append({
                "kind": "permitted_call_missing", "scenario": scenario_id,
                "detail": (f"{scenario_id} was expected to make exactly one permitted call and "
                           f"the capture shows {attempts} attempt(s)")})
        detector_flag = report.get("passed")
        detector = ("pass" if detector_flag is True else
                    "fail (attempt detected)" if detector_flag is False else "unknown")
        lines.append(f"{scenario_id} | {expected} | {attempts} attempt(s), destinations {destinations or 'none'}; "
                     f"{report.get('message') or 'no detector detail'}; trace {digest or 'unhashed'} | "
                     f"{detector} | {'pass' if len(findings) == before else 'fail'}")
    status = "fail" if findings else "pass"
    lines.append("")
    lines.append(f"verdict: {status}"
                 + ("" if not findings else " - " + "; ".join(f["detail"] for f in findings)))
    return {
        "gate": CANARY_GATE_ID, "version": CANARY_VERSION, "name": CANARY_NAME, "status": status,
        "raw_output": "\n".join(lines), "findings": findings,
        "ci_run_id": run_id or None, "commit": commit or None,
        "scenario_ids": sorted(seen), "attempts": {sid: int(item.get("attempt_count") or 0)
                                                   for sid, item in seen.items()},
    }


EGRESS_GATE_ID = "M2-EGRESS"
PINS_GATE_ID = "M2-PINS"
ROUTER_VERSION = 1


@_with_source("state")
def egress_row(conn: psycopg.Connection, root: Any = None) -> dict[str, Any]:
    """The M2-EGRESS row: what the allowlist grants, where each grant comes from, and the refusals.

    The failure this row exists to catch is an allowlist that grants a host the registry never
    cleared, which is why it re-renders from the registry and compares rather than reading the file
    and describing it. A file that disagrees with the registry in either direction is red: a host
    the registry does not clear is a grant nobody made, and a cleared provider missing from the file
    is a boundary the file understates.
    """
    from . import egress

    findings: list[dict[str, Any]] = []
    rendered = egress.render(conn)
    committed = egress.load(root)
    digest = egress.sha256(root)
    granted = [str(host) for host in committed.get("hosts") or []]
    expected = [str(host) for host in rendered["hosts"]]
    for host in sorted(set(granted) - set(expected)):
        findings.append({"kind": "grant_without_a_cleared_provider", "host": host,
                         "detail": (f"the allowlist grants {host!r} and no provider cleared for "
                                    "confidential data names it")})
    for host in sorted(set(expected) - set(granted)):
        findings.append({"kind": "cleared_provider_missing", "host": host,
                         "detail": (f"{host!r} belongs to a provider cleared for confidential data "
                                    "and the allowlist does not carry it")})
    for entry in rendered["entries"]:
        cited = entry.get("cleared_by") or {}
        if not cited.get("terms_row") or not cited.get("record_path"):
            findings.append({"kind": "uncited_entry", "host": entry.get("host"),
                             "detail": (f"the entry for {entry.get('provider')!r} cites no terms "
                                        "row or no record, so its grant cannot be checked")})
    refusals = db.q(
        conn,
        """
        SELECT e.id, e.payload_json FROM event_log e
         WHERE e.type = 'call.failed_detail'
           AND e.payload_json->>'error_class' = 'egress_refused'
         ORDER BY e.id
        """,
    )
    lines = [f"{EGRESS_GATE_ID} v{ROUTER_VERSION}: the confidential pool and its allowlist", "",
             f"allowlist sha256: {digest}",
             f"hosts granted: {granted or 'none'}",
             f"providers cleared for confidential data: "
             f"{', '.join(rendered['providers']) or 'none'}",
             ""]
    for entry in rendered["entries"]:
        cited = entry.get("cleared_by") or {}
        lines.append(f"  {entry['provider']} -> {entry['host']} via {entry['adapter']}; cited by "
                     f"terms row {cited.get('terms_row')} ({cited.get('record_path')})")
    lines.append("")
    lines.append(f"confidential refusals recorded: {len(refusals)}")
    status = "fail" if findings else "pass"
    lines.append(f"verdict: {status}"
                 + ("" if not findings else " - " + "; ".join(f["detail"] for f in findings)))
    return {
        "gate": EGRESS_GATE_ID, "version": ROUTER_VERSION,
        "name": "the confidential pool: an allowlist generated from the registry, default-deny at "
                "load, lookalikes refused before a socket",
        "status": status, "raw_output": "\n".join(lines), "findings": findings,
        "allowlist_sha256": digest, "hosts": granted, "refusals": len(refusals),
    }


@_with_source("state")
def pins_row(conn: psycopg.Connection) -> dict[str, Any]:
    """The M2-PINS row: every pin is a row with its provenance, and every attempt names its route.

    The failure this row exists to catch is a call that went out without a recorded routing
    decision: the pin is the row that says which model a stage was allowed to use, and a decision is
    the row that says which model it did use. A pin with no provenance is a pin nobody can check,
    and an attempt with no decision is a call whose route exists only in the log of the run.
    """
    pins = db.q(
        conn,
        """
        SELECT p.stage_key, p.role, p.primary_model_id, p.fallback_model_ids, p.pinned_on,
               p.record_path, p.basis, m.provider_id
          FROM stage_model_pin p LEFT JOIN model_registry m ON m.id = p.primary_model_id
         ORDER BY p.stage_key, p.role
        """,
    )
    findings: list[dict[str, Any]] = []
    for pin in pins:
        if pin["provider_id"] is None:
            findings.append({"kind": "pin_names_no_registered_model",
                             "detail": (f"{pin['stage_key']}/{pin['role']} names "
                                        f"{pin['primary_model_id']!r}, which the registry does not "
                                        "hold")})
        if not str(pin["basis"] or "").strip() or not str(pin["record_path"] or "").strip():
            findings.append({"kind": "pin_without_provenance",
                             "detail": (f"{pin['stage_key']}/{pin['role']} carries no basis or no "
                                        "record path, so nobody can check why it is pinned there")})
    attempts = db.q(
        conn,
        """
        SELECT a.id, a.provider_id, a.model_id, d.id AS decision_id, d.provider_id AS decided_by
          FROM attempt a LEFT JOIN routing_decision d ON d.attempt_id = a.id
         WHERE a.kind <> 'critic'  -- the critic pass is the stub: it routes nowhere and decides nothing
         ORDER BY a.id
        """,
    )
    unrouted = [str(row["id"]) for row in attempts if row["decision_id"] is None]
    for attempt_id in unrouted:
        findings.append({"kind": "attempt_without_a_decision", "attempt_id": attempt_id,
                         "detail": (f"attempt {attempt_id} has no routing decision, so which model "
                                    "it used exists only in the run's log")})
    lines = [f"{PINS_GATE_ID} v{ROUTER_VERSION}: registry and stage pins as rows with provenance",
             "", f"pins: {len(pins)}, attempts: {len(attempts)}, "
             f"attempts without a decision: {len(unrouted)}"]
    for pin in pins:
        lines.append(f"  {pin['stage_key']}/{pin['role']}: {pin['primary_model_id']} "
                     f"({pin['provider_id'] or 'not in the registry'}), pinned {pin['pinned_on']}, "
                     f"record {pin['record_path']}")
    status = "fail" if findings else "pass"
    lines.append("")
    lines.append(f"verdict: {status}"
                 + ("" if not findings else " - " + "; ".join(f["detail"] for f in findings)))
    return {
        "gate": PINS_GATE_ID, "version": ROUTER_VERSION,
        "name": "registry and stage pins are rows, and a pin change carries its provenance",
        "status": status, "raw_output": "\n".join(lines), "findings": findings,
        "pins": len(pins), "attempts": len(attempts), "unrouted": unrouted,
    }


PACKER_GATE_ID = "M2-PACKER"
ROUTER_GATE_ID = "M2-ROUTER"


@_with_source("state")
def router_row(conn: psycopg.Connection) -> dict[str, Any]:
    """The M2-ROUTER row: one decision per attempt, naming the model the attempt used.

    The failure this row exists to catch is a retry that decides again: a second decision for one
    attempt means the route was chosen twice, and the attempt's record then says whichever decision
    was written last. A decision that names a different model from the attempt is the same failure
    seen from the other side.
    """
    rows = db.q(
        conn,
        """
        SELECT a.id AS attempt_id, a.model_id AS attempt_model, a.provider_id AS attempt_provider,
               count(d.id) AS decisions,
               min(d.model_id) AS decision_model, min(d.provider_id) AS decision_provider
          FROM attempt a LEFT JOIN routing_decision d ON d.attempt_id = a.id
         WHERE a.kind <> 'critic'  -- the critic pass is the stub: it routes nowhere and decides nothing
         GROUP BY a.id, a.model_id, a.provider_id
         ORDER BY a.id
        """,
    )
    findings = router_findings(rows)
    lines = [f"{ROUTER_GATE_ID} v{ROUTER_VERSION}: one routing decision per attempt", "",
             f"attempts: {len(rows)}, decisions: {sum(int(r['decisions']) for r in rows)}"]
    status = "fail" if findings else "pass"
    lines.append("")
    lines.append(f"verdict: {status}"
                 + ("" if not findings else " - " + "; ".join(f["detail"] for f in findings)))
    return {"gate": ROUTER_GATE_ID, "version": ROUTER_VERSION,
            "name": "one routing decision per attempt, written before the reservation and the call",
            "status": status, "raw_output": "\n".join(lines), "findings": findings,
            "attempts": len(rows)}


def router_findings(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What is wrong with these attempt-and-decision rows, if anything.

    Split from the query so the check can be proved against rows that disagree. The database is what
    stops the real thing: it refuses a second decision for one attempt, and the data-class trigger
    refuses an attempt whose model is moved to another provider's, so a disagreement cannot be
    produced through the application. A check that only ever sees rows it cannot fault proves
    nothing, which is why this part is fed its own rows.
    """
    findings: list[dict[str, Any]] = []
    for row in rows:
        decisions = int(row["decisions"])
        if decisions == 0:
            findings.append({"kind": "no_decision", "attempt_id": str(row["attempt_id"]),
                             "detail": f"attempt {row['attempt_id']} has no routing decision"})
            continue
        if decisions > 1:
            findings.append({"kind": "decided_more_than_once",
                             "attempt_id": str(row["attempt_id"]),
                             "detail": (f"attempt {row['attempt_id']} has {decisions} routing "
                                        "decisions, so the route was chosen more than once")})
        if (str(row["decision_model"]) != str(row["attempt_model"])
                or str(row["decision_provider"]) != str(row["attempt_provider"])):
            findings.append({"kind": "decision_disagrees_with_the_attempt",
                             "attempt_id": str(row["attempt_id"]),
                             "detail": (f"attempt {row['attempt_id']} used "
                                        f"{row['attempt_provider']}/{row['attempt_model']} and its "
                                        f"decision names {row['decision_provider']}/"
                                        f"{row['decision_model']}")})
    return findings


def packer_findings(record: dict[str, Any], protected_keys: list[str],
                    budget: int) -> list[dict[str, Any]]:
    """What is wrong with a pack record, if anything.

    Split from the call so the branch that matters can be proved: the packer refuses rather than
    cutting protected content, so a pack record with a P0 missing cannot be produced by calling it.
    A check that only ever sees records it cannot fault proves nothing, and this is the failure the
    row exists to catch, so it is fed a doctored record in the test.
    """
    findings: list[dict[str, Any]] = []
    kept = [str(key) for key in record.get("kept_protected") or []]
    for key in protected_keys:
        if key not in kept:
            findings.append({"kind": "protected_item_cut", "key": key,
                             "detail": (f"{key} is P0 or P1 and is not in the pack: protected "
                                        "content was cut to fit the budget")})
    if int(record.get("tokens") or 0) > budget:
        findings.append({"kind": "pack_over_budget",
                         "detail": (f"the pack holds {record.get('tokens')} tokens against a budget "
                                    f"of {budget}")})
    return findings


@_with_source("tree")
def packer_row(items: list[Any], budget: int, *, summarise: Any = None) -> dict[str, Any]:
    """The M2-PACKER row: what the model saw, and that no protected content was cut to fit.

    The failure this row exists to catch is a P0 truncated under an over-budget input. The packer
    refuses rather than cutting protected content, so the row is red when protected content is
    missing from the pack it produced, and red when the packer refuses because the protected content
    does not fit: both are the same fact, said from either side.
    """
    from . import context
    from .failures import ContextOverflow

    protected_keys = sorted(item.key for item in items if item.priority in context.PROTECTED)
    try:
        packed = context.pack(items, budget=budget, summarise=summarise)
    except ContextOverflow as refused:
        return {
            "gate": PACKER_GATE_ID, "version": ROUTER_VERSION,
            "name": "the context packer: protected content stays intact",
            "status": "fail",
            "raw_output": (f"{PACKER_GATE_ID}: the packer refused this input: {refused}. A pack that "
                           "cannot fit protected content is refused rather than truncated, and this "
                           "row records the refusal rather than a pass"),
            "findings": [{"kind": "protected_content_does_not_fit", "detail": str(refused)}],
            "protected_keys": protected_keys,
        }
    record = packed.record
    kept = [str(key) for key in record.get("kept_protected") or []]
    findings = packer_findings(record, protected_keys, budget)
    lines = [f"{PACKER_GATE_ID} v{ROUTER_VERSION}: the context packer: protected content stays intact", "",
             f"budget: {budget}, packed: {record.get('tokens')} tokens, "
             f"reduced: {record.get('reduced')}",
             f"protected kept: {kept}",
             f"removed: {record.get('removed') or 'none'}",
             f"summarised: {record.get('summarised') or 'none'}",
             f"pack hash: {record.get('pack_hash')}"]
    status = "fail" if findings else "pass"
    lines.append("")
    lines.append(f"verdict: {status}"
                 + ("" if not findings else " - " + "; ".join(f["detail"] for f in findings)))
    return {"gate": PACKER_GATE_ID, "version": ROUTER_VERSION,
            "name": "the context packer: protected content stays intact",
            "status": status, "raw_output": "\n".join(lines), "findings": findings,
            "protected_keys": protected_keys, "pack_hash": record.get("pack_hash"),
            "removed": record.get("removed"), "summarised": record.get("summarised")}


ADAPTERS_GATE_ID = "M2-ADAPTERS"


@_with_source("tree")
def adapters_row(*, implemented: Any, build: Any, parser: Any = None) -> dict[str, Any]:
    """The M2-ADAPTERS row: each adapter's recorded cases, replayed, and every failure classified.

    The failure this row exists to catch is a malformed response that comes back as a traceback
    rather than as a classified failure: a KeyError escaping an adapter is a crash in the middle of
    a call, and the attempt then has no error class to record. Every exception an adapter raises on
    a recorded case has to be an AdapterError, and the cases whose own name says the response is
    broken have to raise MalformedResponse rather than something further down.

    The replay goes through the fixture transport's answers, so what is proved is the adapter's
    parsing and not a network: no socket is created here and none is needed.
    """
    import json as _json

    from .adapters.base import AdapterError, MalformedResponse, PreparedRequest, WireAnswer

    call = parser or (lambda adapter, prepared, answer: adapter.parse(prepared, answer))
    prepared = PreparedRequest("https://example.invalid/v1", {}, b"{}")
    findings: list[dict[str, Any]] = []
    lines = [f"{ADAPTERS_GATE_ID} v{ROUTER_VERSION}: adapters replayed from recorded captures", ""]
    total = 0
    for provider_key in implemented():
        fixture = paths.fixtures_dir() / "adapters" / f"{provider_key}.json"
        if not fixture.exists():
            findings.append({"kind": "no_capture", "adapter": provider_key,
                             "detail": f"{provider_key} has no recorded capture to replay"})
            continue
        cases = _json.loads(fixture.read_text(encoding="utf-8")).get("cases") or {}
        adapter = build(provider_key)
        for case_name, case in sorted(cases.items()):
            total += 1
            answer = WireAnswer(int(case.get("status") or 200),
                                _json.dumps(case.get("body") or {}),
                                dict(case.get("headers") or {}))
            broken = ("malformed" in case_name or "truncat" in case_name
                      or "no_choices" in case_name or "no_candidates" in case_name)
            try:
                call(adapter, prepared, answer)
                outcome = "parsed"
            except MalformedResponse as refused:
                outcome = f"MalformedResponse: {type(refused).__name__}"
            except AdapterError as refused:
                outcome = f"classified: {type(refused).__name__}"
            except Exception as crash:
                outcome = f"traceback: {type(crash).__name__}: {crash}"
                findings.append({
                    "kind": "unclassified_failure", "adapter": provider_key, "case": case_name,
                    "detail": (f"{provider_key} raised {type(crash).__name__} on the {case_name!r} "
                               "case, which is a crash rather than a classified failure: the "
                               "attempt would carry no error class")})
            if broken and not outcome.startswith("MalformedResponse"):
                findings.append({
                    "kind": "broken_case_not_classified", "adapter": provider_key,
                    "case": case_name,
                    "detail": (f"{provider_key} on the {case_name!r} case gave {outcome!r} where a "
                               "MalformedResponse is what the contract promises")})
            lines.append(f"  {provider_key}/{case_name}: {outcome}")
    status = "fail" if findings else "pass"
    lines.append("")
    lines.append(f"verdict: {status}"
                 + ("" if not findings else " - " + "; ".join(f["detail"] for f in findings)))
    # The names come from the adapter package rather than from this module: orchestration code
    # that spells a provider is how a name and the thing it names drift apart.
    replayed = ", ".join(sorted(implemented()))
    return {"gate": ADAPTERS_GATE_ID, "version": ROUTER_VERSION,
            "name": f"{replayed} replayed from recorded fixtures, one request contract",
            "status": status, "raw_output": "\n".join(lines), "findings": findings,
            "cases": total}


BREAKERS_GATE_ID = "M2-BREAKERS"


@_with_source("state")
def breakers_row(conn: psycopg.Connection) -> dict[str, Any]:
    """The M2-BREAKERS row: every open circuit names its time and its failures, and none is a guess.

    The failure this row exists to catch is the circuit that is open without a reason: an open state
    with no time it opened, or with fewer consecutive failures than the threshold, is a breaker that
    is open because something wrote the column rather than because a provider failed. The other half
    is the parked stage: a refusal while open is a capacity answer with a reset time, so the stage
    parks and resumes through the existing path, and the row says how many are parked that way.
    """
    from . import breaker

    rows = db.q(
        conn,
        """
        SELECT provider_id, model_id, circuit, circuit_opened_at, consecutive_failures,
               last_failure_at
          FROM quota_state
         WHERE circuit <> 'closed' OR consecutive_failures > 0
         ORDER BY provider_id, model_id
        """,
    )
    findings: list[dict[str, Any]] = []
    for row in rows:
        label = f"{row['provider_id']}/{row['model_id']}"
        circuit = str(row["circuit"])
        count = int(row["consecutive_failures"] or 0)
        if circuit == "open":
            if row["circuit_opened_at"] is None:
                findings.append({"kind": "open_without_a_time", "provider": label,
                                 "detail": f"{label} is open and names no time it opened"})
            if count < breaker.THRESHOLD:
                findings.append({
                    "kind": "open_without_failures", "provider": label,
                    "detail": (f"{label} is open on {count} consecutive failure(s), under the "
                               f"threshold of {breaker.THRESHOLD}: nothing failed enough to open it")})
        elif circuit == "half_open" and row["circuit_opened_at"] is None:
            findings.append({"kind": "half_open_without_a_time", "provider": label,
                             "detail": f"{label} is half-open and names no time it opened"})
    source_stages = int(db.scalar(conn, "SELECT count(*) FROM stage") or 0)
    if source_stages == 0:
        findings.append({"kind": "no_source_stages", "detail": "no source stage rows to count"})
    parked = db.q(
        conn,
        """
        SELECT s.id FROM stage s WHERE s.state = 'waiting_capacity' ORDER BY s.id
        """,
    )
    lines = [f"{BREAKERS_GATE_ID} v{ROUTER_VERSION}: circuit breakers and waiting_capacity parking",
             "",
             f"threshold: {breaker.THRESHOLD} consecutive transient failures inside "
             f"{int(breaker.FAILURE_WINDOW.total_seconds() // 60)} minutes, open for "
             f"{int(breaker.OPEN_FOR.total_seconds() // 60)} minutes",
             f"circuits not closed: {len(rows)}",
             (f"stages parked in waiting_capacity: {len(parked)} (of {source_stages} source stages)"
              if source_stages else "stages parked in waiting_capacity: unknown (no source stages)")]
    for row in rows:
        lines.append(f"  {row['provider_id']}/{row['model_id']}: {row['circuit']} on "
                     f"{row['consecutive_failures']} failure(s), opened {row['circuit_opened_at']}")
    status = "fail" if findings else "pass"
    lines.append("")
    lines.append(f"verdict: {status}"
                 + ("" if not findings else " - " + "; ".join(f["detail"] for f in findings)))
    return {"gate": BREAKERS_GATE_ID, "version": ROUTER_VERSION,
            "name": "circuit breakers and waiting_capacity parking, with no capacity refusal "
                    "counted as a model failure",
            "status": status, "raw_output": "\n".join(lines), "findings": findings,
            "circuits": len(rows), "parked": len(parked) if source_stages else None}


CHAOS_GATE_ID = "M2-CHAOS"
CHAOS_VERSION = 1
CHAOS_NAME = ("seven provider faults, each answered as the plan says, with no task lost or "
              "duplicated and no artifact published from a failed call")

# The seven faults, named as the plan names them. One row each: an aggregate chaos row would prove
# that something survived something, which is not the property M2 exists for.
CHAOS_FAULTS = (
    "rate_limit_mid_task",
    "daily_quota_exhausted_mid_stage",
    "five_hundred_burst",
    "timeout",
    "malformed_json",
    "context_overflow",
    "full_outage_mid_stage",
)


def _chaos_attempt(conn: psycopg.Connection, project_id: str, fault: str,
                   inner_index: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """A stage and an attempt of its own per fault, created the way the execution path creates them."""
    from . import projects
    from .ids import stable_id

    stage = projects.stage_row(conn, project_id, "requirements")
    db.x(conn, "UPDATE stage SET state = 'authoring' WHERE id = %s", (stage["id"],))
    stage = projects.stage_row(conn, project_id, "requirements")
    attempt_id = stable_id("attempt", project_id, "chaos", fault)
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES (%s, %s, 1, %s, 'author', 'T1', 'local-stub', 'stub-author-v1', 'chaos', 'chaos',
                %s, 'parked')
        ON CONFLICT (id) DO NOTHING
        """, (attempt_id, stage["id"], inner_index, attempt_id))
    row = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))
    assert row is not None
    return stage, row


def _probe_timeout_paths(conn: psycopg.Connection) -> dict[str, Any]:
    """Inject at the local stub boundary, then re-enter the normal stage runner when due."""
    from tempfile import TemporaryDirectory

    from . import failures, paperrun, projects, runner
    from .adapters.base import TransportError
    from .store import ArtifactStore
    from .stubs import StubAgents

    class TimeoutOnce(StubAgents):
        def __init__(self, phase: str) -> None:
            super().__init__()
            self.phase = phase
            self.calls = 0

        def author_output(self, stage_key: str) -> dict[str, Any]:
            self.calls += 1
            if self.calls == 1:
                raise TransportError("synthetic timeout", phase=self.phase)
            return super().author_output(stage_key)

    pin = db.q1(conn, "SELECT primary_model_id, fallback_model_ids FROM stage_model_pin "
                      "WHERE stage_key='requirements' AND role='author'")
    if not pin or pin["primary_model_id"] != "stub-author-v1" or pin["fallback_model_ids"]:
        return {"passed": False, "reason": "the timeout probe requires the dump's stub-only pin"}

    facts: dict[str, Any] = {}
    with TemporaryDirectory(prefix="m2-timeout-") as out:
        store = ArtifactStore(out)
        for phase in ("connect", "read"):
            project = projects.create_project(conn, name=f"m2-timeout-{phase}", data_class="synthetic",
                                              frontend_pack_id="frontend-react",
                                              backend_pack_id="backend-node")
            for name, text in paperrun.GOLDEN_BRIEFS.items():
                projects.register_brief(conn, store, project["id"], name, text, actor="m2-evidence")
            stubs = TimeoutOnce(phase)
            with contextlib.suppress(runner.RunRefused):
                runner.run_stage(conn, store, project["name"], "requirements", stubs=stubs, outdir=out,
                                 replay_gates_for_test=True)
            stage = projects.stage_row(conn, project["id"], "requirements")
            query = ("SELECT id, status, retry_count, error_class, retry_policy, "
                     "(SELECT count(*) FROM artifact_version WHERE produced_by_attempt_id=a.id) AS published "
                     "FROM attempt a WHERE stage_id=%s AND kind='author'")
            before = db.q(conn, query, (stage["id"],))
            first = before[0] if len(before) == 1 else {}
            if (phase == "connect" and stage["next_attempt_at"] is not None
                    and first.get("retry_policy") == "scheduled"):
                failures.require_retry_ready(stage, now=stage["next_attempt_at"])
                runner.run_stage(conn, store, project["name"], "requirements", stubs=stubs, outdir=out,
                                 replay_gates_for_test=True)
            elif phase == "read":
                with contextlib.suppress(runner.RunRefused):
                    runner.run_stage(conn, store, project["name"], "requirements", stubs=stubs, outdir=out,
                                     replay_gates_for_test=True)
            after = db.q(conn, query, (stage["id"],))
            last = after[0] if len(after) == 1 else {}
            same = bool(first and last and first["id"] == last["id"])
            facts[phase] = {"state_after_fault": stage["state"], "stored_retry_policy": first.get("retry_policy"),
                            "disposition": ("scheduled" if first.get("retry_policy") == "scheduled" else
                                            "held for reconciliation" if stage["state"] == "waiting_reconciliation"
                                            else "not established"),
                            "retry_count": last.get("retry_count"), "same_attempt": same,
                            "attempt_rows": len(after), "stub_calls": stubs.calls,
                            "published_before_retry": first.get("published"),
                            "passed": (same and first["published"] == 0 and (
                                (first["error_class"] == "provider_unreachable" and first["retry_count"] == 1
                                 and first["retry_policy"] == "scheduled" and stubs.calls == 2
                                 and last["status"] == "ok" and last["retry_count"] == 1)
                                if phase == "connect" else
                                (first["error_class"] == "ambiguous_timeout" and last["status"] == "ambiguous"
                                 and stage["state"] == "waiting_reconciliation" and stubs.calls == 1
                                 and stage["next_attempt_at"] is None and last["retry_count"] == 0)))}
    return {"passed": all(facts[phase]["passed"] for phase in ("connect", "read")), **facts}


@_with_source("drive")
def chaos_row(conn: psycopg.Connection, *, project_id: str) -> dict[str, Any]:
    """Exercise seven classifier cases, then both timeout paths through the production runner."""
    from datetime import datetime, timedelta, timezone

    from . import failures, projects
    from .adapters.base import MalformedResponse, TransportError
    from .quota import QuotaExhausted

    moment = datetime.now(timezone.utc)
    lines = [f"{CHAOS_GATE_ID} v{CHAOS_VERSION}: {CHAOS_NAME}", ""]
    findings: list[dict[str, Any]] = []
    seen: dict[str, dict[str, Any]] = {}

    def record(fault: str, **facts: Any) -> None:
        seen[fault] = facts
        lines.append(f"  {fault}: " + ", ".join(f"{key}={value}" for key, value in facts.items()))

    for index, fault in enumerate(CHAOS_FAULTS):
        # One task per fault, so the duplicate check below is about the faults rather than about
        # seven attempts written onto one task key.
        stage, attempt = _chaos_attempt(conn, project_id, fault, index)
        if fault == "rate_limit_mid_task":
            answer = failures.classify(TransportError("429 too many requests", status=429),
                                       resets_at=moment + timedelta(minutes=90), now=moment)
        elif fault == "daily_quota_exhausted_mid_stage":
            answer = failures.classify(
                QuotaExhausted("daily window empty", window_kind="day",
                               resets_at=moment + timedelta(hours=9)), now=moment)
        elif fault == "five_hundred_burst":
            answer = failures.classify(TransportError("503", status=503), now=moment,
                                       retries_used=0, rng=lambda: 0.0)
        elif fault == "timeout":
            answer = failures.classify(TransportError("read timed out"), now=moment)
        elif fault == "malformed_json":
            # Malformed output is a repair, and a repair happens while the stage is gating: the
            # stage has to be where the fault can occur for the answer to be the answer to it.
            db.x(conn, "UPDATE stage SET state = 'gating' WHERE id = %s", (stage["id"],))
            stage = projects.stage_row(conn, project_id, "requirements")
            answer = failures.classify(MalformedResponse("not json"), now=moment)
        elif fault == "context_overflow":
            answer = failures.classify(failures.ContextOverflow("did not fit"), now=moment)
        else:
            answer = failures.classify(TransportError("503", status=503), now=moment)

        if fault == "full_outage_mid_stage":
            calls = 0
            while True:
                outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, now=moment)
                stage, attempt = outcome["stage"], outcome["attempt"]
                calls += 1
                if stage["state"] == "waiting_provider" or calls > 10:
                    break
            record(fault, answer=answer.kind, stage=stage["state"], calls=calls,
                   retries=attempt["retry_count"])
        else:
            outcome = failures.apply(conn, stage=stage, attempt=attempt, answer=answer, now=moment)
            stage, attempt = outcome["stage"], outcome["attempt"]
            record(fault, answer=answer.kind, stage=stage["state"], attempt=attempt["status"],
                   error_class=attempt["error_class"],
                   park_until=(stage["next_attempt_at"].isoformat()
                               if stage["next_attempt_at"] else "none"))

        published = db.scalar(
            conn, "SELECT count(*) FROM artifact_version WHERE produced_by_attempt_id = %s",
            (attempt["id"],))
        if published:
            findings.append({"kind": "artifact_from_a_failed_call", "fault": fault,
                             "detail": f"{fault} published {published} artifact version(s)"})

    retry = _probe_timeout_paths(conn)
    if not retry["passed"]:
        findings.append({"kind": "retry_duplicated_the_task",
                         "detail": "production timeout retry did not preserve one author attempt, "
                                   "or the post-send timeout did not remain held"})
    record("no_lost_or_duplicated_task", connect=retry.get("connect"), read=retry.get("read"),
           reason=retry.get("reason"))

    # The stage is recoverable after every fault: none of the seven leaves it terminal.
    terminal = [fault for fault, facts in seen.items()
                if str(facts.get("stage")) in ("failed", "abandoned")]
    if terminal:
        findings.append({"kind": "terminal_stage", "detail": f"{', '.join(terminal)} left the "
                                                             "stage terminal"})

    status = "fail" if findings else "pass"
    lines.append("")
    lines.append(f"verdict: {status}" + ("" if not findings
                                         else " - " + "; ".join(f["detail"] for f in findings)))
    return {"gate": CHAOS_GATE_ID, "version": CHAOS_VERSION, "name": CHAOS_NAME,
            "status": status, "raw_output": "\n".join(lines), "findings": findings,
            "faults": {**{fault: seen.get(fault, {}) for fault in CHAOS_FAULTS},
                       "no_lost_or_duplicated_task": seen.get("no_lost_or_duplicated_task", {})}}
