"""The ``pipe`` command line (plan section 2.5)."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import psycopg
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import (
    bundles,
    changes,
    db,
    events,
    gate_plans,
    gates,
    migrate,
    paperrun,
    paths,
    policy,
    projects,
    registry,
    repair,
    review,
    runner,
    state,
)
from .store import ArtifactStore
from .stubs import StubAgents

DEFAULT_DSN = "postgresql://postgres:@/pipe?host=/tmp"


def _store() -> ArtifactStore:
    return ArtifactStore(paths.store_dir())


def _print_table(rows: list[dict[str, Any]], columns: list[str]) -> None:
    widths = {c: max([len(c)] + [len(str(r.get(c, ""))) for r in rows]) for c in columns}
    print("  ".join(c.ljust(widths[c]) for c in columns))
    for row in rows:
        print("  ".join(str(row.get(c, "")).ljust(widths[c]) for c in columns))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pipe", description="Release 1 orchestrator core (M1)")
    parser.add_argument("--dsn", default=os.environ.get("PIPE_DSN", DEFAULT_DSN))
    sub = parser.add_subparsers(dest="command", required=True)

    db_parser = sub.add_parser("db", help="database migrations")
    db_sub = db_parser.add_subparsers(dest="db_command", required=True)
    for name in ("up", "down", "status"):
        cmd = db_sub.add_parser(name)
        if name == "down":
            cmd.add_argument("--steps", type=int, default=1)

    reg = sub.add_parser("registry", help="seed registry and catalog")
    reg_sub = reg.add_subparsers(dest="registry_command", required=True)
    reg_sub.add_parser("seed")

    project = sub.add_parser("project", help="projects")
    project_sub = project.add_subparsers(dest="project_command", required=True)
    create = project_sub.add_parser("create")
    create.add_argument("--name", required=True)
    create.add_argument("--class", dest="data_class", required=True,
                        choices=["synthetic", "public", "confidential"])
    create.add_argument("--fe", required=True)
    create.add_argument("--be", required=True)

    brief_cmd = project_sub.add_parser("brief", help="register a new version of a project's brief")
    brief_cmd.add_argument("project")
    brief_cmd.add_argument("--name", required=True, choices=["intake", "design"])
    brief_cmd.add_argument("--file", required=True)

    run = sub.add_parser("run", help="run one stage")
    run.add_argument("project")
    run.add_argument("stage")
    run.add_argument("--out", default=None)
    run.add_argument("--serve-with", dest="serve_with", default=None, choices=["browser"],
                     help="serve this stage from the browser worker instead of the pinned provider; "
                          "named, never inferred, and it is not a fallback")

    status = sub.add_parser("status", help="project status")
    status.add_argument("project")

    bundle = sub.add_parser("bundle", help="render the current review bundle")
    bundle.add_argument("project")
    bundle.add_argument("stage")
    bundle.add_argument("--out", default=None)

    rv = sub.add_parser("review", help="reviews")
    rv_sub = rv.add_subparsers(dest="review_command", required=True)
    record = rv_sub.add_parser("record")
    record.add_argument("project")
    record.add_argument("stage")
    record.add_argument("--verdict", required=True, choices=["pass", "fail", "escalate"])
    record.add_argument("--render", default=None, help="exact render hash required for M2")
    record.add_argument("--evidence", default="", help="reference to the review evidence")
    record.add_argument("--defects", default=None, help="JSON file with a list of defects")
    record.add_argument("--reviewer", default="critic", choices=["critic", "claude", "human"])

    stage_parser = sub.add_parser("stage", help="stage state")
    stage_sub = stage_parser.add_subparsers(dest="stage_command", required=True)
    takeover = stage_sub.add_parser("takeover", help="record the plan 4.4 level-2 human takeover")
    takeover.add_argument("project")
    takeover.add_argument("stage")
    takeover.add_argument("--by", required=True, help="the person taking the stage over")
    takeover.add_argument("--decision", required=True, choices=sorted(state.TAKEOVER_DECISIONS))
    takeover.add_argument("--evidence", required=True,
                          help="where the decision was given, for example telegram:<message id>")
    takeover.add_argument("--authorizes", action="append", default=[],
                          help="what the takeover authorizes; repeat for each item")
    takeover.add_argument("--note", default="")

    approve = sub.add_parser("approve", help="record an approval")
    approve.add_argument("project")
    approve.add_argument("stage")
    approve.add_argument("--by", required=True)
    approve.add_argument("--role", required=True,
                         choices=["client", "owner", "human_reviewer", "automated_reviewer"])
    approve.add_argument("--evidence", required=True)
    approve.add_argument("--comment", default="")
    approve.add_argument("--render", default=None, help="exact render hash required for M2")
    approve.add_argument("--bundle", default=None, help="bundle hash the approval is for")

    artifact = sub.add_parser("artifact", help="artifacts")
    artifact_sub = artifact.add_subparsers(dest="artifact_command", required=True)
    edit = artifact_sub.add_parser("edit")
    edit.add_argument("project")
    edit.add_argument("--name", required=True, help="logical artifact name")
    edit.add_argument("--file", required=True, help="path to the new content")

    verdict = rv_sub.add_parser("verdict", help="record a reviewer's verdict artifact")
    verdict.add_argument("project")
    verdict.add_argument("stage")
    verdict.add_argument("--reviewer", required=True)
    verdict.add_argument("--verdict", required=True, choices=["pass", "fail", "escalate"])
    verdict.add_argument("--file", required=True)
    verdict.add_argument("--note", default="")

    brief = sub.add_parser("repair-brief", help="write the repair brief for the last failing review")
    brief.add_argument("project")
    brief.add_argument("stage")

    waive = sub.add_parser("waive", help="waivers")
    waive_sub = waive.add_subparsers(dest="waive_command", required=True)
    waive_add = waive_sub.add_parser("add")
    waive_add.add_argument("project")
    waive_add.add_argument("--fingerprint", required=True)
    waive_add.add_argument("--reason", required=True)
    waive_add.add_argument("--approver", required=True)
    waive_add.add_argument("--expires", required=True, help="YYYY-MM-DD")

    cr = sub.add_parser("change-request", help="change requests")
    cr_sub = cr.add_subparsers(dest="cr_command", required=True)
    cr_add = cr_sub.add_parser("add")
    cr_add.add_argument("project")
    cr_add.add_argument("--origin", required=True)
    cr_add.add_argument("--text", required=True)
    cr_decide = cr_sub.add_parser("decide")
    cr_decide.add_argument("change_request_id")
    cr_decide.add_argument("--decision", required=True, choices=["loop_back", "new_project", "rejected"])
    cr_decide.add_argument("--by", required=True)

    paper = sub.add_parser("paper-run", help="golden project through all nine stages (stub agents)")
    paper.add_argument("project")
    paper.add_argument("--out", default=None)
    paper.add_argument("--serve-with", dest="serve_with", default=None, choices=["browser"],
                       help="serve every stage from the browser worker instead of the pinned "
                            "provider; named, never inferred, and it is not a fallback")

    pol = sub.add_parser("policy", help="owner-only policy changes (plan rule 9)")
    pol_sub = pol.add_subparsers(dest="policy_command", required=True)
    for name, help_text in (
        ("set-provider-classes", "change which data classes a provider may see"),
        ("set-provider-status", "enable or disable a provider"),
        ("set-pack-certification", "record a pack's certification"),
        ("set-stage-limits", "change a stage's approval rule or loop budgets"),
        ("set-model-terms", "record a fresh reading of a model's own terms"),
    ):
        sub_command = pol_sub.add_parser(name, help=help_text)
        if name == "set-provider-classes":
            sub_command.add_argument("provider")
            sub_command.add_argument("--classes", required=True,
                                     help="comma-separated data classes")
        elif name == "set-provider-status":
            sub_command.add_argument("provider")
            sub_command.add_argument("status", choices=list(policy.PROVIDER_STATUSES))
        elif name == "set-pack-certification":
            sub_command.add_argument("pack")
            sub_command.add_argument("status", choices=list(policy.PACK_STATUSES))
            sub_command.add_argument("--certified-at", default=None)
        elif name == "set-model-terms":
            sub_command.add_argument("model")
            sub_command.add_argument("--reference", required=True,
                                     help="the clause, as it was read")
            sub_command.add_argument("--source", required=True,
                                     help="the page it was read from")
            sub_command.add_argument("--checked-on", required=True, help="YYYY-MM-DD")
        else:
            sub_command.add_argument("stage")
            sub_command.add_argument("--needs-approval", dest="needs_approval",
                                     action="store_true", default=None)
            sub_command.add_argument("--no-needs-approval", dest="needs_approval",
                                     action="store_false", default=None)
            sub_command.add_argument("--approval-role", default=None,
                                     choices=["client", "owner", "human_reviewer",
                                              "automated_reviewer"])
            sub_command.add_argument("--max-inner-repairs", type=int, default=None)
            sub_command.add_argument("--max-outer-rounds", type=int, default=None)
        sub_command.add_argument("--owner", required=True, help="who made this decision")
        sub_command.add_argument("--reason", required=True, help="why, in writing")

    ev = sub.add_parser("events", help="recent audit events")
    ev.add_argument("project")
    ev.add_argument("--limit", type=int, default=20)
    return parser


def _run_policy(args: argparse.Namespace, database: db.Database) -> int:
    """The five owner commands, one entry point (D-40a).

    Each one takes the owner and a written reason, writes the change and leaves an audit
    event. A refused change (no owner, no reason, an unknown value) exits non-zero with
    the reason on stderr, so a runbook step can be run as a script.
    """
    try:
        with database.autocommit() as conn:
            if args.policy_command == "set-provider-classes":
                classes = [item.strip() for item in args.classes.split(",") if item.strip()]
                result = policy.set_provider_classes(conn, args.provider, classes,
                                                     owner=args.owner, reason=args.reason)
            elif args.policy_command == "set-provider-status":
                result = policy.set_provider_status(conn, args.provider, args.status,
                                                    owner=args.owner, reason=args.reason)
            elif args.policy_command == "set-pack-certification":
                result = policy.set_pack_certification(conn, args.pack, args.status,
                                                       certified_at=args.certified_at,
                                                       owner=args.owner, reason=args.reason)
            elif args.policy_command == "set-model-terms":
                result = policy.set_model_terms(conn, args.model, reference=args.reference,
                                                source=args.source, checked_on=args.checked_on,
                                                owner=args.owner, reason=args.reason)
            else:
                current = registry.stage_def(conn, args.stage)
                result = policy.set_stage_limits(
                    conn, args.stage,
                    needs_approval=(current["needs_approval"] if args.needs_approval is None
                                    else args.needs_approval),
                    approval_role=(args.approval_role if args.approval_role is not None
                                   else current["approval_role"]),
                    max_inner_repairs=(current["max_inner_repairs"] if args.max_inner_repairs is None
                                       else args.max_inner_repairs),
                    max_outer_rounds=(current["max_outer_rounds"] if args.max_outer_rounds is None
                                      else args.max_outer_rounds),
                    owner=args.owner, reason=args.reason)
    except policy.PolicyError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


def _tool_version() -> str:
    """The interpreter version the gates record, read the same way the sandbox reports it.

    The sandbox's own `tool_version` is the interpreter it launched, so asking the same interpreter here
    gives the same string without needing a sandbox to answer a question about the host.
    """
    result = subprocess.run(["/usr/bin/python3", "-I", "-B", "--version"], capture_output=True, text=True,
                            check=False)
    if result.returncode != 0:
        raise SystemExit(f"cannot read the interpreter version: {result.stderr.strip()}")
    version: str = result.stdout.strip().lower()
    return version


def _live_plan(conn: psycopg.Connection, store: ArtifactStore, project_ref: str,
               stage_key: str) -> Callable[[dict[str, Any]], Any]:
    """The plan callback the production run path hands to ``run_stage``.

    The runner calls the callback once per attempt; the plan depends on the stage's artifacts, the approved
    predecessor's artifacts and the tool version, so it is assembled per attempt from what is on disk at
    that moment rather than cached across attempts that may have written new artifacts.
    """
    version = _tool_version()

    def build(attempt: dict[str, Any]) -> Any:
        project = projects.require_project(conn, project_ref)
        stage = projects.stage_row(conn, project["id"], stage_key)
        return gate_plans.plan_for_attempt(conn, store, stage, tool_version=version)

    return build


def main(argv: list[str] | None = None, *, replay_gates_for_test: bool = False) -> int:
    args = build_parser().parse_args(argv)
    database = db.Database(args.dsn)
    store = _store()

    if args.command == "db":
        # Autocommit, not one outer transaction: migrate.up wraps each migration in its own
        # transaction, and PostgreSQL will not let a later transaction use an enum value an
        # earlier one added until that one has committed. Inside an outer transaction those
        # inner blocks are savepoints, so 0007's added values are invisible to 0008 and a fresh
        # database cannot be built at all. Each migration still commits on its own.
        with database.autocommit() as conn:
            if args.db_command == "up":
                print("applied:", migrate.up(conn) or "nothing to do")
            elif args.db_command == "down":
                print("reverted:", migrate.down(conn, steps=args.steps) or "nothing to do")
            else:
                _print_table(migrate.status(conn), ["version", "name", "state"])
        return 0

    if args.command == "policy":
        return _run_policy(args, database)

    if args.command == "registry":
        with database.transaction() as conn:
            counts = registry.seed(conn)
        print("seeded:", json.dumps(counts, sort_keys=True))
        return 0

    if args.command == "project" and args.project_command == "brief":
        with database.autocommit() as conn:
            row = projects.register_brief(conn, store, projects.require_project(conn, args.project)["id"],
                                          args.name, Path(args.file).read_text(encoding="utf-8"))
        print(f"registered {args.name} brief v{row['version_no']} sha256 {row['content_hash']}")
        return 0

    if args.command == "project":
        with database.transaction() as conn:
            project = projects.create_project(
                conn, name=args.name, data_class=args.data_class,
                frontend_pack_id=args.fe, backend_pack_id=args.be,
            )
        print(f"created project {project['name']} ({project['id']}) class={project['data_class']}")
        return 0

    if args.command == "run":
        with database.autocommit() as conn:
            if replay_gates_for_test:
                result = runner.run_stage(conn, store, args.project, args.stage, outdir=args.out,
                                          serve_with=args.serve_with, replay_gates_for_test=True)
            else:
                # The production path: the plan is assembled from the store and the approved predecessor,
                # so a stage run outside the tests gates real artifacts rather than a test's copy of them.
                result = runner.run_stage(
                    conn, store, args.project, args.stage, outdir=args.out, serve_with=args.serve_with,
                    gate_plan=_live_plan(conn, store, args.project, args.stage))
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0

    if args.command == "status":
        with database.connection() as conn:
            project = projects.require_project(conn, args.project)
            report = projects.status(conn, project)
        print(f"project {report['project']['name']} ({report['project']['data_class']}) "
              f"packs {report['project']['frontend_pack_id']} + {report['project']['backend_pack_id']}")
        _print_table(report["stages"], ["ord", "key", "state", "outer_round", "inner_repairs_used", "bundles"])
        return 0

    if args.command == "bundle":
        with database.autocommit() as conn:
            project = projects.require_project(conn, args.project)
            stage = projects.stage_row(conn, project["id"], args.stage)
            bundle = bundles.current_bundle(conn, stage["id"])
            if bundle is None:
                print("no bundle yet; run the stage first", file=sys.stderr)
                return 1
            written = bundles.write_bundle(conn, store, bundle["id"], outdir=args.out)
        print(json.dumps(written, indent=2, sort_keys=True))
        return 0

    if args.command == "review":
        defects: list[dict[str, Any]] = []
        if args.defects:
            defects = json.loads(Path(args.defects).read_text(encoding="utf-8"))
        with database.autocommit() as conn:
            project = projects.require_project(conn, args.project)
            stage = projects.stage_row(conn, project["id"], args.stage)
            outcome = review.record_review(conn, store, stage, verdict=args.verdict,
                                           defects=defects, reviewer=args.reviewer,
                                           render_hash=args.render, evidence_ref=args.evidence)
            if outcome["state"] == "repairing":
                brief = repair.build_repair_brief(conn, store, projects.stage_row(
                    conn, project["id"], args.stage))
                outcome["repair_brief"] = brief["path"]
        print(json.dumps(outcome, indent=2, sort_keys=True))
        return 0

    if args.command == "approve":
        with database.autocommit() as conn:
            project = projects.require_project(conn, args.project)
            stage = projects.stage_row(conn, project["id"], args.stage)
            outcome = review.record_approval(
                conn, stage, store, approver=args.by, role=args.role, evidence_ref=args.evidence,
                comment=args.comment, bundle_hash=args.bundle, render_hash=args.render,
            )
        print(json.dumps(outcome, indent=2, sort_keys=True))
        return 0

    if args.command == "review" and args.review_command == "verdict":
        content = Path(args.file).read_text(encoding="utf-8")
        with database.autocommit() as conn:
            project = projects.require_project(conn, args.project)
            stage = projects.stage_row(conn, project["id"], args.stage)
            outcome = review.record_verdict(
                conn, store, stage, reviewer=args.reviewer, verdict=args.verdict,
                content=content, note=args.note,
            )
        print(json.dumps(outcome, indent=2, sort_keys=True))
        return 0

    if args.command == "artifact":
        content = Path(args.file).read_text(encoding="utf-8")
        with database.autocommit() as conn:
            result = runner.new_version_for_artifact(
                conn, store, project_ref=args.project, logical_name=args.name, content=content
            )
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0

    if args.command == "repair-brief":
        with database.transaction() as conn:
            project = projects.require_project(conn, args.project)
            stage = projects.stage_row(conn, project["id"], args.stage)
            brief = repair.build_repair_brief(conn, store, stage)
        print(brief["path"])
        return 0

    if args.command == "waive":
        expires = datetime.fromisoformat(args.expires).replace(tzinfo=timezone.utc)
        with database.transaction() as conn:
            project = projects.require_project(conn, args.project)
            waiver = gates.add_waiver(conn, project_id=project["id"], fingerprint=args.fingerprint,
                                      reason=args.reason, approver=args.approver, expires_at=expires)
        print(json.dumps({"id": waiver["id"], "fingerprint": waiver["finding_fingerprint"]}, indent=2))
        return 0

    if args.command == "change-request":
        with database.transaction() as conn:
            if args.cr_command == "add":
                row = changes.add(conn, args.project, origin_stage_key=args.origin, description=args.text)
            else:
                row = changes.decide(conn, args.change_request_id, decision=args.decision,
                                     decided_by=args.by)
        print(json.dumps({"id": str(row["id"]), "decision": row["decision"],
                          "impact": row["impact_json"]}, indent=2, sort_keys=True))
        return 0

    if args.command == "paper-run":
        with database.autocommit() as conn:
            result = paperrun.run_paper(conn, store, args.project, stubs=StubAgents(),
                                        outdir=args.out, serve_with=args.serve_with)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result["completed"] else 1

    if args.command == "stage":
        with database.transaction() as conn:
            project = projects.require_project(conn, args.project)
            row = projects.stage_row(conn, project["id"], args.stage)
            record = state.record_human_takeover(
                conn, row, actor=f"owner:{args.by}", decision=args.decision,
                authorizes=args.authorizes, evidence_ref=args.evidence, note=args.note)
        print(json.dumps(record, indent=2, sort_keys=True))
        return 0

    if args.command == "events":
        with database.connection() as conn:
            project = projects.require_project(conn, args.project)
            rows = events.events_for(conn, project["id"], limit=args.limit)
        _print_table([{"id": r["id"], "type": r["type"], "actor": r["actor"]} for r in rows],
                     ["id", "type", "actor"])
        return 0

    raise SystemExit(f"unknown command {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
