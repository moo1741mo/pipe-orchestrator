"""The M2 gate stage: the machine's own stage for signing the router and the routed call.

It is created here rather than seeded from the catalog, for the same reason the M1 gate stage is:
it is the machine's own stage and not a client pipeline stage, so a client project must not grow a
row for it.

The gate set is a fixture rather than a list in code, so a bundle's table can be compared with a
file the caller cannot influence. The bake-off is deliberately not one of the eight gates: it is a
measurement of a model against a task set that is still under the recorded 20-task minimum, and a
row built on it would say "this model is good enough" while the sample says nothing of the kind.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psycopg

from . import attempts, db, paths, projects, registry
from .selfbundle import BundleError

STAGE_KEY = "m2_gate"
PROJECT_NAME = "pipe-orchestrator-m2"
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
    moment = datetime.now(timezone.utc).isoformat()
    items: list[dict[str, Any]] = []
    for row in rows:
        if str(row.get("source") or "") not in ("state", "tree", "capture"):
            raise BundleError(
                f"{row.get('gate')} names no source for its numbers: a row whose numbers cannot be "
                "traced to the run's state, the tree or the run's capture is not recordable")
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


def build(conn: psycopg.Connection, store: Any, *, rows: list[dict[str, Any]],
          checklist: list[dict[str, Any]],
          asks: list[str], root: Path | None = None,
          tool_version: str = "m2-gate") -> dict[str, Any]:
    """Write the eight rows for the frozen tree and produce the bundle that names its own commit.

    The path is the M1 gate stage's path, not a second one: an attempt for the stage, the evidence
    recorded against the tree hash the bundle claims, then the bundle. The row builders fill the
    rows; this function is what turns rows into a signed artifact, so a milestone is not held
    together by a script that exists for one night.

    Two refusals are inherited rather than reimplemented: selfbundle.record_evidence refuses a row
    whose source tree is not this tree, and bundles.check_evidence refuses a bundle whose gate set,
    versions or tree disagree with the fixture and with the artifact.
    """
    from . import bundles, selfbundle, state
    from . import registry as registry_mod
    from .hashing import sha256_text

    root_path = Path(root) if root is not None else paths.ROOT
    tree = selfbundle.source_tree(root_path)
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
            ("m2-checklist.json", json.dumps(checklist, indent=2, sort_keys=True) + "\n"),
            ("m2-asks.json", json.dumps(asks, indent=2, sort_keys=True) + "\n")):
        doc = selfbundle._version(conn, store, project_id=project["id"],
                                  logical_name=f"{STAGE_KEY}/{name}", content=content,
                                  attempt_id=attempt["id"])
        output_ids.append(doc["id"])
    attempts.finish(conn, attempt["id"], status="ok", output_version_ids=output_ids,
                    serving_transport="stub")
    selfbundle.record_evidence(conn, store, attempt["id"],
                               _evidence(rows, tree_hash=tree["tree_sha256"],
                                         tool_version=tool_version),
                               tree["tree_sha256"], stage_key=STAGE_KEY)
    stage = projects.stage_row(conn, project["id"], STAGE_KEY)
    stage = state.transition(conn, stage, "gating", actor="orchestrator",
                             reason="the eight rows are recorded")
    bundle = bundles.create_bundle(conn, stage, store, expected_tree_hash=tree["tree_sha256"])
    state.transition(conn, stage, "in_review", actor="orchestrator",
                     reason=f"gates recorded for round {stage['outer_round']}")
    return {"bundle": bundle, "tree": tree, "attempt": attempt, "project": project}
