"""The M2 gate stage: the machine's own stage for signing the router and the routed call.

It is created here rather than seeded from the catalog, for the same reason the M1 gate stage is:
it is the machine's own stage and not a client pipeline stage, so a client project must not grow a
row for it.

The gate set is a fixture rather than a list in code, so a bundle's table can be compared with a
file the caller cannot influence. The bake-off is deliberately not one of the nine gates: it is a
measurement of a model against a task set that is still under the recorded 20-task minimum, and a
row built on it would say "this model is good enough" while the sample says nothing of the kind.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import psycopg

from . import attempts, db, paths, projects, registry
from .selfbundle import BundleError

# The stage this module builds, and why it is here rather than in fixtures/catalog.json.
#
# The catalog seeds the stages a client project runs - requirements through handoff, with the G1
# gate list - and every client project inherits every row in it. This stage is the machine's own
# milestone gate: it exists for the gate project alone and no client ever sees it, so a catalog entry
# would give every client project a stage that is not theirs. It is created in code, for that project
# only, by ensure_stage_def below.
STAGE_KEY = "m2_gate"
PROJECT_NAME = "pipe-orchestrator-m2"
SNAPSHOT_PROJECT = "m2-row-state"
STAGE_TITLE = "M2 gate: the router and the routed call"
GATE_SET = "M2"


def gate_set() -> dict[str, Any]:
    """The gates this stage must run, read from the fixture rather than from the caller."""
    payload: dict[str, Any] = json.loads(
        (paths.fixtures_dir() / "m2_gate_set.json").read_text(encoding="utf-8"))
    return payload


def ensure_stage_def(conn: psycopg.Connection) -> None:
    """The M2 gate stage row. Idempotent: it inserts and never rewrites an existing row."""
    db.x(
        conn,
        """
        INSERT INTO stage_def (key, ord, tier, gate_set, needs_approval, approval_role,
                               max_inner_repairs, max_outer_rounds, title)
        VALUES (%s, 100, 'T1', %s, true, 'human_reviewer', 3, 3, %s)
        ON CONFLICT (key) DO NOTHING
        """,
        (STAGE_KEY, GATE_SET, STAGE_TITLE),
    )


def _ensure_pins(conn: psycopg.Connection) -> None:
    """Give the M2 gate stage the same escalation pins the M1 gate stage has, and no others.

    A stage with no pin cannot open an attempt, and the attempt is what carries the evidence. The
    pins are copied from the registry fixture rather than typed here, so the two gate stages cannot
    drift apart in which model they name.
    """
    slots = registry.load_json(paths.fixtures_dir() / "registry.json").get("escalation_pins") or {}
    for pin in slots.get("pins", []):
        db.x(
            conn,
            """
            INSERT INTO stage_model_pin (stage_key, role, tier, primary_model_id,
                                         fallback_model_ids, pinned_on, capabilities,
                                         record_path, basis)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (stage_key, role) DO NOTHING
            """,
            (STAGE_KEY, pin["role"], pin["tier"], pin["primary_model_id"],
             pin.get("fallback_model_ids") or [], pin["pinned_on"],
             pin.get("capabilities") or [], pin["record_path"], pin["basis"]),
        )


def project_for(conn: psycopg.Connection, name: str = PROJECT_NAME) -> dict[str, Any]:
    """The one project that holds the M2 gate stage."""
    existing = projects.get_project(conn, name)
    if existing is not None:
        return existing
    ensure_stage_def(conn)
    _ensure_pins(conn)
    return projects.create_project(
        conn, name=name, data_class="synthetic", frontend_pack_id="frontend-react",
        backend_pack_id="backend-node", pipeline_version="m2", stages=[STAGE_KEY],
    )


def _evidence(rows: list[dict[str, Any]], *, tree_hash: str,
              tool_version: str) -> list[dict[str, Any]]:
    """The rows as the evidence items the recorder takes, one per gate."""
    from .m2rows import DRIVE_TABLES, SOURCE_MEANING, STATE_TABLES

    moment = datetime.now(timezone.utc).isoformat()
    known_kinds = {**dict.fromkeys(STATE_TABLES, "state"), **dict.fromkeys(DRIVE_TABLES, "drive"),
                   "M2-ADAPTERS": "tree", "M2-PACKER": "tree", "M2-CANARY": "capture"}
    items: list[dict[str, Any]] = []
    for row in rows:
        if str(row.get("source") or "") not in SOURCE_MEANING:
            raise BundleError(
                f"{row.get('gate')} names no source for its numbers: a row whose numbers cannot be "
                f"traced to one of {sorted(SOURCE_MEANING)} is not recordable")
        if row["source"] != known_kinds.get(row["gate"]):
            raise BundleError(f"{row['gate']} has the wrong evidence source: {row['source']}")
        if not str(row.get("raw_output") or "").strip():
            raise BundleError(f"{row['gate']} has no gate output before provenance is added")
        items.append({
            "id": row["gate"], "version": int(row.get("version") or 1),
            "name": row["name"], "command": f"pipe m2 rows --gate {row['gate']}",
            "raw_output": row["raw_output"],
            "exit_code": 0 if row["status"] == "pass" else 1,
            "status": row["status"], "started_at": moment, "tool_version": tool_version,
            # The row says which tree it ran on. Relabelling it here would let a row from
            # another tree pass the recorder, which is the drift this check exists for.
            "source_tree_hash": row.get("source_tree_hash") or tree_hash,
            "blocking": True,
            "version_reason": "",
        })
    return items


def assert_record_matches(root: Path | None = None, *, record_dir: Path | None = None,
                          tree_hash: str | None = None,
                          bundle_gates: list[str] | None = None) -> dict[str, Any]:
    """The checklist check, at signature time: the record and the bundle must agree.

    Two disagreements are refused, and the message says which. The tree: the bundle names a source
    tree and the record's manifest names the tree its run measured, and a bundle written against a
    record from another tree is quoting numbers that are not its own. The gates: the set the record
    proves must equal the set the gate fixture claims for that stage, so a gate cannot quietly
    disappear between the run and the signature.

    This lives here rather than in the battery because inside the battery it required the record's
    tree to equal the tree carrying the record, which no tree can satisfy on its first run.
    """
    from . import paths, registry

    base = Path(root) if root is not None else paths.ROOT
    record = Path(record_dir) if record_dir is not None else base / "var" / "m2ev"
    manifest_path = record / "m2-row-state.json"
    evidence_path = record / "evidence.json"
    if not manifest_path.exists():
        raise BundleError(
            f"no run record at {manifest_path}: the bundle cannot be signed against a tree whose "
            "battery record is not in the repository")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    recorded_tree = str(manifest.get("tree_sha256") or "")
    if tree_hash is not None and recorded_tree != tree_hash:
        raise BundleError(
            f"the bundle names tree {tree_hash}, the record for commit "
            f"{manifest.get('commit')} names tree {recorded_tree}")
    evidence = json.loads(evidence_path.read_text(encoding="utf-8")) if evidence_path.exists() else {}
    battery = evidence.get("gates") or []
    proved = {str(gate.get("id")) for gate in battery}
    claimed = {str(gate.get("id")) for gate in registry.load_json(
        paths.fixtures_dir() / "m1_gate_set.json").get("gates") or []}
    if proved != claimed:
        missing = sorted(claimed - proved)
        extra = sorted(proved - claimed)
        raise BundleError(
            f"the record proves {', '.join(sorted(proved)) or 'no gates'} and the gate set claims "
            f"{', '.join(sorted(claimed))}"
            + (f"; missing from the record: {', '.join(missing)}" if missing else "")
            + (f"; not in the gate set: {', '.join(extra)}" if extra else ""))
    from .gates import is_live_tool_version

    if (len(battery) != len(claimed) or evidence.get("source_commit") != manifest.get("commit")
            or evidence.get("source_tree_hash") != recorded_tree
            or evidence.get("tree_changed_during_run") is not False
            or any(gate.get("exit_code") != 0 or gate.get("status") != "pass"
                   or not gate.get("started_at") or gate.get("source_tree_hash") != recorded_tree
                   or not is_live_tool_version(gate.get("tool_version")) for gate in battery)):
        raise BundleError("the CI record does not show one successful execution per gate on its named tree")
    return {"tree_sha256": recorded_tree, "commit": manifest.get("commit"),
            "run_id": manifest.get("run_id"), "gates": sorted(proved),
            "bundle_gates": sorted(bundle_gates or []),
            "source_working_tree_clean": evidence.get("source_working_tree_clean"),
            "source_checkout_status": evidence.get("source_checkout_status")}


def build(conn: psycopg.Connection, store: Any, *, rows: list[dict[str, Any]],
          checklist: list[dict[str, Any]],
          asks: list[str], root: Path | None = None,
          tool_version: str = "m2-script-driven/v1", record_dir: Path | None = None,
          restored_snapshot: bool = False) -> dict[str, Any]:
    """Write the nine rows for the frozen tree and produce the bundle that names its own commit.

    The path is the M1 gate stage's path, not a second one: an attempt for the stage, the evidence
    recorded against the tree hash the bundle claims, then the bundle. The row builders fill the
    rows; this function is what turns rows into a signed artifact, so a milestone is not held
    together by a script that exists for one night.

    Two refusals are inherited rather than reimplemented: selfbundle.record_evidence refuses a row
    whose source tree is not this tree, and bundles.check_evidence refuses a bundle whose gate set,
    versions or tree disagree with the fixture and with the artifact.
    """
    from . import activation, adapters, bundles, m2_scope, selfbundle, state, terms
    from . import registry as registry_mod
    from .hashing import sha256_text

    root_path = Path(root) if root is not None else paths.ROOT
    tree = selfbundle.source_tree(root_path)
    # Validate the row sources before allocating a stage, writing evidence, or producing a bundle.
    items = _evidence(rows, tree_hash=tree["tree_sha256"], tool_version=tool_version)
    for item in items:
        if item["source_tree_hash"] != tree["tree_sha256"]:
            raise BundleError(f"this bundle is tree {tree['tree_sha256']}; {item['id']} is from another tree")
    battery = assert_record_matches(root_path, record_dir=record_dir, tree_hash=tree["tree_sha256"],
                                    bundle_gates=[row["gate"] for row in rows])
    if tree["commit_kind"] == "git" and str(tree["commit"]) != battery["commit"]:
        raise BundleError("the CI record does not name this source commit")
    record = record_dir if record_dir is not None else root_path / "var" / "m2ev"
    manifest_text = (record / "m2-row-state.json").read_bytes().decode("utf-8")
    manifest = json.loads(manifest_text)
    from .m2rows import DRIVE_TABLES, STATE_TABLES

    expected = manifest.get("table_fingerprints", {})
    required_nonempty = {"stage", "attempt", "artifact_version", "stage_model_pin", "model_registry",
                         "quota_state", "quota_tolerance", "routing_decision", "provider", "event_log"}
    missing = sorted(t for t in required_nonempty if expected.get(t, {}).get("rows", 0) <= 0)
    if missing:
        raise BundleError(f"the CI snapshot has no rows for required sources: {', '.join(missing)}")
    source_project = None
    rollback: dict[str, Any] | None = None
    capture_text: str | None = None
    trace_payloads: dict[str, str] = {}
    if restored_snapshot:
        source_project = projects.require_project(conn, SNAPSHOT_PROJECT)
        if source_project["data_class"] != "synthetic":
            raise BundleError("the restored row-state project must be synthetic")
        from .m2rows import table_fingerprints

        post_probe = table_fingerprints(conn, expected)
        if not expected or post_probe != expected:
            raise BundleError("the post-CHAOS fingerprints do not match the restored snapshot manifest")
        chaos = next((row for row in rows if row["gate"] == "M2-CHAOS"), {})
        observed = chaos.get("transaction_fingerprints") or {}
        before, inside = observed.get("before"), observed.get("inside")
        if before != expected or not isinstance(inside, dict) or set(inside) != set(expected):
            raise BundleError("M2-CHAOS is missing the matching before/inside probe fingerprints")
        touched = sorted(table for table in expected if inside[table] != expected[table])
        if "project" not in touched or "attempt" not in touched:
            raise BundleError("M2-CHAOS did not show probe project and attempt writes inside the transaction")
        rollback = {"before": before, "inside": inside, "after": post_probe, "changed_inside": touched}
        from .m2rows import canary_row

        try:
            capture_text = (record / "capture.json").read_bytes().decode("utf-8")
            capture = json.loads(capture_text)
        except (OSError, ValueError) as exc:
            raise BundleError("the exact native canary capture is missing or unreadable") from exc
        if "\r" in capture_text or not isinstance(capture, dict):
            raise BundleError("the exact native canary capture must be a UTF-8/LF JSON object")
        from . import canary
        from .m2rows import CANARY_EXPECTATIONS

        scenarios = {row["id"]: row for row in capture.get("scenarios", [])}
        if set(scenarios) != set(CANARY_EXPECTATIONS):
            raise BundleError("native canary capture must name exactly the three scenarios")
        from hashlib import sha256

        for sid, scenario in scenarios.items():
            matches = [path for path in (record / "canary" / "traces").rglob(f"{sid}.trace")
                       if sha256(path.read_bytes()).hexdigest() == scenario.get("trace_sha256")]
            if len(matches) != 1:
                raise BundleError(f"native canary scenario {sid} has no unique trace matching its capture digest")
            text = matches[0].read_bytes().decode("utf-8")
            if "\r" in text:
                raise BundleError(f"native canary scenario {sid} trace is not exact UTF-8/LF")
            report = canary.classify(text)
            connects = sum(c.syscall == "connect" and c.family != "AF_UNIX" for c in report.calls)
            if canary.verdict(report) != scenario.get("report") or connects != scenario.get("attempt_count"):
                raise BundleError(f"native canary scenario {sid} report differs from its hashed trace")
            trace_payloads[sid] = text
        actual_canary = canary_row(capture)
        supplied_canary = next((row for row in rows if row["gate"] == "M2-CANARY"), {})
        if any(supplied_canary.get(key) != value for key, value in actual_canary.items()):
            raise BundleError("M2-CANARY producer output does not match the exact capture")
    producer_fields = {
        "M2-ROUTER": {"attempts"}, "M2-PINS": {"pins", "attempts", "unrouted"},
        "M2-QUOTA": {"project_id", "uncounted", "outside_tolerance"},
        "M2-BREAKERS": {"circuits", "parked"}, "M2-EGRESS": {"allowlist_sha256", "hosts", "refusals"},
        "M2-ADAPTERS": {"cases"}, "M2-PACKER": {"protected_keys"},
        "M2-CANARY": {"ci_run_id", "commit", "scenario_ids", "attempts"}, "M2-CHAOS": {"faults"},
    }
    producer_results = {}
    for row, item in zip(rows, items, strict=True):
        if restored_snapshot:
            fields = producer_fields[row["gate"]] | {"findings"}
            if fields - row.keys():
                raise BundleError(f"{row['gate']} lacks structured producer results: {sorted(fields - row.keys())}")
            if row["gate"] == "M2-CANARY" and (str(row["ci_run_id"]) != str(manifest["run_id"])
                                                or row["commit"] != manifest["commit"]):
                raise BundleError("M2-CANARY capture identity does not match the restored manifest")
            producer_results[row["gate"]] = {key: row[key] for key in sorted(fields)}
        if (source_project and row["gate"] == "M2-QUOTA"
                and row.get("project_id") != str(source_project["id"])):
            raise BundleError("M2-QUOTA is not scoped to the verified restored project")
        names = {**STATE_TABLES, **DRIVE_TABLES}.get(str(row["gate"]), ())
        if names:
            claimed = row.get("state_tables") or {}
            if set(claimed) != set(names) or any(claimed.get(t) != expected.get(t) for t in names):
                raise BundleError(f"{row['gate']} did not read the table counts and hashes in the CI snapshot")
        origin = {
            "state": ("restored same-run synthetic row-state export; not a battery test database"
                      if restored_snapshot else "database evidence input; no verified manifest or project attached; "
                                              "restore context not recorded"),
            "drive": ("post-restore exercise in the assembler process; probe writes rolled back; "
                      "fingerprints describe the baseline only"
                      if rollback else "in-process exercise; post-restore rollback not recorded"),
            "capture": ("same-run CI canary artifact; classifications read from the capture"
                        if restored_snapshot else "classified canary capture as identified in the gate output"),
            "tree": ("recorded adapter fixtures replayed in-process on the covered tree; no provider call"
                     if row["gate"] == "M2-ADAPTERS" else
                     "controlled context packer exercise in-process on the covered tree; no provider call"),
        }[row["source"]]
        item["raw_output"] = f"evidence origin: {origin}\n" + item["raw_output"]
        if row["gate"] == "M2-CHAOS" and rollback:
            item["raw_output"] += (
                f"\nRollback verified: all {len(expected)} post-probe fingerprints match the restored manifest "
                "and pre-probe fingerprints. Changed inside the transaction: "
                + ", ".join(rollback["changed_inside"]) + ". See m2-chaos-rollback.json for all three measurements.")
    provenance = {
        "mode": "restored synthetic row state" if restored_snapshot else "restore unverified",
        "run_id": manifest["run_id"],
        "snapshot_project_id": str(source_project["id"]) if source_project else None,
        "snapshot_project_name": source_project["name"] if source_project else None,
        "snapshot_artifact_version": expected.get("artifact_version") if restored_snapshot else None,
        "snapshot_pin_count": expected.get("stage_model_pin", {}).get("rows") if restored_snapshot else None,
        "snapshot_gate_def_count": expected.get("gate_def", {}).get("rows") if restored_snapshot else None,
        "snapshot_sql_sha256": manifest.get("sql_sha256") if restored_snapshot else None,
        "snapshot_manifest_sha256": sha256_text(manifest_text) if restored_snapshot else None,
        "canary_capture_sha256": sha256_text(capture_text) if capture_text is not None else None,
        "canary_trace_sha256": {sid: sha256_text(text) for sid, text in trace_payloads.items()},
        "chaos_rollback_sha256": (sha256_text(json.dumps(rollback, indent=2, sort_keys=True) + "\n")
                                  if rollback else None),
        "raw_gate_output_sha256": {item["id"]: sha256_text(item["raw_output"]) for item in items},
        "structured_gate_results": producer_results,
        "origins": {item["id"]: item["raw_output"].split("\n", 1)[0].removeprefix("evidence origin: ")
                    for item in items},
    }
    if restored_snapshot and (not manifest.get("sql_sha256") or "\r" in manifest_text):
        raise BundleError("restored manifest must carry the SQL digest and be UTF-8/LF")
    recorded_rows = {row["gate"]: row for row in rows}
    try:
        scope_commit = str(tree["commit"]) if tree.get("working_tree_clean") else None
        scope, scope_hash = m2_scope.load(root_path, commit=scope_commit)
    except m2_scope.ScopeError as exc:
        raise BundleError(str(exc)) from exc
    fixture_only = scope["provider_id"]
    provenance["c02_scope_policy_sha256"] = scope_hash
    try:
        allowlist = {str(entry["provider"]) for entry in activation.entries_at(root_path, str(tree["commit"]))
                     if entry.get("provider")}
    except activation.ActivationRefused:
        allowlist = None
    provider_rows = any(db.scalar(conn, statement, (fixture_only,)) for statement in (
        "SELECT count(*) FROM provider WHERE id=%s",
        "SELECT count(*) FROM model_registry WHERE provider_id=%s",
        "SELECT count(*) FROM provider_terms WHERE provider_id=%s",
    ))
    fixture_exclusion = (fixture_only in adapters.implemented() and not provider_rows
                         and allowlist is not None and fixture_only not in allowlist)
    if fixture_exclusion:
        provenance["fixture_only_provider"] = {
            "id": fixture_only,
            "basis": "Replay only: no provider, model or terms row and no committed activation.",
            "guard_test": scope["guard_test"],
            "first_live_use": scope["first_live_use"],
            "approval_token": scope["approval_token"],
        }
    provider_ids = {p["id"] for p in db.q(conn, "SELECT id FROM provider")}
    local = sorted(p for p in provider_ids if p.startswith("local-"))
    network = (provider_ids - set(local)) | set(adapters.implemented()) | (allowlist or set())
    if fixture_exclusion:
        network.discard(fixture_only)
    reviewed: list[str] = []
    pending: list[str] = []
    if allowlist is None:
        pending.append("the committed provider allowlist is not readable")
    if not fixture_exclusion and fixture_only in adapters.implemented():
        pending.append(f"{fixture_only}: fixture-only exclusion no longer proven; review the changed scope")
    for provider in sorted(network):
        if provider not in provider_ids:
            pending.append(f"{provider}: no registry/terms row (adapter replay is separate)")
            continue
        try:
            terms.assert_usable(conn, provider, on=date.today(), root=root_path)
        except terms.TermsRefused as refused:
            pending.append(f"{provider}: {refused}")
        else:
            reviewed.append(provider)
    c02 = {"status": "blocked" if pending else "done", "reason": "; ".join(pending),
                 "evidence": (f"Current network terms gate passes: {', '.join(reviewed) or 'none'}. "
                           f"Local-only slots (no external terms claim): {', '.join(local) or 'none'}. "
                           "See section 9 for terms rows, dates and source URLs. "
                           + (f"{fixture_only} explicitly excluded: replay only; see the first-live-use "
                              "prerequisite and refusal test in section 9." if fixture_exclusion else ""))}
    provenance["c02_provider_terms"] = c02
    gate_for_item = {gate["checklist"]: gate["id"] for gate in gate_set()["gates"]}
    checklist = [dict(entry) for entry in checklist]
    for entry in checklist:
        gate_id = gate_for_item.get(entry["id"])
        if entry["id"] == "M2-04" and gate_id in recorded_rows:
            row = recorded_rows[gate_id]
            entry.update(status="done" if row["status"] == "pass" else "blocked",
                         reason="" if row["status"] == "pass" else "the sampled quota row did not pass",
                         evidence="M2-QUOTA: estimated cohort only; exclusions and tolerance IDs in the row. "
                                  "No all-attempt or live provider reconciliation claim.")
        elif entry["id"] == "M2-C04":
            entry.update(status="done", reason="", evidence=(
                f"CI run {battery['run_id']}: {len(battery['gates'])} checks passed at {battery['commit']}"))
        elif entry["id"] == "M2-C02":
            entry.update(c02)
        elif gate_id and gate_id in recorded_rows:
            pass_row = recorded_rows[gate_id]["status"] == "pass"
            entry.update(status="done" if pass_row else "blocked",
                         reason="" if pass_row else "the gate row did not pass",
                         evidence=f"{gate_id}: see the attached gate row and its source")

    ensure_stage_def(conn)
    _ensure_pins(conn)
    project = project_for(conn)
    stage = projects.stage_row(conn, project["id"], STAGE_KEY)
    if stage["state"] in ("pending", "invalidated"):
        stage = state.transition(conn, stage, "ready", actor="operator",
                                 reason="M2 gate: the tree is frozen and the battery has run")
    if stage["state"] == "ready":
        stage = state.transition(conn, stage, "authoring", actor="operator",
                                 reason="the M2 gate stage writes its rows")
    if stage["state"] != "authoring":
        raise BundleError(f"{STAGE_KEY} is {stage['state']}; the rows are written from authoring")

    pin = registry_mod.model_pin(conn, STAGE_KEY, "author")
    if pin is None:
        raise BundleError(f"no author model is pinned for {STAGE_KEY}, so no attempt can be opened")
    attempt, _created = attempts.get_or_create(
        conn, stage=stage, kind="author", inner_index=stage["inner_repairs_used"], pin=pin,
        prompt_hash=sha256_text(json.dumps(
            {"stage": STAGE_KEY, "round": stage["outer_round"], "tree": tree["tree_sha256"],
             "gates": sorted(row["gate"] for row in rows)}, sort_keys=True)),
        input_bundle_hash=tree["tree_sha256"], input_version_ids=[],
    )
    output = {"checklist": checklist, "asks": asks}
    version = selfbundle._version(
        conn, store, project_id=project["id"], logical_name=f"{STAGE_KEY}/agent_output.json",
        content=json.dumps(output, indent=2, sort_keys=True), attempt_id=attempt["id"])
    output_ids = [version["id"]]
    for name, content in (
            ("source_tree.json", json.dumps(tree, indent=2, sort_keys=True) + "\n"),
            ("m1-battery-record.json", json.dumps(battery, indent=2, sort_keys=True) + "\n"),
            ("m2-checklist.json", json.dumps(checklist, indent=2, sort_keys=True) + "\n"),
            ("m2-provenance.json", json.dumps(provenance, indent=2, sort_keys=True) + "\n"),
            ("m2-asks.json", json.dumps(asks, indent=2, sort_keys=True) + "\n")):
        doc = selfbundle._version(conn, store, project_id=project["id"],
                                  logical_name=f"{STAGE_KEY}/{name}", content=content,
                                  attempt_id=attempt["id"])
        output_ids.append(doc["id"])
    if restored_snapshot:
        doc = selfbundle._version(conn, store, project_id=project["id"],
                                  logical_name=f"{STAGE_KEY}/m2-row-state.json", content=manifest_text,
                                  attempt_id=attempt["id"])
        output_ids.append(doc["id"])
    if capture_text is not None:
        doc = selfbundle._version(conn, store, project_id=project["id"],
                                  logical_name=f"{STAGE_KEY}/m2-canary-capture.json", content=capture_text,
                                  attempt_id=attempt["id"])
        output_ids.append(doc["id"])
    for sid, text in sorted(trace_payloads.items()):
        doc = selfbundle._version(conn, store, project_id=project["id"],
                                  logical_name=f"{STAGE_KEY}/m2-canary-{sid}.trace", content=text,
                                  attempt_id=attempt["id"])
        output_ids.append(doc["id"])
    if rollback:
        doc = selfbundle._version(conn, store, project_id=project["id"],
                                  logical_name=f"{STAGE_KEY}/m2-chaos-rollback.json",
                                  content=json.dumps(rollback, indent=2, sort_keys=True) + "\n",
                                  attempt_id=attempt["id"])
        output_ids.append(doc["id"])
    attempts.finish(conn, attempt["id"], status="ok", output_version_ids=output_ids,
                    serving_transport="stub")
    selfbundle.record_evidence(conn, store, attempt["id"],
                               items,
                               tree["tree_sha256"], stage_key=STAGE_KEY)
    stage = projects.stage_row(conn, project["id"], STAGE_KEY)
    stage = state.transition(conn, stage, "gating", actor="orchestrator",
                             reason="the nine rows are recorded")
    bundle = bundles.create_bundle(conn, stage, store, expected_tree_hash=tree["tree_sha256"])
    state.transition(conn, stage, "in_review", actor="orchestrator",
                     reason=f"gates recorded for round {stage['outer_round']}")
    return {"bundle": bundle, "tree": tree, "attempt": attempt, "project": project}
