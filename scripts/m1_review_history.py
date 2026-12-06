#!/usr/bin/env python3
"""Record the four reviews the m1_gate stage answered and walk it to escalated (D-32).

Round 1 and round 2 failed, round 3 escalated at the round limit, and round 4 is the
review the hand-fixed delta answers. The verdicts come from fixtures/m1_review_history.json
and every row names the verdict file it was read from. The walk uses only edges the state
machine already allows; the stage ends in escalated, which is where a hand fix starts.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pipe import db, migrate, projects, registry, selfbundle  # noqa: E402


def main() -> int:
    dsn = os.environ.get("PIPE_DSN")
    if not dsn:
        import pgserver

        dsn = pgserver.get_server("/tmp/pipe-m1-history-pg").get_uri()
    changelog = json.loads((ROOT / "fixtures" / "m1_changelog.json").read_text(encoding="utf-8"))
    with db.Database(dsn).autocommit() as conn:
        migrate.up(conn)
        registry.seed(conn)
        selfbundle.ensure_stage_def(conn)
        project = selfbundle.project_for(conn)
        stage = projects.stage_row(conn, project["id"], selfbundle.STAGE_KEY)
        final = selfbundle.walk_review_history(conn, stage, changelog)
        rows = db.q(
            conn,
            "SELECT outer_round, reviewer, verdict, evidence_ref, bundle_id FROM review"
            " ORDER BY outer_round",
        )
        defects = db.scalar(conn, "SELECT count(*) FROM defect")
        transitions = db.q(
            conn,
            "SELECT payload_json FROM event_log WHERE type = 'stage.transition' ORDER BY id",
        )
    print(f"stage {selfbundle.STAGE_KEY}: state {final['state']}, outer_round {final['outer_round']}")
    for row in rows:
        print(f"round {row['outer_round']}: {row['verdict']:<8} by {row['reviewer']} "
              f"evidence {row['evidence_ref']} bundle {row['bundle_id']}")
    print(f"defect rows: {defects}")
    print("transitions:")
    for row in transitions:
        payload = row["payload_json"]
        print(f"  {payload.get('from', '?')} -> {payload.get('to', '?')}: {payload.get('reason', '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
