"""Render the M1 gate bundle with the real bundle writer.

The plan's 4.2 format is produced by ``bundles.render_bundle``. The M1 gate is a
stage like any other: gate definitions with versions and reasons, gate results with
the run that produced them, an artifact set (including the source tree), a bundle row
and a previous round. Building it here rather than hand-writing a text file means the
bundle is the writer's own output, which is what the M1 gate asks for.

Round 4 changes, each one a defect from the round-3 verdict:

* one project for the machine, not one per source tree (D-22). Artifact versions pile
  up across rounds, so a round-over-round diff exists and history is not discarded;
* the round is derived from the review rows (D-22), never set by a raw UPDATE;
* the state moves only through ``state.transition`` (D-22);
* the attempt is attributed to the escalation author that wrote this round, not to
  the stub author that wrote round 3 (D-22);
* evidence is ingested with its exit code, start time, tool version and source-tree
  hash, and evidence from another tree is refused (D-20);
* a gate definition can never be rewritten at the same version (D-21).
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, cast

import psycopg

from . import artifacts, attempts, bundles, db, events, gates, paths, projects, registry, state
from .hashing import sha256_text
from .store import ArtifactStore

STAGE_KEY = "m1_gate"
PROJECT_NAME = "pipe-orchestrator-m1"
STAGE_TITLE = "M1 gate: the orchestrator itself"

# What the source tree artifact covers, per digest definition. Generated state and caches
# are left out: the tree hash must change when code changes and not when a test run writes
# a cache.
#
# The definition is versioned (D-50). A definition that has appeared in evidence is frozen:
# new coverage gets a new name and never an edit to an old one, so a hash recorded yesterday
# still means exactly what it measured.
#
# v1-legacy is what every digest recorded before this leg measured. It does not look at
# .github, so the workflow file, which decides which checks run, in what order, and whether
# a failure blocks later jobs, could change without moving any digest. Linting the workflow
# does not close that gap: a valid workflow can still be edited after it was validated.
SOURCE_DEFINITIONS: dict[str, dict[str, Any]] = {
    "v1-legacy": {
        "include": ("src", "tests", "migrations", "fixtures", "scripts", "docs", "Makefile",
                    "pyproject.toml", "requirements.txt", "requirements-dev.txt", "README.md"),
        "exclude_parts": {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "var",
                          ".git", "pipe_orchestrator.egg-info", "htmlcov"},
        # Rendered bundles and evidence live in the tree's docs/ in earlier rounds; a bundle
        # that describes the tree must not change the tree it describes.
        "exclude_prefixes": ("M1-review-bundle", "m1_gate-r", "m1_gate.part", "coverage.xml",
                             ".coverage"),
        "measures": ("src, tests, migrations, fixtures, scripts, docs and the named root files; "
                     ".github is not measured at all"),
        # The original preimage was the sorted file list and nothing else. It stays that way:
        # the hashes recorded under this definition were computed exactly so.
        "names_itself": False,
    },
    "v2-workflows": {
        "include": ("src", "tests", "migrations", "fixtures", "scripts", "docs", "Makefile",
                    "pyproject.toml", "requirements.txt", "requirements-dev.txt", "README.md",
                    ".github"),
        "exclude_parts": {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "var",
                          ".git", "pipe_orchestrator.egg-info", "htmlcov"},
        "exclude_prefixes": ("M1-review-bundle", "m1_gate-r", "m1_gate.part", "coverage.xml",
                             ".coverage"),
        # The name says "workflows" but the scope is the whole .github directory, walked
        # recursively: workflow YAML, action configs, dependabot, CODEOWNERS, anything else
        # under it. The name is kept because it is already published inside a recorded digest
        # and renaming it would change the preimage and silently invalidate that digest; a
        # scope that has to change gets a new name instead (D-50).
        "measures": (".github/ recursively: every file under .github, including workflow YAML, "
                     "action configuration, dependabot and CODEOWNERS"),
        # The definition name goes into the hash, so a v2 digest carries the definition that
        # produced it and can never be mistaken for a v1 digest of the same file set.
        "names_itself": True,
    },
}

# The definition every new digest is computed with.
SOURCE_DEFINITION = "v2-workflows"


class BundleError(RuntimeError):
    pass


def git_state(root: Path) -> tuple[str, bool]:
    """(HEAD commit, working tree dirty?) for a real commit, not a tree hash."""
    try:
        head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                              capture_output=True, text=True, timeout=30)
        status = subprocess.run(["git", "-C", str(root), "status", "--porcelain"],
                                capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return "", True
    if head.returncode != 0:
        return "", True
    return head.stdout.strip(), bool(status.stdout.strip())


def digest_definition(name: str = SOURCE_DEFINITION) -> dict[str, Any]:
    """One digest definition by name, or a refusal that names the ones that exist.

    There is no fallback to a default: a caller that asks for a definition that is not here
    gets an error, not a digest computed under some other rule.
    """
    try:
        return SOURCE_DEFINITIONS[name]
    except KeyError:
        known = ", ".join(sorted(SOURCE_DEFINITIONS))
        raise BundleError(
            f"unknown source-tree digest definition {name!r}; known definitions: {known}"
        ) from None


def source_tree(root: Path, definition: str = SOURCE_DEFINITION) -> dict[str, Any]:
    """Every source file with its sha256, one tree hash over the sorted list, and the
    git commit the tree is at (or a tree hash when the tree is not a git checkout).

    The file set and the hash preimage come from the named definition, and the result says
    which definition measured it, so a digest is never separated from its scope.
    """
    spec = digest_definition(definition)
    files: dict[str, str] = {}
    for name in spec["include"]:
        path = root / name
        if path.is_file():
            files[name] = hashlib.sha256(path.read_bytes()).hexdigest()
            continue
        if not path.is_dir():
            continue
        for child in sorted(path.rglob("*")):
            if not child.is_file():
                continue
            if spec["exclude_parts"] & set(child.parts):
                continue
            if child.name.startswith(spec["exclude_prefixes"]):
                continue
            files[child.relative_to(root).as_posix()] = hashlib.sha256(child.read_bytes()).hexdigest()
    ordered = [[path, files[path]] for path in sorted(files)]
    if spec["names_itself"]:
        preimage = json.dumps({"definition": definition, "files": ordered},
                              separators=(",", ":"), sort_keys=True)
    else:
        preimage = json.dumps(ordered, separators=(",", ":"))
    tree_sha256 = sha256_text(preimage)
    commit, dirty = git_state(root)
    return {
        "definition": definition,
        "commit": commit or f"tree-{tree_sha256[:12]}",
        "commit_kind": "git" if commit else "tree-hash (not a git checkout)",
        "working_tree_clean": (not dirty) if commit else False,
        "tree_sha256": tree_sha256,
        "files": ordered,
    }


def ensure_stage_def(conn: psycopg.Connection) -> None:
    """The M1 gate stage, and the escalation author pinned to it.

    It is created here rather than seeded from the catalog: it is the machine's own
    stage, not a client pipeline stage, so other projects must not grow a row for it.
    """
    db.x(
        conn,
        """
        INSERT INTO stage_def (key, ord, tier, gate_set, needs_approval, approval_role,
                               max_inner_repairs, max_outer_rounds, title)
        VALUES (%s, 99, 'T1', 'M1', false, NULL, 3, 3, %s)
        ON CONFLICT (key) DO NOTHING
        """,
        (STAGE_KEY, STAGE_TITLE),
    )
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
             pin.get("capabilities") or ["json_schema"], pin["record_path"], pin["basis"]),
        )


def project_for(conn: psycopg.Connection, name: str = PROJECT_NAME) -> dict[str, Any]:
    """The one project that holds the machine's own history across rounds."""
    existing = projects.get_project(conn, name)
    if existing is not None:
        return existing
    ensure_stage_def(conn)
    return projects.create_project(
        conn,
        name=name,
        data_class="synthetic",
        frontend_pack_id="frontend-react",
        backend_pack_id="backend-node",
        pipeline_version="m1",
        stages=[STAGE_KEY],
    )


def review_history() -> list[dict[str, Any]]:
    """The reviews this stage has answered, with the verdict each one actually gave (D-32)."""
    path = paths.fixtures_dir() / "m1_review_history.json"
    return cast(list[dict[str, Any]],
                json.loads(path.read_text(encoding="utf-8"))["reviews"])


def _round_defects(entry: dict[str, Any], changelog: dict[str, Any]) -> list[dict[str, Any]]:
    """The defects a round's own verdict listed, or the changelog's for the changelog's round.

    A round that carries its defects in the history file is recorded with them, so the
    round-4 verdict's twelve defects are rows against round 4 rather than prose in a file.
    """
    own = entry.get("defects") or []
    if own:
        return cast(list[dict[str, Any]], own)
    if int(entry["round"]) == int(changelog["round"]):
        return cast(list[dict[str, Any]], changelog["defects"])
    return []


def _record_review(conn: psycopg.Connection, stage: dict[str, Any], entry: dict[str, Any],
                   defects: list[dict[str, Any]]) -> None:
    """Record one review and its defects. A rebuild compares its own row, never rewrites it."""
    round_no = int(entry["round"])
    existing = db.q1(conn, "SELECT * FROM review WHERE stage_id = %s AND outer_round = %s",
                     (stage["id"], round_no))
    if existing is not None:
        if existing["verdict"] != entry["verdict"] or existing["reviewer"] != entry["reviewer"]:
            raise BundleError(
                f"review round {round_no} is already recorded as {existing['verdict']} by "
                f"{existing['reviewer']}; the history says {entry['verdict']} by {entry['reviewer']}")
        return
    # review.id is a uuid column; derive a stable one so a rebuild finds its own row
    review_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"pipe:review:{STAGE_KEY}:r{round_no}"))
    db.x(
        conn,
        """
        INSERT INTO review (id, stage_id, outer_round, reviewer, bundle_id, verdict, evidence_ref)
        VALUES (%s, %s, %s, %s, NULL, %s, %s)
        """,
        (review_id, stage["id"], round_no, entry["reviewer"], entry["verdict"], entry["evidence_ref"]),
    )
    for defect in defects:
        db.x(
            conn,
            """
            INSERT INTO defect (id, review_id, local_id, severity, location, description,
                                required_fix, state, change_log)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (str(uuid.uuid5(uuid.NAMESPACE_URL, f"pipe:defect:{STAGE_KEY}:r{round_no}:{defect['id']}")),
             review_id, defect["id"], defect["severity"],
             defect["location"], defect["description"], defect["required_fix"],
             "claimed_fixed" if defect["status"] == "fixed" else "open",
             json.dumps({key: defect.get(key, "") for key in
                         ("status", "change", "verification", "reason")}, sort_keys=True)),
        )
    events.log_event(conn, "operator", "review.history_recorded",
                     {"stage": STAGE_KEY, "round": round_no, "verdict": entry["verdict"],
                      "evidence_ref": entry["evidence_ref"], "defects": len(defects)},
                     project_id=stage["project_id"], stage_id=stage["id"])


def record_review_history(conn: psycopg.Connection, stage: dict[str, Any],
                          changelog: dict[str, Any]) -> int:
    """Record every review up to and including the round in ``changelog`` (D-32).

    The verdict comes from the history file, never from the changelog: round 3 ended in an
    escalate, and a changelog that calls it a fail is a bug in the changelog. Rounds 1 to 3
    are reviews of pasted bundles, so there is no bundle row for them here and
    ``bundle_id`` is null; ``evidence_ref`` names the verdict file instead. Each round is
    recorded with the defects its verdict listed: the changelog's own round from the
    changelog, and any round that carries a ``defects`` list in the history file from there
    (round 4 carries the twelve D-27 to D-38 defects its verdict named).
    """
    changelog_round = int(changelog["round"])
    for entry in review_history():
        if int(entry["round"]) > changelog_round:
            continue
        _record_review(conn, stage, entry, _round_defects(entry, changelog))
    return changelog_round


def walk_review_history(conn: psycopg.Connection, stage: dict[str, Any],
                        changelog: dict[str, Any]) -> dict[str, Any]:
    """Record all four reviews and walk the stage the way their verdicts moved it (D-32).

    Every edge used here is one the machine already allows, and each reason names the
    verdict file it came from. Rounds 1 and 2 failed, so the stage went in_review ->
    failed -> repairing -> the next round. Round 3 escalated at the round limit, and the
    stage stays there: the hand-fixed delta is not a numbered round, so round 4 is recorded
    as a row against the escalated stage, not walked as a round of its own.
    """
    if stage["state"] in ("pending", "invalidated"):
        stage = state.transition(conn, stage, "ready", actor="operator",
                                 reason="the stage runs its recorded rounds")
    if stage["state"] == "ready":
        stage = state.transition(conn, stage, "authoring", actor="operator",
                                 reason="the escalation author writes the round")
    if stage["state"] == "authoring":
        stage = state.transition(conn, stage, "gating", actor="orchestrator",
                                 reason="authoring finished")
    # A stage already in escalated is history that has been walked once: the second pass
    # records any row it is missing and moves nothing.
    escalated = stage["state"] == "escalated"
    for entry in review_history():
        round_no = int(entry["round"])
        _record_review(conn, stage, entry, _round_defects(entry, changelog))
        if escalated:
            # A later review of an escalated stage is recorded, not walked: a hand fix is
            # not a numbered round and does not move the stage.
            continue
        if stage["state"] == "gating":
            stage = state.transition(conn, stage, "in_review", actor="orchestrator",
                                     reason=f"round {round_no} closed; its review is {entry['evidence_ref']}")
        if entry["verdict"] == "escalate":
            stage = state.transition(conn, stage, "escalated", actor="reviewer",
                                     reason=f"{entry['evidence_ref']} escalated round {round_no}",
                                     ctx={"escalation_reason": str(entry["evidence_ref"])})
            escalated = True
            continue
        stage = state.transition(conn, stage, "failed", actor="reviewer",
                                 reason=f"{entry['evidence_ref']} failed round {round_no}")
        stage = state.transition(conn, stage, "repairing", actor="operator",
                                 reason="the author answers the review")
        stage = state.begin_round(conn, stage, actor="operator", reason="next review round")
        if stage["state"] == "repairing":
            stage = state.transition(conn, stage, "gating", actor="orchestrator", reason="repair finished")
    return stage


def _version(conn: psycopg.Connection, store: ArtifactStore, *, project_id: str,
             logical_name: str, content: str, attempt_id: str) -> dict[str, Any]:
    """Store the content as a new version, or reuse the current version when the bytes
    are unchanged: a rebuild must not inflate version numbers."""
    digest = sha256_text(content.replace("\r\n", "\n"))
    latest = db.q1(
        conn,
        """
        SELECT v.* FROM artifact_version v JOIN artifact a ON a.id = v.artifact_id
         WHERE a.project_id = %s AND a.logical_name = %s
         ORDER BY v.version_no DESC LIMIT 1
        """,
        (project_id, logical_name),
    )
    if latest is not None and latest["content_hash"] == digest:
        return latest
    return artifacts.create_version(
        conn, store, project_id=project_id, logical_name=logical_name, content=content,
        attempt_id=attempt_id,
    )


def record_evidence(conn: psycopg.Connection, store: ArtifactStore, attempt_id: str,
                    evidence: list[dict[str, Any]], tree_hash: str,
                    stage_key: str = STAGE_KEY) -> int:
    """Store one gate result per evidence item, with the run that produced it.

    Refusals, all of them from the round-3 verdict: a gate with no output, a result
    from a different source tree (D-20), and a gate definition that differs from the
    stored one at the same version (D-21).
    """
    for item in evidence:
        if not str(item.get("raw_output", "")).strip():
            raise BundleError(f"gate {item['id']} has no raw output; refusing to record it as evidence")
        if item.get("source_tree_hash") != tree_hash:
            raise BundleError(
                f"gate {item['id']} ran against tree {item.get('source_tree_hash')!r}, "
                f"this bundle is tree {tree_hash!r}; the evidence is not from this tree")
        for field in ("exit_code", "started_at", "tool_version"):
            if item.get(field) in (None, ""):
                raise BundleError(f"gate {item['id']} has no {field}; a result without its run is not evidence")
        db.x(
            conn,
            """
            INSERT INTO gate_def (id, version, stage_key, pack_id, name, command, parser, blocking,
                                  version_reason)
            VALUES (%s, %s, %s, NULL, %s, %s, 'raw', %s, %s)
            ON CONFLICT (id, version) DO NOTHING
            """,
            (item["id"], item.get("version", 1), stage_key, item["name"], item["command"],
             item.get("blocking", True), item.get("version_reason", "")),
        )
        stored = db.q1(conn, "SELECT * FROM gate_def WHERE id = %s AND version = %s",
                       (item["id"], item.get("version", 1)))
        assert stored is not None
        if (stored["command"] != item["command"] or stored["name"] != item["name"]
                or bool(stored["blocking"]) != bool(item.get("blocking", True))):
            raise BundleError(
                f"gate {item['id']} v{item.get('version', 1)} differs from the stored definition; "
                "definitions are immutable, so bump the version and record the reason")
        gates.record_gate_result(
            conn,
            store,
            attempt_id=attempt_id,
            gate_def={"id": item["id"], "version": item.get("version", 1)},
            status=item.get("status"),
            raw_output=item["raw_output"],
            exit_code=int(item["exit_code"]),
            started_at=datetime.fromisoformat(item["started_at"]),
            tool_version=item["tool_version"],
            source_tree_hash=item["source_tree_hash"],
            duration_ms=int(item.get("duration_ms", 0)),
        )
    return len(evidence)


def build(conn: psycopg.Connection, store: ArtifactStore, *, evidence: list[dict[str, Any]],
          changelog: dict[str, Any], checklist: list[dict[str, str]], asks: list[str],
          documents: dict[str, str], outdir: str | Path | None = None,
          root: str | Path | None = None, project_name: str = PROJECT_NAME) -> dict[str, Any]:
    root_path = Path(root) if root is not None else Path(__file__).resolve().parents[2]
    ensure_stage_def(conn)
    registry.seed(conn)
    tree = source_tree(root_path)
    project = project_for(conn, project_name)
    stage = projects.stage_row(conn, project["id"], STAGE_KEY)
    record_review_history(conn, stage, changelog)
    stage = projects.stage_row(conn, project["id"], STAGE_KEY)

    # State moves only through the machine. No raw UPDATE reaches a stage column here.
    if stage["state"] in ("pending", "invalidated"):
        stage = state.transition(conn, stage, "ready", actor="operator",
                                 reason="escalation round 4 (plan 4.4 level 1)")
    if stage["state"] == "in_review":
        raise BundleError(
            f"{STAGE_KEY} is in_review: record the review verdict for round {stage['outer_round']} "
            "before building the next round")
    if stage["state"] == "failed":
        # A failed review starts the next round with the author answering the defects. The
        # machine has no failed -> authoring edge, and inventing one would let a failed
        # round skip the repair state, so the author writes the round while the stage is
        # repairing and gating follows from there (D-30).
        stage = state.transition(conn, stage, "repairing", actor="operator",
                                 reason="review verdict recorded; the author answers it")
    if stage["state"] in ("ready", "repairing") and state.review_rounds(conn, stage["id"]):
        stage = state.begin_round(conn, stage, actor="operator", reason="next review round")
    if stage["state"] == "ready":
        stage = state.transition(conn, stage, "authoring", actor="operator",
                                 reason="escalation author writes this round")
    if stage["state"] == "escalated":
        raise BundleError(
            f"{STAGE_KEY} is escalated: a hand-fixed delta is not a numbered round, so it is not "
            "built through the round writer. Build it with scripts/m1_delta_bundle.py, which does "
            "not move the stage")
    if stage["state"] not in ("authoring", "repairing"):
        raise BundleError(f"{STAGE_KEY} is {stage['state']}; it cannot be authored from there")

    pin = registry.model_pin(conn, STAGE_KEY, "author")
    if pin is None:
        raise BundleError(f"no author model pinned for {STAGE_KEY}")
    attempt, _created = attempts.get_or_create(
        conn,
        stage=stage,
        kind="author",
        inner_index=stage["inner_repairs_used"],
        pin=pin,
        prompt_hash=sha256_text(json.dumps(
            {"stage": STAGE_KEY, "round": stage["outer_round"], "tree": tree["tree_sha256"],
             "changelog": [entry["id"] for entry in changelog["defects"]]}, sort_keys=True)),
        input_bundle_hash=tree["tree_sha256"],
        input_version_ids=[],
    )

    output = {"checklist": checklist, "asks": asks}
    payload = {
        **documents,
        "source_tree.json": json.dumps(tree, indent=2, sort_keys=True) + "\n",
        "m1-changelog.json": json.dumps(changelog, indent=2, sort_keys=True) + "\n",
        "fixtures-note.md": (
            "# Fixture data in this project\n\n"
            "The pack pair (frontend-react 1.0.0 + backend-node 1.0.0) and the local providers\n"
            "are fixture rows from fixtures/registry.json, marked `\"fixture\": true` there. No\n"
            "pack certification run has happened: certification is M6 work, and these rows exist\n"
            "so the pipeline can be built and tested with no accounts. The M1 gate judges the\n"
            "orchestrator, not a pack. `cert-golden-react-node-1` names a run that does not exist.\n"
        ),
    }
    version = _version(
        conn, store, project_id=project["id"], logical_name=f"{STAGE_KEY}/agent_output.json",
        content=json.dumps(output, indent=2, sort_keys=True), attempt_id=attempt["id"],
    )
    output_ids = [version["id"]]
    for name, content in payload.items():
        doc = _version(
            conn, store, project_id=project["id"], logical_name=f"{STAGE_KEY}/{name}",
            content=content, attempt_id=attempt["id"],
        )
        output_ids.append(doc["id"])
    attempts.finish(conn, attempt["id"], status="ok", output_version_ids=output_ids,
                    serving_transport="stub")
    gate_count = record_evidence(conn, store, attempt["id"], evidence, tree["tree_sha256"])

    stage = projects.stage_row(conn, project["id"], STAGE_KEY)
    stage = state.transition(conn, stage, "gating", actor="orchestrator", reason="authoring finished")
    bundle = bundles.create_bundle(conn, stage, store, expected_tree_hash=tree["tree_sha256"])
    stage = state.transition(conn, stage, "in_review", actor="orchestrator",
                             reason=f"gates recorded for round {stage['outer_round']}")
    events.log_event(conn, "orchestrator", "m1.bundle.built",
                     {"bundle_hash": bundle["bundle_hash"], "evidence": gate_count,
                      "source_tree": tree["tree_sha256"], "round": stage["outer_round"]},
                     project_id=project["id"], stage_id=stage["id"])
    written = bundles.write_bundle(conn, store, bundle["id"],
                                   outdir=str(outdir) if outdir is not None else None)
    written["bundle_hash"] = bundle["bundle_hash"]
    written["round"] = stage["outer_round"]
    written["source_commit"] = tree["commit"]
    written["commit_kind"] = tree["commit_kind"]
    written["working_tree_clean"] = tree["working_tree_clean"]
    written["source_tree"] = tree["tree_sha256"]
    written["gate_count"] = gate_count
    written["project"] = project["name"]
    written["stage"] = STAGE_KEY
    return written
