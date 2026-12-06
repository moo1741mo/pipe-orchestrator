#!/usr/bin/env python3
"""Prepare a real database for the plan 4.4 human takeover, and dump the record afterwards.

Two modes, both against the same on-disk database (``var/pg``):

  prepare   build the machine's own history: migrate, seed, create the project and its
            m1_gate stage, walk the four recorded reviews so the stage really reaches
            ``escalated``, and write the before snapshot. It does not record the takeover:
            that is written by the operator's own command,
            ``pipe stage takeover``, so the record exists as a transition an operator made
            and not as something a script set.

  evidence  read the database back and write var/delta/evidence/D-takeover.txt: the
            before and after stage rows, the audit row the takeover wrote, the reviews the
            stage stands on, and the state machine's own record of the edge it used.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import psycopg  # noqa: E402
from psycopg.conninfo import make_conninfo  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402

from pipe import db, migrate, projects, registry, selfbundle, state  # noqa: E402

DB_NAME = "pipe_takeover"
BEFORE = ROOT / "var" / "delta" / "evidence" / "takeover-before.json"


def server_uri(pg_dir: Path) -> str:
    import pgserver

    pg_dir.mkdir(parents=True, exist_ok=True)
    # cleanup_mode None: the server keeps running after this process exits, so the operator's
    # own ``pipe stage takeover`` command (a second process) can write to the same database
    return pgserver.get_server(str(pg_dir), cleanup_mode=None).get_uri()


def connect(uri: str, *, create: bool) -> psycopg.Connection:
    if create:
        with psycopg.connect(uri, autocommit=True) as admin:
            if not admin.execute("SELECT 1 FROM pg_database WHERE datname = %s",
                                 (DB_NAME,)).fetchone():
                admin.execute(f'CREATE DATABASE "{DB_NAME}"')
    dsn = make_conninfo(uri, dbname=DB_NAME)
    conn = psycopg.connect(dsn, row_factory=dict_row, autocommit=True)
    db.configure(conn)
    return conn


def prepare(uri: str) -> dict[str, Any]:
    conn = connect(uri, create=True)
    migrate.up(conn)
    registry.seed(conn)
    selfbundle.ensure_stage_def(conn)
    project = selfbundle.project_for(conn)
    changelog = json.loads((ROOT / "fixtures" / "m1_changelog.json").read_text(encoding="utf-8"))
    stage = projects.stage_row(conn, project["id"], selfbundle.STAGE_KEY)
    if stage["state"] != "human_takeover":
        stage = selfbundle.walk_review_history(conn, stage, changelog)
    snapshot = {
        "project": project["name"],
        "stage": stage["stage_key"],
        "state": stage["state"],
        "escalation_level": stage["escalation_level"],
        "outer_round": stage["outer_round"],
        "max_outer_rounds": stage["max_outer_rounds"],
        "reviews": db.q(conn, "SELECT outer_round, reviewer, verdict, evidence_ref FROM review "
                              "WHERE stage_id = %s ORDER BY outer_round", (stage["id"],)),
        "dsn": make_conninfo(uri, dbname=DB_NAME),
    }
    BEFORE.parent.mkdir(parents=True, exist_ok=True)
    BEFORE.write_text(json.dumps(snapshot, indent=2, sort_keys=True, default=str) + "\n",
                      encoding="utf-8")
    return snapshot


def evidence(uri: str, out: Path) -> str:
    conn = connect(uri, create=False)
    project = selfbundle.project_for(conn)
    stage = projects.stage_row(conn, project["id"], selfbundle.STAGE_KEY)
    before = json.loads(BEFORE.read_text(encoding="utf-8"))
    event = db.q1(conn, "SELECT id, ts, actor, type, payload_json FROM event_log "
                        "WHERE stage_id = %s AND type = 'stage.human_takeover' "
                        "ORDER BY id DESC LIMIT 1", (stage["id"],))
    transitions = db.q(conn, "SELECT id, ts, actor, type, payload_json FROM event_log "
                             "WHERE stage_id = %s AND type = 'stage.transition' "
                             "ORDER BY id", (stage["id"],))
    lines = [
        "PLAN 4.4 LEVEL 2 HUMAN TAKEOVER, RECORDED THROUGH THE STATE MACHINE",
        f"database: {before['dsn']}  (kept on disk under var/pg)",
        f"project: {before['project']}   stage: {before['stage']}",
        "",
        "state before:  " + json.dumps({k: before[k] for k in
                                        ("state", "escalation_level", "outer_round")}, sort_keys=True),
        "state after:   " + json.dumps({"state": stage["state"],
                                        "escalation_level": stage["escalation_level"],
                                        "outer_round": stage["outer_round"]}, sort_keys=True),
        "",
        "the edge the machine allows (src/pipe/state.py ALLOWED):",
        f"  escalated -> {sorted(state.ALLOWED['escalated'])}",
        "  escalation_level for human_takeover: 2",
        "",
        "the reviews the stage stands on:",
        json.dumps(before["reviews"], indent=2, sort_keys=True, default=str),
        "",
        "the audit row the takeover wrote (event_log):",
        json.dumps(event, indent=2, sort_keys=True, default=str),
        "",
        "every transition this stage made, in order (event_log, type=stage.transition):",
        json.dumps([{"id": row["id"], "ts": row["ts"].isoformat(), "actor": row["actor"],
                     "from": row["payload_json"].get("from"), "to": row["payload_json"].get("to"),
                     "reason": row["payload_json"].get("reason")} for row in transitions],
                   indent=2, sort_keys=True),
        "",
    ]
    text = "\n".join(lines)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text + "\n", encoding="utf-8")
    return text


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["prepare", "evidence"])
    parser.add_argument("--pg-dir", default=str(ROOT / "var" / "pg"))
    parser.add_argument("--out", default=str(ROOT / "var" / "delta" / "evidence" / "D-takeover.txt"))
    args = parser.parse_args()
    uri = server_uri(Path(args.pg_dir))
    if args.mode == "prepare":
        print(json.dumps(prepare(uri), indent=2, sort_keys=True, default=str))
        return 0
    print(evidence(uri, Path(args.out)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
