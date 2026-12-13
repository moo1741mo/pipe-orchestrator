"""Paper run: the golden project through all nine stages with stub agents.

This is the M1 definition-of-done driver. It runs each stage, records the scripted
review verdict, records the approval a real operator would collect, and leaves a
correctly formatted bundle for every stage on disk.
"""
from __future__ import annotations

from typing import Any

import psycopg

from . import projects, review, runner
from .store import ArtifactStore
from .stubs import StubAgents

MAX_LOOPS_PER_STAGE = 12


def run_paper(conn: psycopg.Connection, store: ArtifactStore, project_ref: str,
              stubs: StubAgents | None = None, outdir: str | None = None,
              serve_with: str | None = None) -> dict[str, Any]:
    stubs = stubs or StubAgents()
    project = projects.require_project(conn, project_ref)
    log: list[dict[str, Any]] = []
    bundles_written: list[dict[str, Any]] = []

    for stage_row in projects.stages(conn, project["id"]):
        key = stage_row["stage_key"]
        script = stubs.review_script(key)
        loops = 0
        while True:
            loops += 1
            if loops > MAX_LOOPS_PER_STAGE:
                raise RuntimeError(f"paper run stuck on stage {key}")
            stage = projects.stage_row(conn, project["id"], key)
            if stage["state"] == "approved":
                log.append({"stage": key, "action": "approved"})
                break
            if stage["state"] in ("escalated", "human_takeover", "rerun_on_higher_tier"):
                log.append({"stage": key, "action": stage["state"]})
                return {"project": project["name"], "completed": False, "log": log,
                        "bundles": bundles_written, "stopped_at": key}
            if stage["state"] in ("pending", "ready", "repairing", "gating", "invalidated"):
                result = runner.run_stage(conn, store, project["name"], key, stubs=stubs,
                                          outdir=outdir, serve_with=serve_with, replay_gates_for_test=True)
                log.append({"stage": key, "action": "run", "state": result["state"],
                            "bundle": result["bundle_path"], "inner_repairs_used": result["inner_repairs_used"]})
                bundles_written.append({"stage": key, "path": result["bundle_path"],
                                        "hash": result["bundle_hash"], "tokens": result["tokens"]})
                continue
            if stage["state"] == "in_review":
                index = min(stage["outer_round"] - 1, len(script) - 1)
                step = script[index]
                outcome = review.record_review(conn, store, stage, verdict=step["verdict"],
                                               defects=step.get("defects", []))
                log.append({"stage": key, "action": "review", "verdict": step["verdict"],
                            "state": outcome["state"]})
                continue
            if stage["state"] == "awaiting_approval":
                outcome = review.record_approval(
                    conn, stage, store,
                    approver=f"paper-run-{stage['approval_role']}",
                    role=stage["approval_role"],
                    evidence_ref=f"paper-run:synthetic-{key}-approval",
                    comment="synthetic paper run; not a real client approval",
                )
                log.append({"stage": key, "action": "approve", "role": stage["approval_role"],
                            "state": outcome["state"]})
                continue
            raise RuntimeError(f"paper run does not know how to handle {key}={stage['state']}")

    return {"project": project["name"], "completed": True, "log": log, "bundles": bundles_written}


# The briefs a paper or test project is given. They are labelled as test input in their own text, and
# they live here so the golden bundles and the tests are made from the same words.
GOLDEN_BRIEFS = {
    "intake": "SYNTHETIC TEST BRIEF: a members-and-records sample app for tests only.",
    "design": "SYNTHETIC TEST BRIEF: a sample design brief for tests only.",
}
