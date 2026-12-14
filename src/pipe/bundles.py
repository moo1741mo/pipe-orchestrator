"""Review bundles: the fixed format of plan section 4.2, plus step 11's provider evidence.

A bundle is a set of artifact version ids plus a hash over their contents. The
renderer writes the sections in the order the plan fixes, so the reviewer sees the
same shape every time and a bundle can be compared byte for byte in tests.
"""
from __future__ import annotations

import difflib
import json
import re
from collections.abc import Iterable
from datetime import date, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any, cast

import psycopg

from . import activation, artifacts, budget, db, gates, live_gates, paths, projects, terms
from .hashing import canonical_hash, sha256_text
from .ids import stable_id
from .pgvalues import as_list as _as_list
from .store import ArtifactStore

M1_GATE_STAGE = "m1_gate"

MAX_TOKENS_PER_MESSAGE = 25_000
MAX_FINDINGS_PER_GATE = 40
MAX_ASKS = 5
FULL_TEXT_LIMIT = 20_000

SEVERITY_ORDER = {"blocker": 0, "major": 1, "minor": 2, "info": 3}

# Files the round-3 verdict asked to read in full in the round-4 bundle. A bundle
# that reviews the machine itself never summarises them, whatever their size.
REQUIRED_FULL_TEXT = {
    "m1_gate/scripts-m1_gates.py",
    "m1_gate/code-runner.py",
    "m1_gate/code-bundles.py",
    "m1_gate/migration-0001-init.up.sql",
    "m1_gate/tests-test_db_and_invariants.py",
    "m1_gate/fixtures-catalog.json",
    "m1_gate/round3-diff.txt",
    "m1_gate/m1-changelog.json",
}


class BundleError(RuntimeError):
    """A bundle that cannot be trusted as evidence."""


def expected_gate_set(conn: psycopg.Connection, stage_key: str) -> dict[str, dict[str, Any]]:
    """The gates this stage must run, read from the fixtures, not from the caller.

    For a client stage that is ``fixtures/catalog.json`` (the plan's own gate list,
    extracted in M0). For the M1 gate stage it is ``fixtures/m1_gate_set.json``.
    Comparing the rendered table to a file the caller cannot influence is what makes
    the comparison meaningful: round 3 compared the gates passed in with the gates
    rendered, which is true by construction.
    """
    if stage_key == M1_GATE_STAGE:
        payload = json.loads((paths.fixtures_dir() / "m1_gate_set.json").read_text(encoding="utf-8"))
        rows = payload["gates"]
    elif stage_key == "m2_gate":
        # The M2 gate stage's set is its own fixture, for the same reason: the comparison has to be
        # against a file the caller cannot influence.
        payload = json.loads((paths.fixtures_dir() / "m2_gate_set.json").read_text(encoding="utf-8"))
        rows = payload["gates"]
    else:
        rows = [g for g in _catalog()["gates"] if g["stage_key"] == stage_key]
    return {row["id"]: {"version": row["version"], "blocking": bool(row["blocking"])} for row in rows}


def previous_gate_set(conn: psycopg.Connection, bundle: dict[str, Any],
                      stage_key: str) -> tuple[str, dict[str, dict[str, Any]]]:
    """The gate set of the previous bundle: the stored one, else the round-3 fixture."""
    previous = previous_bundle(conn, bundle)
    if previous is not None:
        rows = gates.results_for_bundle(conn, previous["id"])
        return (f"bundle {previous['id']}",
                {row["gate_def_id"]: {"version": row["gate_def_version"], "blocking": bool(row["blocking"])}
                 for row in rows})
    if stage_key == M1_GATE_STAGE:
        path = paths.fixtures_dir() / "m1_gate_set_r3.json"
        if path.exists():
            payload = json.loads(path.read_text(encoding="utf-8"))
            return (payload["source"], {row["id"]: {"version": row["version"], "blocking": bool(row["blocking"])}
                                        for row in payload["gates"]})
    return ("none", {})


def gate_set_diff(conn: psycopg.Connection, bundle_id: str) -> dict[str, Any]:
    """Compare a bundle's rendered gates to the expected set and to the previous bundle.

    Returns a dict with the differences; an empty ``problems`` list means the set is
    exactly the expected one.
    """
    bundle = db.q1(conn, "SELECT * FROM bundle WHERE id = %s", (bundle_id,))
    if bundle is None:
        raise KeyError(f"no bundle {bundle_id}")
    stage = db.q1(conn, "SELECT * FROM stage WHERE id = %s", (bundle["stage_id"],))
    assert stage is not None
    stage_key = stage["stage_key"]
    gate_rows = gates.results_for_bundle(conn, bundle_id)
    expected = expected_gate_set(conn, stage_key)
    if gate_rows and live_gates.assert_pinned_results(conn, gate_rows[0]['attempt_id'], gate_rows):
        pin = db.q1(conn, 'SELECT plan_json FROM attempt_gate_plan WHERE attempt_id=%s',
                    (gate_rows[0]['attempt_id'],))
        assert pin is not None
        expected = {g['definition']['id']: {'version': g['definition']['version'],
                                           'blocking': g['definition']['blocking']}
                    for g in pin['plan_json']['gates']}
    rendered = {row["gate_def_id"]: {"version": row["gate_def_version"], "blocking": bool(row["blocking"])}
                for row in gate_rows}
    label, previous = previous_gate_set(conn, bundle, stage_key)
    missing = sorted(set(expected) - set(rendered))
    extra = sorted(set(rendered) - set(expected))
    version_changed = sorted(key for key in set(expected) & set(rendered)
                             if expected[key]["version"] != rendered[key]["version"])
    blocking_changed = sorted(key for key in set(expected) & set(rendered)
                              if expected[key]["blocking"] != rendered[key]["blocking"])
    added = sorted(set(rendered) - set(previous)) if previous else []
    removed = sorted(set(previous) - set(rendered)) if previous else []
    bumped = sorted(key for key in set(previous) & set(rendered)
                    if previous[key]["version"] != rendered[key]["version"]) if previous else []
    problems = []
    if missing:
        problems.append(f"gates in the catalog but not in the bundle: {', '.join(missing)}")
    if extra:
        problems.append(f"gates in the bundle but not in the catalog: {', '.join(extra)}")
    if version_changed:
        problems.append(f"gate versions differ from the catalog: {', '.join(version_changed)}")
    if blocking_changed:
        problems.append(f"blocking flags differ from the catalog: {', '.join(blocking_changed)}")
    return {"expected_count": len(expected), "rendered_count": len(rendered), "previous": label,
            "missing": missing, "extra": extra, "version_changed": version_changed,
            "blocking_changed": blocking_changed, "added": added, "removed": removed,
            "bumped": bumped, "problems": problems}


def candidate_attempts(conn: psycopg.Connection, stage: dict[str, Any]) -> list[dict[str, Any]]:
    return db.q(
        conn,
        "SELECT * FROM attempt WHERE stage_id = %s AND outer_round = %s AND kind <> 'critic' "
        "ORDER BY inner_index, started_at",
        (stage["id"], stage["outer_round"]),
    )


def bundle_version_ids(conn: psycopg.Connection, stage: dict[str, Any]) -> list[str]:
    """The candidate attempt's inputs and outputs: one version per artifact.

    Earlier attempts in the same round are repair history. They stay in the database
    and in the header, but the reviewer judges one candidate.
    """
    attempts = candidate_attempts(conn, stage)
    if not attempts:
        return []
    candidate = attempts[-1]
    ids: list[str] = []
    for version_id in list(candidate["input_version_ids"]) + list(candidate["output_version_ids"]):
        if version_id not in ids:
            ids.append(version_id)
    return ids


def compute_bundle_hash(conn: psycopg.Connection, version_ids: Iterable[str]) -> str:
    rows = artifacts.describe(conn, version_ids)
    rows.sort(key=lambda r: (r["stage_ord"], r["logical_name"]))
    payload = [[r["logical_name"], r["version_no"], r["content_hash"]] for r in rows]
    return canonical_hash(payload)


def _tree_hash_for(conn: psycopg.Connection, store: ArtifactStore | None, stage_key: str,
                   version_ids: list[str]) -> str | None:
    """The tree hash the bundle claims, from the source-tree artifact it carries."""
    if store is None:
        return None
    row = db.q1(
        conn,
        """
        SELECT v.storage_ref FROM artifact_version v JOIN artifact a ON a.id = v.artifact_id
         WHERE a.logical_name = %s AND v.id = ANY(%s)
        """,
        (f"{stage_key}/source_tree.json", version_ids),
    )
    if row is None:
        return None
    return str(json.loads(store.get(row["storage_ref"]))["tree_sha256"])


def check_evidence(conn: psycopg.Connection, stage: dict[str, Any], attempt: dict[str, Any],
                   *, store: ArtifactStore | None = None,
                   expected_tree_hash: str | None = None) -> str:
    """Refuse to build a bundle whose evidence is stale or incomplete.

    Three checks, all of them against something the caller cannot pass in:

    * the gate set equals the fixture's expected set (D-21);
    * every gate result names a source tree, and they all name the same one (D-20);
    * that tree is the bundle's own tree when the bundle carries a source-tree
      artifact, so a result from an earlier tree cannot stand in for a fresh run.
    """
    stage_key = stage["stage_key"]
    results = gates.results_for_attempt(conn, attempt["id"])
    if not results:
        raise BundleError(f"{stage_key}: the candidate attempt has no gate results")
    try:
        live = live_gates.assert_pinned_results(conn, attempt['id'], results)
    except gates.GateEvidenceError as exc:
        raise BundleError(str(exc)) from exc
    if not live:
        rendered = {row["gate_def_id"]: row["gate_def_version"] for row in results}
        expected = expected_gate_set(conn, stage_key)
        missing = sorted(set(expected) - set(rendered))
        extra = sorted(set(rendered) - set(expected))
        if missing or extra:
            raise BundleError(
                f"{stage_key}: gate set does not match the expected set "
                f"(missing {missing or 'none'}, unexpected {extra or 'none'})")
        # D-37: an id is not enough. A result from a different version of the definition, or one
        # whose blocking flag differs, is a different gate and does not stand in.
        for row in results:
            want = expected[row["gate_def_id"]]
            if row["gate_def_version"] != want["version"] or bool(row["blocking"]) != want["blocking"]:
                raise BundleError(
                    f"{stage_key}: gate {row['gate_def_id']} ran as v{row['gate_def_version']} "
                    f"(blocking={bool(row['blocking'])}); the expected set is v{want['version']} "
                    f"(blocking={want['blocking']}). A bundle does not mix gate versions.")
    hashes = gates.evidence_hashes(conn, attempt["id"])
    if len(hashes) != 1 or "" in hashes:
        raise BundleError(
            f"{stage_key}: gate results name {sorted(hashes)} as their source tree; "
            "they must all name one non-empty tree")
    claimed = expected_tree_hash or _tree_hash_for(
        conn, store, stage_key, bundle_version_ids(conn, stage))
    if claimed is not None and hashes != {claimed}:
        stale = sorted(row["gate_def_id"] for row in results if row["source_tree_hash"] != claimed)
        raise BundleError(
            f"{stage_key}: evidence is from tree {sorted(hashes)} but the bundle is tree {claimed} "
            f"(stale gates: {', '.join(stale)})")
    return next(iter(hashes))


def create_bundle(conn: psycopg.Connection, stage: dict[str, Any],
                  store: ArtifactStore | None = None,
                  expected_tree_hash: str | None = None) -> dict[str, Any]:
    version_ids = bundle_version_ids(conn, stage)
    if not version_ids:
        raise ValueError(f"{stage['stage_key']}: no artifact versions to bundle; run the stage first")
    bundle_hash = compute_bundle_hash(conn, version_ids)
    bundle_id = stable_id("bundle", stage["id"], stage["outer_round"], bundle_hash)
    attempts = candidate_attempts(conn, stage)
    if not attempts:
        raise BundleError(f"{stage['stage_key']}: no candidate attempt to bundle")
    check_evidence(conn, stage, attempts[-1], store=store, expected_tree_hash=expected_tree_hash)
    db.x(
        conn,
        """
        INSERT INTO bundle (id, stage_id, version_ids, bundle_hash)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (id) DO NOTHING
        """,
        (bundle_id, stage["id"], version_ids, bundle_hash),
    )
    # Only the candidate attempt's gate results belong to the bundle: earlier attempts
    # in the same round are repair history, and the reviewer judges one candidate.
    gates.attach_results_to_bundle(conn, bundle_id, [attempts[-1]["id"]])
    row = db.q1(conn, "SELECT * FROM bundle WHERE id = %s", (bundle_id,))
    assert row is not None
    return row


def current_bundle(conn: psycopg.Connection, stage_id: str) -> dict[str, Any] | None:
    return db.q1(
        conn,
        "SELECT * FROM bundle WHERE stage_id = %s ORDER BY created_at DESC, id DESC LIMIT 1",
        (stage_id,),
    )


def previous_bundle(conn: psycopg.Connection, bundle: dict[str, Any]) -> dict[str, Any] | None:
    return db.q1(
        conn,
        "SELECT * FROM bundle WHERE stage_id = %s AND created_at < %s "
        "ORDER BY created_at DESC, id DESC LIMIT 1",
        (bundle["stage_id"], bundle["created_at"]),
    )


def _agent_output(conn: psycopg.Connection, store: ArtifactStore, stage: dict[str, Any]) -> dict[str, Any]:
    attempts = candidate_attempts(conn, stage)
    for attempt in reversed(attempts):
        rows = db.q(
            conn,
            """
            SELECT v.storage_ref FROM artifact_version v JOIN artifact a ON a.id = v.artifact_id
             WHERE v.id = ANY(%s) AND a.logical_name = %s
            """,
            (list(attempt["output_version_ids"]), f"{stage['stage_key']}/agent_output.json"),
        )
        if rows:
            return cast(dict[str, Any], json.loads(store.get(rows[0]["storage_ref"])))
    return {}


def _bundle_agent_output(conn: psycopg.Connection, store: ArtifactStore, stage: dict[str, Any],
                         bundle: dict[str, Any]) -> dict[str, Any]:
    """The submission's agent_output as the given bundle carries it."""
    rows = db.q(
        conn,
        """
        SELECT v.storage_ref FROM artifact_version v JOIN artifact a ON a.id = v.artifact_id
         WHERE v.id = ANY(%s) AND a.logical_name = %s
        """,
        (list(bundle["version_ids"]), f"{stage['stage_key']}/agent_output.json"),
    )
    if not rows:
        return {}
    return cast(dict[str, Any], json.loads(store.get(rows[0]["storage_ref"])))


def _source_tree(conn: psycopg.Connection, store: ArtifactStore, bundle: dict[str, Any],
                 stage: dict[str, Any]) -> dict[str, Any] | None:
    """The source-tree artifact, when the bundle carries one.

    The bundle hash covers artifact versions. Code and migrations are not artifact
    versions of a client project, so a bundle that reviews the machine itself carries
    a source tree artifact: every file with its sha256 plus one tree hash.
    """
    row = db.q1(
        conn,
        """
        SELECT v.storage_ref FROM artifact_version v JOIN artifact a ON a.id = v.artifact_id
         WHERE a.logical_name = %s AND v.id = ANY(%s)
        """,
        (f"{stage['stage_key']}/source_tree.json", list(bundle["version_ids"])),
    )
    if row is None:
        return None
    return cast(dict[str, Any], json.loads(store.get(row["storage_ref"])))


def _round_label(round_no: int, max_rounds: int) -> str:
    """Round 4 is the escalation round of plan 4.4, not a fourth ordinary round."""
    if round_no <= max_rounds:
        return f"{round_no} of {max_rounds}"
    return f"{round_no} (escalation round beyond the {max_rounds}-round limit, plan 4.4 level 1)"


def _gate_trees(conn: psycopg.Connection, bundle: dict[str, Any]) -> set[str]:
    """The trees the gate rows name.

    Read from the gate rows, not from an artifact version: only the self-bundle writes a
    source_tree.json, so the artifact-only reading printed "<none recorded>" for every
    ordinary stage while its gate rows were naming a tree all along.
    """
    return {row["source_tree_hash"] for row in gates.results_for_bundle(conn, bundle["id"])}


def _gate_tree_line(trees: set[str]) -> str:
    """The header line for the tree the gates ran on, and where the value came from."""
    if not trees:
        return "source_tree: <none recorded> (this bundle carries no gate rows)"
    if len(trees) > 1:
        return f"source_tree: <conflicting> ({', '.join(sorted(trees))} across the gate rows)"
    return f"source_tree: {sorted(trees)[0]} (from the gate rows the bundle carries)"


def _tree_disagreement_line(artifact_tree: str, gate_trees: set[str]) -> str | None:
    """One line naming both trees when the artifact and the gate rows disagree.

    Compared as values, not as rendered lines: two digests that render the same string can
    still come from two different sources, and when they differ the reader needs one line
    that says which tree the gates ran on rather than two source_tree lines to choose from.
    """
    if not gate_trees or gate_trees == {artifact_tree}:
        return None
    return ("source_tree_gates: the gates ran on "
            f"{', '.join(sorted(gate_trees))}; the source-tree artifact names {artifact_tree}; "
            "the gate rows are the tree the evidence came from")


def _live_validation(conn: psycopg.Connection, bundle: dict[str, Any]) -> str:
    """What this bundle's evidence can and cannot be claimed for.

    A tree hash that matches proves the rows were written for this tree. It does not prove
    a command ran, so the line separates the two instead of letting a matching digest read
    as a validation, and a row nobody recognises reads as unknown rather than as available.
    """
    rows = gates.results_for_bundle(conn, bundle["id"])
    state, reasons = gates.live_validation_state(rows)
    return _live_validation_line(state, reasons, len(rows))


def _live_validation_line(state: str, reasons: list[str], row_count: int) -> str:
    """The header line for one live-validation state, and nothing stronger."""
    if state == "none":
        return "live_validation: none (this bundle carries no gate rows)"
    if state == "replay":
        return (f"live_validation: none (replay-only evidence: {reasons[0]}, so no command ran; "
                "the tree hash above is the tree the replay was recorded for, not a validated run)")
    if state == "partial":
        return f"live_validation: partial ({'; '.join(reasons)}; none of it is counted as validated)"
    if state == "unknown":
        return (f"live_validation: unknown ({'; '.join(reasons)}; {row_count} gate rows, none of "
                "them a recognised live run, so nothing here is counted as validated)")
    return (f"live_validation: available ({row_count} gate rows, each a live run with an exit "
            "code and a start time)")


def _brief_lines(conn: psycopg.Connection, store: ArtifactStore, stage: dict[str, Any],
                 project: dict[str, Any]) -> list[str]:
    """The brief revision this stage's author actually ran on, as input and kept apart from output.

    Only the revision the attempt recorded is printed, with the hash that names it. Other
    registered versions are listed by number and hash and are not printed. If no registered
    revision reproduces the attempt's input hash the section says so instead of showing a guess.
    """
    name = projects.BRIEF_FOR_STAGE.get(stage["stage_key"])
    if name is None:
        return ["input_brief: this stage takes none"]
    versions = db.q(conn, "SELECT name, version_no, content_hash FROM project_brief "
                          "WHERE project_id = %s AND name = %s ORDER BY version_no", (project["id"], name))
    upstream = artifacts.latest_project_versions(conn, project["id"], stage_ord_max=stage["ord"])
    used = projects.brief_used(conn, store, project, stage, upstream)
    lines = [f"input_brief ({name}): registered versions "
             + (", ".join(f"v{v['version_no']} sha256={v['content_hash']}" for v in versions) or "none")]
    if used is None:
        lines.append("input_brief_used: not recoverable from the author attempt's recorded input hash")
        return lines
    lines.append(f"input_brief_used: {name} v{used['version_no']} sha256={used['content_hash']} "
                 "(everything between the markers is INPUT, the words the author was told; "
                 "the generated output starts at the artifact sections)")
    lines.append(f"--- input brief {name} v{used['version_no']} | sha256={used['content_hash']} ---")
    lines.extend(used["text"].rstrip("\n").split("\n"))
    lines.append("--- end input brief ---")
    return lines


def _m2_provenance(conn: psycopg.Connection, store: ArtifactStore, bundle: dict[str, Any]) -> dict[str, Any]:
    row = db.q1(conn, "SELECT v.storage_ref FROM artifact_version v "
                "JOIN artifact a ON a.id=v.artifact_id WHERE a.logical_name=%s AND v.id=ANY(%s)",
                ("m2_gate/m2-provenance.json", list(bundle["version_ids"])))
    return cast(dict[str, Any], json.loads(store.get(row["storage_ref"]))) if row else {}


def _header(conn: psycopg.Connection, store: ArtifactStore, bundle: dict[str, Any],
            stage: dict[str, Any], project: dict[str, Any], *,
            provenance: dict[str, Any] | None = None) -> list[str]:
    pack_pair = db.q1(
        conn,
        """
        SELECT pp.certified_at, pp.cert_run_id, f.version AS frontend_version, b.version AS backend_version
          FROM pack_pair pp
          JOIN pack f ON f.id = pp.frontend_pack_id
          JOIN pack b ON b.id = pp.backend_pack_id
         WHERE pp.frontend_pack_id = %s AND pp.backend_pack_id = %s
        """,
        (project["frontend_pack_id"], project["backend_pack_id"]),
    )
    lines = [
        "1. HEADER",
        f"project_id: {project['id']}",
        f"project_name: {project['name']}",
        f"data_class: {project['data_class']}",
        f"stage: {stage['stage_key']}",
        f"outer_round: {_round_label(stage['outer_round'], stage['max_outer_rounds'])}",
        f"bundle_hash: {bundle['bundle_hash']}",
        "hash_rule: bundle_hash = sha256 over the candidate's sorted artifact versions "
        "(logical_name, version_no, content_hash), per plan 2.6/2.7; render_hash = sha256 of this "
        "rendered text and is stored on the bundle row, so timing text never moves bundle_hash",
    ]
    lines.extend(_brief_lines(conn, store, stage, project))
    source = _source_tree(conn, store, bundle, stage)
    commit = (str(source["commit"]) if source is not None
              and source.get("commit_kind") == "git" else None)
    gate_trees = _gate_trees(conn, bundle)
    if source is None:
        lines.append("source_commit: <none recorded>")
        lines.append(_gate_tree_line(gate_trees))
        lines.append("working_tree: <not recorded> (no source tree artifact on this bundle)")
    else:
        lines.append(f"source_commit: {source['commit']}")
        lines.append(f"source_tree: {source['tree_sha256']} files={len(source['files'])}")
        if not gate_trees:
            lines.append(_gate_tree_line(gate_trees))
        else:
            disagreement = _tree_disagreement_line(source["tree_sha256"], gate_trees)
            if disagreement is not None:
                lines.append(disagreement)
        # D-26: the header says whether the tree the gates ran on was clean, so a bundle
        # built on top of uncommitted edits cannot pass for a bundle of the commit.
        clean = source.get("working_tree_clean")
        state_text = "clean" if clean is True else "dirty" if clean is False else "<not recorded>"
        lines.append(f"working_tree: {state_text} ({source.get('commit_kind', 'git')})")
        if clean is False:
            lines.append(
                "source_tree_reading: the digest above is the tree as it stood when it was measured, "
                "with the evidence files present, not the tree of commit "
                f"{source['commit']} on its own; checking that pair against git will find no such "
                "commit, and this line is the reason. The run the digest comes from is the run the "
                "checklist cites in section 5.")
    lines.append(_provider_state_line(conn, project, commit, m2=provenance is not None))
    if provenance is not None:
        if provenance.get("snapshot_sql_sha256"):
            lines.append(f"Restored snapshot SQL sha256: {provenance['snapshot_sql_sha256']}")
            lines.append(f"Exact restored manifest (m2-row-state.json) sha256: "
                         f"{provenance['snapshot_manifest_sha256']}")
        else:
            lines.append("UNVERIFIED RESTORE: this render is not eligible for M2 approval.")
        lines.append(f"Candidate scope: bundle_hash covers only bundle.version_ids "
                     f"({len(bundle['version_ids'])} candidate artifact versions). It does not cover "
                     "the restored artifact_version table or the rendered text.")
        if snapshot_versions := provenance.get("snapshot_artifact_version"):
            lines.append(f"Separate restored artifact_version table: {snapshot_versions['rows']} rows, "
                         f"sha256 fingerprint {snapshot_versions['sha256']}; not the bundle hash preimage.")
        lines.append("Exact render: use the detached render receipt with this unmodified text.")
        battery_ref = db.q1(conn, "SELECT v.storage_ref FROM artifact_version v "
                            "JOIN artifact a ON a.id=v.artifact_id WHERE a.logical_name=%s AND v.id=ANY(%s)",
                            ("m2_gate/m1-battery-record.json", list(bundle["version_ids"])))
        if battery_ref:
            record = json.loads(store.get(battery_ref["storage_ref"]))
            lines.append(f"live_validation: CI run {record['run_id']}, {len(record['gates'])} successful "
                         "battery executions on the named tree. Start times and exit codes are in "
                         "the run's evidence.json, not in the attached battery summary. "
                         "This is separate from the M2 results and claims no live provider call.")
            checkout = record.get("source_checkout_status")
            if checkout is not None:
                paths_out = ", ".join(checkout["untracked_outside_digest_roots"]) or "none"
                paths_in = ", ".join(checkout["untracked_covered_paths"]) or "none"
                tracked = ", ".join(checkout["modified_tracked_paths"]) or "none"
                lines.append(f"Native battery checkout at start (clean={record['source_working_tree_clean']}): "
                             f"untracked paths outside the covered digest were under {paths_out}; "
                             f"untracked paths inside the digest: {paths_in}; modified tracked paths: {tracked}. "
                             "This is distinct from the assembly checkout above.")
                untracked = ", ".join(checkout["untracked_paths"]) or "none"
                lines.append(f"Exact untracked paths at native battery start: {untracked}.")
        else:
            lines.append("live_validation: unknown (matching CI battery record not attached; "
                         "no live provider call is claimed)")
    else:
        lines.append(_live_validation(conn, bundle))
    if pack_pair:
        lines.append(
            f"pack_pair: {project['frontend_pack_id']}@{pack_pair['frontend_version']} + "
            f"{project['backend_pack_id']}@{pack_pair['backend_version']} "
            f"(certified {pack_pair['certified_at'].astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}; "
            f"FIXTURE cert_run_id={pack_pair['cert_run_id']}: no certification run has happened, "
            f"certification is M6 work)"
        )
    else:
        lines.append("pack_pair: <not certified>")
    lines.append(f"pipeline_version: {project['pipeline_version']}")
    lines.append(f"inner_repairs_used: {stage['inner_repairs_used']} of {stage['max_inner_repairs']}")
    lines.append(f"rounds_so_far: {_round_label(stage['outer_round'], stage['max_outer_rounds'])}")
    lines.append("round_source: outer_round is derived from the review rows for this stage "
                 "(one row per review, highest round + 1 for the next bundle), not from a counter")
    lines.append("attempts:")
    attempts = db.q(
        conn,
        """
        SELECT a.*, m.family
          FROM attempt a
          LEFT JOIN model_registry m ON m.provider_id = a.provider_id AND m.model_id = a.model_id
         WHERE a.stage_id = %s AND a.outer_round = %s
         ORDER BY a.inner_index, a.kind, a.started_at
        """,
        (stage["id"], stage["outer_round"]),
    )
    if provenance is not None:
        lines.append("--- assembly bookkeeping (not CI or model-call evidence) ---")
        for attempt in attempts:
            decisions = db.scalar(conn, "SELECT count(*) FROM routing_decision WHERE attempt_id=%s", (attempt["id"],))
            lines.append(f"- id={attempt['id']} pin={attempt['pinned_model_id']}@{attempt['pinned_provider_id']} "
                         f"routing_decisions={decisions}; metadata output only; stored row fields: "
                         f"write_status={attempt['status']} transport={attempt['serving_transport'] or '-'} "
                         f"serving={attempt['serving_model_id'] or '-'}@{attempt['serving_provider_id'] or '-'} "
                         f"deviation={'yes' if attempt['is_deviation'] else 'no'} "
                         f"prompt_hash={attempt['prompt_hash']} input_bundle_hash={attempt['input_bundle_hash']}")
        lines.append("Stored transport and serving fields do not mean a transport was invoked. "
                     "No model call or usage is measured by this assembly. "
                     "These rows are excluded from served calls and deviation evidence.")
        lines += _m2_snapshot_attempts(conn, provenance.get("snapshot_project_id"))
        return lines
    if not attempts:
        lines.append("- <none>")
    reductions = [a for a in attempts if a.get("reduction_record")]
    if reductions:
        lines.append("--- context reduction ---")
        for attempt in reductions:
            record = attempt["reduction_record"]
            if isinstance(record, str):
                record = json.loads(record)
            lines.append(
                f"- attempt={attempt['id']} pack={record['pack_hash'][:12]} "
                f"reduced={'yes' if record['reduced'] else 'no'} tokens={record['tokens']} "
                f"removed={','.join(record['removed']) or '-'} "
                f"summarised={','.join(record['summarised']) or '-'} "
                f"kept_protected={','.join(record['kept_protected']) or '-'}")
    lines.extend(_deviation_section(stage, attempts))
    if stage.get("waiting_reason"):
        lines.append(f"- stage disposition: state={stage['state']} repairs_used="
                     f"{stage['inner_repairs_used']} reason={stage['waiting_reason']}")
    for attempt in attempts:
        lines.append(
            f"- id={attempt['id']} kind={attempt['kind']} round={attempt['outer_round']} "
            f"inner={attempt['inner_index']} tier={attempt['tier']} provider={attempt['provider_id']} "
            f"model={attempt['model_id']} family={attempt['family']} status={attempt['status']} "
            f"error_class={attempt['error_class'] or '-'} retries={attempt['retry_count']} "
            f"pack={(attempt['pack_hash'] or '-')[:12]} "
            f"pinned={attempt['pinned_model_id'] or '-'}@{attempt['pinned_provider_id'] or '-'} "
            f"serving={(attempt['serving_model_id'] or '-')}@{attempt['serving_provider_id'] or '-'} "
            f"transport={attempt['serving_transport'] or '-'} "
            f"deviation={'yes' if attempt['is_deviation'] else 'no'} "
            f"prompt_hash={attempt['prompt_hash'][:12]} "
            f"input_bundle_hash={attempt['input_bundle_hash'][:12]}"
        )
    return lines


def _m2_snapshot_attempts(conn: psycopg.Connection, project_id: str | None) -> list[str]:
    if project_id is None:
        return ["No verified restored snapshot project is attached to this assembly."]
    lines = ["--- same-run synthetic row-state snapshot (not the battery's test databases) ---"]
    rows = db.q(conn, """
        SELECT p.id AS project_id, s.id AS stage_id, s.stage_key, a.id, a.kind, a.status,
               a.error_class, a.serving_transport, a.serving_model_id, a.is_deviation,
               (SELECT count(*) FROM routing_decision d WHERE d.attempt_id=a.id) AS decisions
          FROM attempt a JOIN stage s ON s.id=a.stage_id JOIN project p ON p.id=s.project_id
         WHERE p.id=%s ORDER BY s.stage_key, a.inner_index, a.id
        """, (project_id,))
    if not rows:
        return [*lines, "No attempt rows found for the attached project; no call count claimed."]
    stubs = sum(r["status"] == "ok" and r["serving_transport"] == "stub" and r["decisions"] == 1 for r in rows)
    unserved = sum(not r["serving_transport"] for r in rows)
    live = sum(r["serving_transport"] in ("live", "browser") for r in rows)
    lines.append(f"Project {project_id}: {len(rows)} attempts, {sum(r['decisions'] for r in rows)} routing "
                 f"decisions; {stubs} routed stub completions; {unserved} unserved; "
                 f"{live} recorded live/browser provider calls.")
    for row in rows:
        serving = (f"recorded transport={row['serving_transport']} model={row['serving_model_id']} "
                   f"deviation={'yes' if row['is_deviation'] else 'no'}"
                   if row["serving_transport"] else "unserved")
        lines.append(f"- project={row['project_id']} stage={row['stage_key']}:{row['stage_id']} "
                     f"id={row['id']} kind={row['kind']} status={row['status']} "
                     f"error={row['error_class'] or '-'} routing_decisions={row['decisions']} {serving}")
    return lines


def _deviation_section(stage: dict[str, Any], attempts: list[dict[str, Any]]) -> list[str]:
    """Every deviating served call by name, and an explicit zero-deviation statement.

    An absent section is not evidence that nothing deviated, so the section is written even when
    there is nothing to enumerate. The rows are read and never recomputed: the attempt row is the
    authoritative record of what served it, and the bundle represents that row. Each line carries
    the transport, so a stub attempt can never be read as a live call that deviated, and the
    counts separate the two rather than adding them together.
    """
    lines = ["--- model deviations ---"]
    served = [a for a in attempts if a.get("serving_model_id") is not None]
    deviating = [a for a in served if a.get("is_deviation")]
    unrecorded = [a for a in attempts
                  if a.get("status") == "ok" and a.get("serving_model_id") is None]
    lines.append(
        f"served calls in this round: {len(served)} "
        f"(live {sum(1 for a in served if a.get('serving_transport') == 'live')}, "
        f"stub {sum(1 for a in served if a.get('serving_transport') == 'stub')}, "
        f"browser {sum(1 for a in served if a.get('serving_transport') == 'browser')})")
    lines.append(
        f"deviating served calls: {len(deviating)} "
        f"(live {sum(1 for a in deviating if a.get('serving_transport') == 'live')}, "
        f"stub {sum(1 for a in deviating if a.get('serving_transport') == 'stub')}, "
        f"browser {sum(1 for a in deviating if a.get('serving_transport') == 'browser')})")
    for attempt in deviating:
        lines.append(
            f"- attempt={attempt['id']} stage={stage['stage_key']} "
            f"pinned={attempt.get('pinned_model_id') or '-'}@{attempt.get('pinned_provider_id') or '-'} "
            f"serving={attempt['serving_model_id']}@{attempt.get('serving_provider_id') or '-'} "
            f"transport={attempt.get('serving_transport') or '-'} "
            f"reason={attempt.get('deviation_reason') or '<none recorded>'}")
    if not deviating:
        lines.append("zero-deviation statement: no attempt in this round served a model other than "
                     "the one it was pinned to, so there is no deviating served call to enumerate.")
    if unrecorded:
        lines.append(f"pre-step-9 provenance: {len(unrecorded)} completed attempt(s) in this round "
                     "carry no serving facts, so they are neither counted as served calls nor "
                     "counted as evidence of zero deviation.")
    return lines


def _gate_summary(conn: psycopg.Connection, bundle: dict[str, Any], *,
                  provenance: dict[str, Any] | None = None) -> list[str]:
    results = gates.results_for_bundle(conn, bundle["id"])
    origin = provenance.get("origins", {}) if provenance is not None else {}
    version_label = ("materialized M2 fixture version | evidence origin" if provenance is not None
                     else "gate_def_version")
    lines = ["2. GATE SUMMARY TABLE",
             f"gate_id | blocking | status | blocker | major | minor | duration_ms | {version_label}"]
    if not results:
        lines.append("<none recorded>")
    for result in results:
        counts = gates.counts(conn, result["id"])
        lines.append(
            f"{result['gate_def_id']} | {'yes' if result['blocking'] else 'no'} | {result['status']} | "
            f"{counts['blocker']} | {counts['major']} | {counts['minor']} | "
            f"{result['duration_ms']} | {result['gate_def_version']}"
            + (f" | {origin.get(result['gate_def_id'], 'not recorded')}" if provenance is not None else "")
        )
    reasons = db.q(
        conn,
        """
        SELECT DISTINCT d.id, d.version, d.version_reason
          FROM gate_result r JOIN gate_def d ON d.id = r.gate_def_id AND d.version = r.gate_def_version
         WHERE r.bundle_id = %s AND d.version_reason <> ''
         ORDER BY d.id
        """,
        (bundle["id"],),
    )
    for row in reasons:
        lines.append(f"version reason {row['id']} v{row['version']}: {row['version_reason']}")
    diff = gate_set_diff(conn, bundle["id"])
    stage_key = db.scalar(conn, "SELECT stage_key FROM stage WHERE id=%s", (bundle["stage_id"],))
    gate_source = "catalog"
    if stage_key == "m2_gate":
        gate_source = "M2 gate-set fixture"
        lines.append("M2 definition: fixtures/m2_gate_set.json; change record: "
                     "fixtures/m2_gate_set_changes.json. The renderer's covered fixture bytes are:")
        for name in ("m2_gate_set.json", "m2_gate_set_changes.json"):
            path = paths.fixtures_dir() / name
            lines.append(f"  fixtures/{name} sha256 {sha256(path.read_bytes()).hexdigest()}")
        lines.append("The comparison reads the definition fixture. Assembly materializes the nine "
                     "definitions into gate_def to store gate results; it does not read the M2 set "
                     "out of the exported workflow catalog.")
        if provenance and provenance.get("snapshot_gate_def_count") is not None:
            lines.append(f"Restored baseline gate_def rows: {provenance['snapshot_gate_def_count']} "
                         "before the assembly definitions were recorded.")
    lines.append(
        f"gate set: {diff['rendered_count']} rendered, {diff['expected_count']} expected from the "
        f"{gate_source}; missing {diff['missing'] or 'none'}, unexpected {diff['extra'] or 'none'}, "
                     f"version changed {diff['version_changed'] or 'none'}"
                     + (f", blocking changed {diff['blocking_changed'] or 'none'}" if stage_key == "m2_gate" else ""))
    lines.append(
        f"gate set diff vs previous ({diff['previous']}): added {diff['added'] or 'none'}, "
        f"removed {diff['removed'] or 'none'}, version bumped {diff['bumped'] or 'none'}")
    return lines


def _waivers(conn: psycopg.Connection, project: dict[str, Any]) -> list[str]:
    lines = ["3. WAIVERS IN EFFECT", "fingerprint | reason | approver | expires"]
    waivers = gates.active_waivers(conn, project["id"])
    if not waivers:
        lines.append("<none>")
    for waiver in waivers:
        lines.append(
            f"{waiver['finding_fingerprint']} | {waiver['reason']} | {waiver['approver']} | "
            f"{waiver['expires_at'].date().isoformat()}"
        )
    return lines


def _raw_output(conn: psycopg.Connection, store: ArtifactStore, bundle: dict[str, Any]) -> list[str]:
    results = gates.results_for_bundle(conn, bundle["id"])
    failing = [r for r in results if r["status"] in ("fail", "error")]
    passing = [r for r in results if r["status"] not in ("fail", "error")]

    def worst(result: dict[str, Any]) -> int:
        counts = gates.counts(conn, result["id"])
        ranks = [rank for sev, rank in SEVERITY_ORDER.items() if counts[sev]]
        return min(ranks) if ranks else 99

    failing.sort(key=lambda r: (worst(r), r["gate_def_id"]))
    passing.sort(key=lambda r: r["gate_def_id"])

    lines = ["4. RAW GATE OUTPUT"]
    if not results:
        lines.append("<no gate results recorded>")
        return lines
    index = 0
    for result in failing:
        index += 1
        counts = gates.counts(conn, result["id"])
        findings = gates.findings_for(conn, result["id"])
        omitted = max(0, len(findings) - MAX_FINDINGS_PER_GATE)
        lines.append(
            f"[{index}] {result['gate_def_id']} | {result['status']} | "
            f"blocking={'yes' if result['blocking'] else 'no'} | "
            f"findings: {len(findings)} (blocker {counts['blocker']}, major {counts['major']}, "
            f"minor {counts['minor']}) | omitted: {omitted}"
        )
        lines.append(f"$ {result['command']}")
        lines.append("```")
        lines.append(store.get(result["raw_output_ref"]).rstrip("\n"))
        for finding in findings[:MAX_FINDINGS_PER_GATE]:
            lines.append(
                f"{finding['severity']} {finding['rule_id']} {finding['location']}: {finding['message']} "
                f"[fp:{finding['fingerprint']}]"
            )
        if omitted:
            lines.append(f"... {omitted} more findings omitted (cap {MAX_FINDINGS_PER_GATE} per gate)")
        lines.append("```")
    for result in passing:
        index += 1
        parser = db.q1(conn, "SELECT parser FROM gate_def WHERE id = %s AND version = %s",
                       (result["gate_def_id"], result["gate_def_version"]))
        if parser is not None and parser["parser"] == "raw":
            # A raw gate's evidence is its output, not a count: always show it.
            lines.append(
                f"[{index}] {result['gate_def_id']} | {result['status']} | "
                f"blocking={'yes' if result['blocking'] else 'no'} | raw | "
                f"duration {result['duration_ms']}ms"
            )
            lines.append(f"$ {result['command']}")
            lines.append("```")
            lines.append(store.get(result["raw_output_ref"]).rstrip("\n"))
            lines.append("```")
            continue
        if result["score"] is not None:
            thresholds = result["thresholds_json"] or {}
            numeric = {key: value for key, value in thresholds.items()
                       if isinstance(value, (int, float)) and not isinstance(value, bool)}
            if "min_score" in numeric:
                suffix = f"score {result['score']} >= threshold {numeric['min_score']}"
            elif numeric:
                listed = ", ".join(f"{key} {value}" for key, value in sorted(numeric.items()))
                suffix = f"score {result['score']} against threshold {listed}"
            else:
                suffix = f"score {result['score']}"
            lines.append(
                f"[{index}] {result['gate_def_id']} | {result['status']} | "
                f"blocking={'yes' if result['blocking'] else 'no'} | {suffix} | "
                f"duration {result['duration_ms']}ms"
            )
        else:
            lines.append(
                f"[{index}] {result['gate_def_id']} | {result['status']} | "
                f"blocking={'yes' if result['blocking'] else 'no'} | findings: 0 | "
                f"duration {result['duration_ms']}ms"
            )
    return lines


def _checklist(conn: psycopg.Connection, store: ArtifactStore, stage: dict[str, Any],
               catalog: dict[str, Any], *, bundle: dict[str, Any] | None = None) -> list[str]:
    lines = ["5. CHECKLIST"]
    output = (_bundle_agent_output(conn, store, stage, bundle) if bundle is not None
              else _agent_output(conn, store, stage))
    filled = {item["id"]: item for item in output.get("checklist", [])}
    expected = (output.get("checklist", []) if stage["stage_key"] == "m2_gate"
                else catalog.get("checklists", {}).get(stage["stage_key"], []))
    if not expected:
        lines.append("<no checklist defined for this stage>")
        return lines
    for item in expected:
        entry = filled.get(item["id"])
        if entry is None:
            lines.append(f"{item['id']} | MISSING | evidence: - | reason: item not filled by the author")
            continue
        reason = entry.get("reason") or "-"
        lines.append(
            f"{item['id']} | {entry.get('status', 'missing')} | evidence: {entry.get('evidence') or '-'} | "
            f"reason: {reason}"
        )
        if stage["stage_key"] == "m2_gate" and item.get("text"):
            lines.append(f"  criterion: {item['text']}")
    return lines


def _prior_round(conn: psycopg.Connection, stage: dict[str, Any]) -> list[str]:
    lines = ["6. PRIOR ROUND"]
    if stage["outer_round"] <= 1:
        lines.append("<none: round 1>")
        return lines
    previous = db.q(
        conn,
        """
        SELECT r.* FROM review r
         WHERE r.stage_id = %s AND r.outer_round < %s AND r.verdict <> 'pass'
         ORDER BY r.outer_round DESC, r.created_at DESC
        """,
        (stage["id"], stage["outer_round"]),
    )
    if not previous:
        lines.append("<none: no earlier failing review>")
        return lines
    review = previous[0]
    defects = db.q(conn, "SELECT * FROM defect WHERE review_id = %s ORDER BY local_id", (review["id"],))
    lines.append(f"review {review['id']} round {review['outer_round']} verdict {review['verdict']}")
    for defect in defects:
        change_log = defect.get("change_log") or {}
        lines.append(
            f"{defect['local_id']} | {defect['severity']} | {defect['location']} | "
            f"defect: {defect['description']} | required fix: {defect['required_fix']} | "
            f"change: {change_log.get('status', 'not recorded')}: {change_log.get('change', '-')} | "
            f"verification: {change_log.get('verification', '-')}"
        )
    return lines


def _artifact_section(conn: psycopg.Connection, store: ArtifactStore, bundle: dict[str, Any],
                      stage: dict[str, Any], defect_locations: list[str]) -> list[str]:
    lines = ["7. ARTIFACTS, upstream first"]
    rows = artifacts.describe(conn, bundle["version_ids"])
    rows.sort(key=lambda r: (r["stage_ord"], r["logical_name"]))
    previous = previous_bundle(conn, bundle)
    previous_ids = set(previous["version_ids"]) if previous else set()
    previous_by_name: dict[str, dict[str, Any]] = {}
    if previous:
        for row in artifacts.describe(conn, previous["version_ids"]):
            previous_by_name[row["logical_name"]] = row

    for row in rows:
        content = store.get(row["storage_ref"])
        name = row["logical_name"]
        header = (f"--- {name} | v{row['version_no']} | kind={row['kind']} | status={row['status']} | "
                  f"sha256={row['content_hash'][:12]}")
        pointed_at = any(name in location for location in defect_locations) or name in REQUIRED_FULL_TEXT
        if previous and row["id"] in previous_ids and not pointed_at:
            lines.append(header + f" | unchanged since round {stage['outer_round'] - 1} ---")
            continue
        old = previous_by_name.get(name)
        if previous and old and row["kind"] == "code" and not pointed_at:
            diff = "".join(
                difflib.unified_diff(
                    store.get(old["storage_ref"]).splitlines(keepends=True),
                    content.splitlines(keepends=True),
                    fromfile=f"{name} v{old['version_no']}",
                    tofile=f"{name} v{row['version_no']}",
                )
            )
            lines.append(header + f" | mode=diff vs v{old['version_no']} ---")
            lines.append("```diff")
            lines.append(diff.rstrip("\n"))
            lines.append("```")
            continue
        if len(content) > FULL_TEXT_LIMIT and not pointed_at:
            lines.append(header + f" | mode=summary (over {FULL_TEXT_LIMIT} chars; full text on request) ---")
            lines.append(f"{len(content)} chars, {content.count(chr(10)) + 1} lines")
            continue
        if name in REQUIRED_FULL_TEXT:
            mode = "full (the round-3 verdict requires this file in full)"
        else:
            mode = "full (defect location)" if pointed_at and previous else "full"
        lines.append(header + f" | mode={mode} ---")
        lines.append(content.rstrip("\n"))
        lines.append(f"--- end {name} ---")
    return lines


def _activation_block(commit: str | None) -> list[str]:
    """What authorised a provider call in the tree this bundle names, and on whose decision."""
    lines = ["--- activation evidence ---"]
    if commit is None:
        lines.append("<not recorded: this bundle names no git commit, so there is no committed "
                     "allowlist to read; nothing here is claimed about activation>")
        return lines
    try:
        entries = activation.entries_at(paths.ROOT, commit)
    except activation.ActivationRefused as refused:
        lines.append(f"<not readable at {commit[:12]}: {refused}>")
        return lines
    if not entries:
        lines.append(f"the allowlist at {commit[:12]} holds no entry: no provider is activated in "
                     "the tree this bundle names, so that tree authorises no provider call")
        return lines
    for entry in entries:
        carried = str(entry.get("record_sha256") or "")
        lines.append(f"provider {entry.get('provider')}: activated_on {entry.get('activated_on')}, "
                     f"record {entry.get('record_path')}, sha256 {carried[:12]}")
        try:
            text = activation.record_at(paths.ROOT, commit, str(entry.get("record_path")))
        except activation.ActivationRefused as refused:
            lines.append(f"  the record at {commit[:12]}: <not there: {refused}>")
            continue
        digest = sha256_text(text)
        lines.append(f"  the record at {commit[:12]} hashes to {digest[:12]} and the entry carries "
                     f"{carried[:12]}: {'match' if digest == carried else 'MISMATCH'}")
        quote = str(entry.get("decision_quote") or "")
        lines.append("  the quoted decision appears in that record: "
                     f"{'yes' if quote and quote in text else 'NO'}")
    lines.append("an allowlist entry is one of two conditions on a call; the terms row below is "
                 "the other, and both are read on every call")
    return lines


def _dormant_block(conn: psycopg.Connection, project: dict[str, Any],
                   commit: str | None, *, provenance: dict[str, Any] | None = None) -> list[str]:
    """Every provider the build implements and the tree does not activate, and what this project
    did with it. A provider with no entry is dormant: not a fallback, not a spare."""
    lines = ["--- dormant isolation ---"]
    registry = db.q(conn, "SELECT provider_id, count(*) AS models, "
                          "count(*) FILTER (WHERE enabled) AS enabled FROM model_registry "
                          "GROUP BY provider_id ORDER BY provider_id")
    if not registry:
        lines.append("<no model registry row: nothing is implemented, so nothing is dormant>")
        return lines
    if commit is None:
        lines.append("<not recorded: no commit to read the allowlist from, so which providers are "
                     "dormant is not claimed; the row counts below are still what this project did>")
        live: set[str] = set()
    else:
        try:
            live = {str(entry.get("provider")) for entry in activation.entries_at(paths.ROOT, commit)}
        except activation.ActivationRefused as refused:
            lines.append(f"<the allowlist at {commit[:12]} is not readable: {refused}>")
            live = set()
    snapshot_id = provenance.get("snapshot_project_id") if provenance is not None else None
    if provenance is not None:
        assembly_pins = db.scalar(conn, "SELECT count(*) FROM stage_model_pin WHERE stage_key='m2_gate'")
        scoped_pins = (db.scalar(conn, "SELECT count(*) FROM stage_model_pin p JOIN stage s "
                                 "ON s.stage_key=p.stage_key WHERE s.project_id=%s AND p.stage_key<>'m2_gate'",
                                 (snapshot_id,)) if snapshot_id else "not recorded")
        lines.append(f"Global stage-key pin rows: verified restored baseline "
                     f"{provenance.get('snapshot_pin_count') if snapshot_id else 'not recorded'}; "
                     f"assembly m2_gate definitions {assembly_pins}. Pins have no project_id. "
                     f"Snapshot-project applicable physical rows {scoped_pins} (join on its stage keys); references "
                     "count primaries and fallback slots separately.")
    for row in registry:
        provider = row["provider_id"]
        pins = db.scalar(
            conn,
            """
            SELECT count(*) FROM stage_model_pin p JOIN model_registry m
              ON m.id = p.primary_model_id OR m.id = ANY(p.fallback_model_ids)
             WHERE m.provider_id = %s
            """,
            (provider,),
        )
        decisions = db.scalar(
            conn,
            """
            SELECT count(*) FROM routing_decision d JOIN attempt a ON a.id = d.attempt_id
              JOIN stage s ON s.id = a.stage_id
             WHERE s.project_id = %s AND d.provider_id = %s
            """,
            (project["id"], provider),
        )
        attempts = db.scalar(
            conn,
            """
            SELECT count(*) FROM attempt a JOIN stage s ON s.id = a.stage_id
             WHERE s.project_id = %s AND a.provider_id = %s
            """,
            (project["id"], provider),
        )
        elsewhere = db.q(
            conn,
            """
            SELECT p.name AS project, count(*) AS attempts
              FROM attempt a JOIN stage s ON s.id = a.stage_id
              JOIN project p ON p.id = s.project_id
             WHERE a.provider_id = %s AND s.project_id <> %s
             GROUP BY 1 ORDER BY 1
            """,
            (provider, project["id"]),
        )
        database_wide = db.scalar(
            conn,
            """
            SELECT count(*) FROM attempt a JOIN stage s ON s.id = a.stage_id
             WHERE a.provider_id = %s
            """,
            (provider,),
        )
        head = f"provider {provider}: "
        if provider in live:
            head += "activated"
        elif commit is None:
            head += "activation state not recorded here"
        else:
            head += f"dormant, no allowlist entry at {commit[:12]}"
        # The counts are scoped, and the line says what they are scoped to. "attempts 0" for a
        # provider this project never called reads as "the router cannot call it", which is the
        # opposite of what a dormant provider means and the opposite of what the bake-off did: the
        # live calls the bake-off made were made in another database entirely.
        if provenance is not None:
            def refs_for(project_id: str, provider_id: str, *, assembly: bool) -> str:
                counts = db.q1(conn, """
                    SELECT count(*) FILTER (WHERE ref.is_primary) AS primary_count,
                           count(*) FILTER (WHERE NOT ref.is_primary) AS fallback_count
                      FROM stage_model_pin p JOIN stage s ON s.stage_key=p.stage_key
                     CROSS JOIN LATERAL (
                         SELECT p.primary_model_id AS id, true AS is_primary
                         UNION ALL SELECT unnest(p.fallback_model_ids), false
                     ) ref JOIN model_registry m ON m.id=ref.id
                     WHERE s.project_id=%s AND (p.stage_key='m2_gate')=%s AND m.provider_id=%s
                    """, (project_id, assembly, provider_id))
                assert counts is not None
                return f"{counts['primary_count']} primary / {counts['fallback_count']} fallback"

            source_ref = refs_for(snapshot_id, provider, assembly=False) if snapshot_id else "not established"
            lines.append(head + f"; registry models {row['models']} ({row['enabled']} enabled), "
                         f"snapshot-project applicable references {source_ref}, "
                         f"assembly references {refs_for(project['id'], provider, assembly=True)}; "
                         f"bundle project attempt rows {attempts}, {decisions} routing decisions; "
                         f"other-project attempt rows {database_wide - attempts} (not served-call counts)")
            continue
        lines.append(head + f"; registry models {row['models']} ({row['enabled']} enabled), "
                     f"stage pins naming it {pins}, routing decisions in this project {decisions}, "
                     f"attempts in this project {attempts}, attempts to it in this database "
                     f"{database_wide}"
                     + (" (" + ", ".join(f"{item['project']} {item['attempts']}"
                                        for item in elsewhere) + " in other projects)"
                        if elsewhere else
                        "; no other project in this database has called it"))
    if commit is not None and all(row["provider_id"] in live for row in registry):
        lines.append("every provider in the registry holds an allowlist entry at this commit: "
                     "nothing is dormant")
    else:
        lines.append("a provider with no entry is refused by name before a transport is built, and "
                     "the counts above are what this project did with it")
    # No provider is named here, and that is a rule rather than an oversight: a provider name in
    # orchestration code means a provider change would mean editing the orchestrator, which is the
    # boundary test_m2_step2_adapter_boundary holds. The bake-off's own record is where the provider
    # belongs.
    lines.append("the counts above are per project and per database, and a zero is a zero in this "
                 "database: the milestone's live calls were the bake-off's, made in the bake-off's "
                 "own database and recorded in "
                 "docs/00-m0-decisions/16-bakeoff-tiers-2026-12-12.md, so they are cited there rather "
                 "than counted here")
    return lines


def _terms_block(conn: psycopg.Connection, project: dict[str, Any]) -> list[str]:
    """The terms row behind every provider this database knows, in the row's own words, with the
    gate's own verdict. A draft is printed as a draft, never as a review."""
    lines = ["--- terms review ---"]
    providers = db.q(conn, "SELECT id FROM provider ORDER BY id")
    if not providers:
        lines.append("<no provider row in this database: nothing to say about terms>")
        return lines
    for provider_row in providers:
        provider = provider_row["id"]
        state = terms.state(conn, provider)
        row = terms.current(conn, provider)
        if row is None:
            newest = terms.latest(conn, provider)
            lines.append(f"provider {provider}: no current terms row (state {state}); "
                         + (f"the newest row is superseded on {newest['superseded_on']}"
                            if newest else "no row has ever been written")
                         + ", so this provider is not usable and this bundle claims nothing "
                           "about its terms")
            continue
        review = (f"owner review {row['owner_review_ref']} recorded {row['owner_reviewed_on']}"
                  if row.get("owner_review_ref") else "DRAFT, no owner review recorded")
        lines.append(f"provider {provider}: state {state}, {review}; terms read on "
                     f"{row['reviewed_on']} by {row['reviewed_by']} from {row['terms_url']}")
        lines.append(f"  training: {row['training_terms']}")
        lines.append(f"  retention: {row['retention_terms']}")
        lines.append(f"  quota: {row['quota_terms']}")
        lines.append(f"  record {row['record_path']} at {str(row['record_commit'])[:12]}, "
                     f"sha256 {str(row['record_sha256'])[:12]}")
        drift = terms.drift(row)
        lines.append("  the record on disk matches the row: "
                     + ("yes" if drift is None else f"no, {drift}"))
        mismatch = terms.class_mismatch(conn, provider, row)
        lines.append("  the terms row and the provider row agree on the data classes: "
                     + ("yes" if mismatch is None else f"no, {mismatch}"))
        # The verdict is what the live gate would say today, not what this bundle's run did: a
        # paper or stubbed run never consults the gate, and a line saying "unusable" beside a
        # bundle that ran on that provider would be a contradiction the reviewer would have to
        # resolve. The refusal text is the gate's own, so the reason is never a paraphrase.
        try:
            terms.assert_usable(conn, provider, on=date.today())
        except terms.TermsRefused as refused:
            lines.append(f"  a live call would be refused today by the terms gate: {refused}")
        else:
            lines.append("  a live call would pass the terms gate today: yes")
    return lines


def _quota_block(conn: psycopg.Connection, project: dict[str, Any]) -> list[str]:
    """What a quota wall did to this project: where it parked, what it held, and whether resuming
    duplicated anything. No park is reported as no park, not as a clean run."""
    lines = ["--- quota-wall parking and resumption ---"]
    parks = db.q(
        conn,
        """
        SELECT e.id, e.ts, e.stage_id, e.payload_json, s.stage_key
          FROM event_log e LEFT JOIN stage s ON s.id = e.stage_id
         WHERE e.project_id = %s AND e.type = 'stage.capacity_park'
         ORDER BY e.id
        """,
        (project["id"],),
    )
    if not parks:
        lines.append("no capacity park is recorded for this project, so this bundle claims nothing "
                     "about parking or resumption; a run that never hit a wall is not evidence "
                     "that a wall is handled")
    for park in parks:
        payload = park["payload_json"] or {}
        before = db.scalar(
            conn,
            "SELECT count(*) FROM attempt a JOIN stage s ON s.id = a.stage_id "
            "WHERE s.id = %s AND a.started_at <= %s",
            (park["stage_id"], park["ts"]),
        )
        after = db.scalar(
            conn,
            "SELECT count(*) FROM attempt a JOIN stage s ON s.id = a.stage_id "
            "WHERE s.id = %s AND a.started_at > %s",
            (park["stage_id"], park["ts"]),
        )
        lines.append(f"park {park['id']} at {park['ts'].isoformat()}: stage {park['stage_key']}, "
                     f"availability {payload.get('availability')}, data class "
                     f"{payload.get('data_class')}, candidates {payload.get('candidates')}; "
                     f"attempts before it {before}, after it {after}")
        lines.append("  a park writes no attempt, so it consumes no retry and fabricates no output")
    duplicates = db.q(
        conn,
        """
        SELECT s.stage_key, a.outer_round, a.inner_index, count(*) AS done
          FROM attempt a JOIN stage s ON s.id = a.stage_id
         WHERE s.project_id = %s AND a.status = 'ok'
         GROUP BY 1, 2, 3 HAVING count(*) > 1
         ORDER BY 1, 2, 3
        """,
        (project["id"],),
    )
    if duplicates:
        for row in duplicates:
            lines.append(f"completed work appears {row['done']} times for {row['stage_key']} round "
                         f"{row['outer_round']} inner {row['inner_index']}: resumption duplicated it")
    else:
        lines.append("completed attempts per stage round and inner index appear once each: this "
                     "project's own rows show no duplicated completed work")
    return lines


def _unmeasured_block(conn: psycopg.Connection, project: dict[str, Any],
                      bundle: dict[str, Any]) -> list[str]:
    """What this bundle does not measure. Written even when the list is short, because a bundle
    that stays silent about a gap reads as a bundle that has none."""
    # The critic pass is excluded from both token questions: it is the stub, it reports no usage, and
    # counting it as an unmeasured provider call would say a stage's tokens are unknown when nothing
    # about its token rate changed.
    lines = ["--- unmeasured or incomplete results ---"]
    findings: list[str] = []
    unmeasured = db.q(
        conn,
        """
        SELECT s.stage_key, count(*) AS calls FROM attempt a JOIN stage s ON s.id = a.stage_id
         WHERE s.project_id = %s AND s.stage_key <> 'm2_gate' AND a.status = 'ok' AND NOT a.usage_available
           AND a.kind <> 'critic'
         GROUP BY 1 ORDER BY 1
        """,
        (project["id"],),
    )
    for row in unmeasured:
        findings.append(f"tokens are unmeasured for {row['calls']} completed {row['stage_key']} "
                        "call(s): the provider reported no usage, and no figure is inferred")
    thin = db.q(
        conn,
        """
        SELECT s.stage_key, count(*) AS calls FROM attempt a JOIN stage s ON s.id = a.stage_id
         WHERE s.project_id = %s AND s.stage_key <> 'm2_gate' AND a.status = 'ok' AND a.usage_available
           AND a.kind <> 'critic'
         GROUP BY 1 HAVING count(*) < 3 ORDER BY 1
        """,
        (project["id"],),
    )
    for row in thin:
        findings.append(f"tokens per call for {row['stage_key']} rest on {row['calls']} measured "
                        "call(s), which is a sample and not a rate")
    if db.q(conn, "SELECT 1 FROM stage WHERE project_id = %s AND stage_key = 'm2_gate'",
            (project["id"],)):
        # The stage's own gaps live in a fixture next to the gate set, so the paragraph is
        # regenerated for this stage instead of being replayed from the M1 bundle's text.
        path = paths.fixtures_dir() / "m2_unmeasured.json"
        findings.extend(json.loads(path.read_text(encoding="utf-8")))
    drafts = [row["id"] for row in db.q(conn, "SELECT id FROM provider ORDER BY id")
              if terms.state(conn, row["id"]) != "reviewed"]
    if drafts:
        findings.append("the terms review is not recorded for "
                        f"{', '.join(drafts)}: nothing about their terms is claimed here")
    carried = {row["gate_def_id"] for row in gates.results_for_bundle(conn, bundle["id"])}
    if any(gate.startswith("M2-") for gate in carried):
        for gate, name in {"M2-CANARY": "canary", "M2-EGRESS": "egress allowlist",
                           "M2-QUOTA": "token reconciliation"}.items():
            if gate not in carried:
                findings.append(f"the bundle does not carry {gate}: no {name} gate result is claimed")
    else:
        findings.append("this bundle does not measure the model bake-off, the canary, the egress "
                        "allowlist or the token reconciliation: the first three are separate gates and "
                        "the reconciliation is judged per attempt at the accounting boundary, and a "
                        "bundle that stayed silent about them would read as if it had run them")
    lines.extend(f"not measured: {finding}" for finding in findings)
    return lines


def _provider_state_line(conn: psycopg.Connection, project: dict[str, Any],
                        commit: str | None, *, m2: bool = False) -> str:
    """One line in the header naming the four provider states, with sections 9 and 10 named.

    The detail is in those sections; this line exists so a reviewer cannot read the header without
    seeing that a provider is dormant or that a terms row is a draft. It is one line for the same
    reason the source_tree and live_validation lines are one line each: the header is a summary, and
    a summary that grows paragraphs stops being read.
    """
    activated: list[str] = []
    if commit is not None:
        try:
            activated = sorted(str(entry.get("provider"))
                               for entry in activation.entries_at(paths.ROOT, commit))
        except activation.ActivationRefused:
            activated = []
    registry = [str(row["provider_id"]) for row in db.q(
        conn, "SELECT DISTINCT provider_id FROM model_registry ORDER BY provider_id")]
    dormant = sorted(set(registry) - set(activated))
    providers = [str(row["id"]) for row in db.q(conn, "SELECT id FROM provider ORDER BY id")]
    reviewed = [provider for provider in providers if terms.state(conn, provider) == "reviewed"]
    draft = [provider for provider in providers if terms.state(conn, provider) != "reviewed"]
    if commit is None:
        activated_text = "not recorded in this bundle (it names no commit)"
    else:
        activated_text = ", ".join(activated) or f"none at {commit[:12]}"
    if m2:
        from . import adapters

        return (f"providers: allowlist {activated_text}; coded network adapters "
                f"{', '.join(adapters.implemented()) or 'none'}; registry providers "
                f"{', '.join(providers) or 'none'}; adapter-only (no provider row) "
                f"{', '.join(sorted(set(adapters.implemented()) - set(providers))) or 'none'}; "
                "see section 9")
    return ("providers: activated " + activated_text
            + "; dormant (implemented, not activated) " + (", ".join(dormant) or "none")
            + "; terms reviewed " + (", ".join(reviewed) or "none")
            + "; terms draft, no owner review " + (", ".join(draft) or "none")
            + "; the evidence is section 9, the token arithmetic section 10")


def _provider_evidence(conn: psycopg.Connection, store: ArtifactStore, bundle: dict[str, Any],
                       stage: dict[str, Any], project: dict[str, Any], *,
                       provenance: dict[str, Any] | None = None) -> list[str]:
    """The provider-side facts a reviewer cannot read off the artifacts.

    Plan step 11 asks the bundle to carry activation evidence, dormant isolation, the terms
    review, quota-wall parking and resumption, and an explicit list of what is unmeasured. Each
    block is written whether or not it has something to show: an absent block reads as a clean
    bill, and this section exists to say the opposite when that is the truth.
    """
    source = _source_tree(conn, store, bundle, stage)
    commit = None
    if source is not None and source.get("commit_kind") == "git":
        commit = str(source["commit"])
    lines = ["9. PROVIDER EVIDENCE"]
    lines += _activation_block(commit)
    lines += _dormant_block(conn, project, commit, provenance=provenance)
    if provenance is not None:
        from . import adapters

        registered = {r["id"] for r in db.q(conn, "SELECT id FROM provider")}
        lines.append("Code adapter inventory (M2-ADAPTERS tests replay, not registration or activation):")
        for provider in adapters.implemented():
            if provider not in registered:
                lines.append(f"- {provider}: fixture replay only; no provider/model/terms row in this registry; "
                             "no live use is established.")
            else:
                lines.append(f"- {provider}: provider row present; see allowlist and terms evidence below.")
        if computed_c02 := provenance.get("c02_provider_terms"):
            lines.append(f"Computed C02 provider terms: {computed_c02['status']}. {computed_c02['evidence']}")
            if computed_c02.get("reason"):
                lines.append(f"  C02 open issues: {computed_c02['reason']}")
        if excluded := provenance.get("fixture_only_provider"):
            lines.append(f"C02 scoped exclusion: {excluded['id']}. {excluded['basis']}")
            lines.append(f"  Pre-transport refusal regression: {excluded['guard_test']}")
            lines.append(f"  {excluded['first_live_use']}")
        lines.append("Local slots are not external providers; draft local rows below are not external terms reviews.")
    lines += _terms_block(conn, project)
    lines += _quota_block(conn, project)
    lines += _unmeasured_block(conn, project, bundle)
    lines.append("")
    return lines


def _reconciliation_section(conn: psycopg.Connection, project: dict[str, Any]) -> list[str]:
    """Per stage, the estimate against what the provider reported, judged per direction by the
    newest recorded tolerance for that direction.

    The comparison is budget.reconciliation_verdict's, not a second copy of it: the bundle prints
    the verdict the accounting boundary applies, so a stage cannot be inside the tolerance there and
    outside it here. Each direction is judged by its own number, and a call that reported no usage,
    or that could not be judged in a direction, is named by id with its reason and never counted as
    reconciled: a zero that means unknown would read as a pass.
    """
    lines = ["10. RECONCILIATION"]
    rows = db.q(
        conn,
        """
        SELECT DISTINCT ON (direction) * FROM quota_tolerance
         ORDER BY direction, set_on DESC, id DESC
        """,
    )
    in_force = {str(row["direction"]): row for row in rows}
    if not in_force:
        lines.append("no quota tolerance is recorded, so nothing here is judged: the numbers below "
                     "are printed without a verdict and no stage is called reconciled")
    for direction in ("input", "output"):
        row = in_force.get(direction)
        if row is None:
            lines.append(f"tolerance on {direction}: none recorded, so nothing is judged in that "
                         "direction")
            continue
        source = f"{row['source']}"
        if row.get("measured_from_run"):
            source += f", measured from run {row['measured_from_run']}"
        # The wording says exactly what the query does: the newest recorded row for each direction,
        # applied to every stage in the table. Stamping a tolerance id on each attempt at call time
        # is the proper fix and is recorded as a follow-up; this sentence must not claim more than
        # that until it lands.
        lines.append(f"tolerance on {direction}: {row['tolerance_pct']}% from tolerance row "
                     f"{row['id']} (source {source}, set on {row['set_on']}), applied to every "
                     "stage below")
    lines.append("stage | calls measured | estimated in | reported in | delta in | delta in % | "
                 "verdict in | estimated out | reported out | delta out | delta out % | "
                 "verdict out | call verdict")
    attempts = db.q(
        conn,
        """
        SELECT a.*, s.stage_key FROM attempt a JOIN stage s ON s.id = a.stage_id
         WHERE s.project_id = %s AND a.status = 'ok'
         ORDER BY s.stage_key, a.started_at
        """,
        (project["id"],),
    )
    if not attempts:
        # No judged call, but a call that was never measured may still exist below, and it is the
        # one a reviewer most needs to see, so this does not return here.
        lines.append("<no completed attempt in this project: there is nothing to reconcile>")

    def judge(rows_in: list[dict[str, Any]], usage_available: bool) -> dict[str, Any] | None:
        if not in_force:
            return None
        return budget.reconciliation_verdict(
            float(in_force["input"]["tolerance_pct"]) if "input" in in_force else 0.0,
            float(in_force["output"]["tolerance_pct"]) if "output" in in_force else 0.0,
            estimated_in=sum(int(row["tokens_estimated_in"] or 0) for row in rows_in),
            estimated_out=sum(int(row["tokens_estimated_out"] or 0) for row in rows_in),
            reported_in=sum(int(row["tokens_in"] or 0) for row in rows_in),
            reported_out=sum(int(row["tokens_out"] or 0) for row in rows_in),
            usage_available=usage_available,
        )

    def cell(value: Any, suffix: str = "") -> str:
        return "-" if value is None else f"{value}{suffix}"

    by_stage: dict[str, list[dict[str, Any]]] = {}
    for attempt in attempts:
        by_stage.setdefault(str(attempt["stage_key"]), []).append(attempt)

    unjudged: list[str] = []
    for stage_key in sorted(by_stage):
        measured = [row for row in by_stage[stage_key] if row["usage_available"]]
        if not measured:
            lines.append(f"{stage_key} | 0 | - | - | - | - | - | - | - | - | - | - | "
                         "unreconciled: no call in this stage reported usage")
            continue
        verdict = judge(measured, True)
        if verdict is None:
            totals_in = sum(int(row["tokens_estimated_in"] or 0) for row in measured)
            totals_out = sum(int(row["tokens_estimated_out"] or 0) for row in measured)
            rep_in = sum(int(row["tokens_in"] or 0) for row in measured)
            rep_out = sum(int(row["tokens_out"] or 0) for row in measured)
            lines.append(f"{stage_key} | {len(measured)} | {totals_in} | {rep_in} | - | - | - | "
                         f"{totals_out} | {rep_out} | - | - | - | no tolerance recorded, "
                         "not judged")
            continue
        directions = verdict["directions"]
        d_in, d_out = directions["input"], directions["output"]
        lines.append(
            f"{stage_key} | {len(measured)} | {d_in['estimate']} | "
            f"{cell(d_in['reported'])} | {cell(d_in['delta'])} | "
            f"{cell(None if d_in['delta_pct'] is None else round(d_in['delta_pct'], 1), '%')} | "
            f"{d_in['status']} | {d_out['estimate']} | {cell(d_out['reported'])} | "
            f"{cell(d_out['delta'])} | "
            f"{cell(None if d_out['delta_pct'] is None else round(d_out['delta_pct'], 1), '%')} | "
            f"{d_out['status']} | {verdict['status']}")

    for attempt in attempts:
        per_call = judge([attempt], bool(attempt["usage_available"]))
        if per_call is None:
            continue
        reasons: list[str] = []
        if per_call["status"] == "unavailable":
            reasons.append(per_call["reason"])
        for name in ("input", "output"):
            entry = per_call["directions"][name]
            if entry["status"] not in ("unavailable", "unestimated", "outside_tolerance"):
                continue
            if entry["status"] == "outside_tolerance":
                detail = (f"{round(entry['delta_pct'], 1)}% against a "
                          f"{entry['tolerance_pct']}% tolerance")
            else:
                detail = str(entry.get("reason") or entry["status"])
            reasons.append(f"{name}: {entry['status']} ({detail})")
        if reasons:
            unjudged.append(f"call {attempt['id']} ({attempt['stage_key']}): "
                            + "; ".join(reasons))
    # A call whose usage was never measured does not have to be an `ok` attempt: the hard-failure
    # rule closes it as ambiguous, and it must still be named here rather than disappearing from the
    # table because its status moved.
    for row in db.q(
        conn,
        """
        SELECT a.id, a.status, s.stage_key FROM attempt a JOIN stage s ON s.id = a.stage_id
         WHERE s.project_id = %s AND NOT a.usage_available
         ORDER BY s.stage_key, a.started_at
        """,
        (project["id"],),
    ):
        unjudged.append(f"call {row['id']} ({row['stage_key']}): the provider reported no usage, so "
                        f"it is not reconciled and the attempt is {row['status']}")
    if unjudged:
        lines.append("calls not counted as reconciled:")
        lines.extend(f"- {line}" for line in unjudged)
    lines.append("")
    return lines


def _asks(conn: psycopg.Connection, store: ArtifactStore, stage: dict[str, Any]) -> list[str]:
    lines = ["8. ASKS"]
    output = _agent_output(conn, store, stage)
    asks = output.get("asks", [])[:MAX_ASKS]
    if not asks:
        lines.append("<none>")
    for index, ask in enumerate(asks, start=1):
        lines.append(f"{index}. {ask}")
    if len(output.get("asks", [])) > MAX_ASKS:
        lines.append(f"({len(output['asks']) - MAX_ASKS} further asks omitted; the cap is {MAX_ASKS})")
    lines.append("the evidence behind these asks is in section 9 (the provider facts: activation, "
                 "dormancy, terms, quota walls) and section 10 (the token reconciliation)")
    return lines


def _routing_section(conn: psycopg.Connection, bundle: dict[str, Any],
                     stage: dict[str, Any]) -> list[str]:
    """What the router decided for this round's attempts, refusals included.

    The decision is rendered inside the bundle text and therefore inside its render hash, so a
    bundle cannot be read without the decision that produced it, and a refusal shows in the
    artifact the reviewer reads rather than only in a database row.
    """
    rows = db.q(
        conn,
        """
        SELECT d.* FROM routing_decision d JOIN attempt a ON a.id = d.attempt_id
         WHERE a.stage_id = %s AND a.outer_round = %s
         ORDER BY a.started_at, a.inner_index
        """,
        (stage["id"], stage["outer_round"]),
    )
    if not rows:
        return ["--- routing decision ---",
                "none recorded for this round: no attempt in this round reached the router", ""]
    lines = ["--- routing decision ---"]
    for row in rows:
        lines.append(f"attempt {row['attempt_id']} role {row['role']}: {row['decision']}")
        lines.append(f"  pin model: {row['pin_model_id']}, provider: {row['provider_id']}, "
                     f"pinned on: {row['pinned_on']}")
        lines.append(f"  capabilities required: {_as_list(row['capabilities_required'])}, "
                     f"model declares: {_as_list(row['capabilities_model'])}, "
                     f"capability ok: {row['capability_ok']}")
        lines.append(f"  data class: {row['data_class']}, provider allows: "
                     f"{_as_list(row['allowed_data_classes'])}, data class ok: {row['data_class_ok']}")
        lines.append(f"  activated provider: {row['activated_provider']}")
        lines.append(f"  reason: {row['reason']}")
    lines.append("")
    return lines


def render_bundle(conn: psycopg.Connection, store: ArtifactStore, bundle_id: str,
                  catalog: dict[str, Any] | None = None) -> str:
    bundle = db.q1(conn, "SELECT * FROM bundle WHERE id = %s", (bundle_id,))
    if bundle is None:
        raise KeyError(f"no bundle {bundle_id}")
    stage = db.q1(
        conn,
        """
        SELECT s.*, d.ord, d.tier, d.gate_set, d.needs_approval, d.approval_role,
               d.max_inner_repairs, d.max_outer_rounds, d.title
          FROM stage s JOIN stage_def d ON d.key = s.stage_key
         WHERE s.id = %s
        """,
        (bundle["stage_id"],),
    )
    assert stage is not None
    project = db.q1(conn, "SELECT * FROM project WHERE id = %s", (stage["project_id"],))
    assert project is not None
    catalog = catalog if catalog is not None else _catalog()

    defects = db.q(
        conn,
        """
        SELECT d.* FROM defect d JOIN review r ON r.id = d.review_id
         WHERE r.stage_id = %s AND r.outer_round < %s
        """,
        (stage["id"], stage["outer_round"]),
    )
    defect_locations = [d["location"] for d in defects]

    provenance = _m2_provenance(conn, store, bundle) if stage["stage_key"] == "m2_gate" else None
    lines: list[str] = ["=== REVIEW BUNDLE ==="]
    lines += _header(conn, store, bundle, stage, project, provenance=provenance)
    lines += _routing_section(conn, bundle, stage)
    lines += _gate_summary(conn, bundle, provenance=provenance)
    lines += _waivers(conn, project)
    lines += _raw_output(conn, store, bundle)
    lines += _checklist(conn, store, stage, catalog, bundle=bundle if provenance is not None else None)
    lines += _prior_round(conn, stage)
    lines += _artifact_section(conn, store, bundle, stage, defect_locations)
    lines += _asks(conn, store, stage)
    lines += _provider_evidence(conn, store, bundle, stage, project, provenance=provenance)
    if stage["stage_key"] == "m2_gate":
        lines += ["10. RECONCILIATION",
                  "Assembly-local evidence writing: no token usage or provider reconciliation measured.",
                  ("See M2-QUOTA for the same-run synthetic row-state reconciliation sample. "
                   "Its estimate and usage values were supplied by the row-state builder, not a provider."
                   if provenance and provenance.get("snapshot_project_id") else
                   "See M2-QUOTA for the row's sampled cohort; restored snapshot provenance is not established."), ""]
    else:
        lines += _reconciliation_section(conn, project)
    text = "\n".join([*lines, "=== END BUNDLE ==="]) + "\n"
    render_hash = sha256_text(text)
    if stage["stage_key"] != "m2_gate":
        db.x(conn, "UPDATE bundle SET render_hash = %s WHERE id = %s", (render_hash, bundle_id))
    return text


_CATALOG_CACHE: dict[str, Any] = {}


def _catalog() -> dict[str, Any]:
    if "catalog" not in _CATALOG_CACHE:
        _CATALOG_CACHE["catalog"] = cast(
            dict[str, Any], json.loads((paths.fixtures_dir() / "catalog.json").read_text()))
    return cast(dict[str, Any], _CATALOG_CACHE["catalog"])


def estimate_tokens(text: str) -> int:
    return len(text) // 4


def split_bundle(text: str, max_tokens: int = MAX_TOKENS_PER_MESSAGE) -> list[str]:
    """Split a bundle into numbered parts at section boundaries when it is too long.

    The plan allows a bundle over roughly 25,000 tokens to be pasted as numbered
    parts, in order. A section is never cut in half.
    """
    if estimate_tokens(text) <= max_tokens:
        return [text]
    lines = [line for line in text.split("\n") if not line.startswith("=== END BUNDLE")]
    banner, rest = lines[0], lines[1:]
    split_at = next((index for index, line in enumerate(rest) if line.startswith("2. ")), 0)
    header, body = rest[:split_at], rest[split_at:]
    # A part may break at a section boundary, or, inside the artifact section, at an
    # artifact header: a document is never cut in half.
    breaks = {
        index
        for index, line in enumerate(body)
        if re.match(r"^(?:[3-9]|10)\. ", line) or line.startswith("--- m1_gate/")
    }
    chunks: list[list[str]] = []
    current: list[str] = []
    chars = sum(len(line) + 1 for line in [banner, *header])
    limit = max_tokens * 4 - 3_600
    for index, line in enumerate(body):
        current.append(line)
        chars += len(line) + 1
        at_boundary = index in breaks or not line.strip()
        if (chars > limit and at_boundary) or chars > limit * 2:
            if index in breaks:
                # start the next part with the boundary line, not after it
                current.pop()
                chars -= len(line) + 1
            chunks.append(current)
            current = [line] if index in breaks else []
            chars = sum(len(item) + 1 for item in [banner, *header, *current])
    if current:
        chunks.append(current)
    total = len(chunks)
    out: list[str] = []
    for index, chunk in enumerate(chunks, start=1):
        marker = "FINAL PART" if index == total else f"part {index}/{total}"
        out.append("\n".join([f"=== REVIEW BUNDLE {marker} ===", *header, *chunk,
                              f"=== END BUNDLE {marker} ==="]))
    return out


def write_bundle(conn: psycopg.Connection, store: ArtifactStore, bundle_id: str,
                 outdir: str | None = None) -> dict[str, Any]:
    bundle = db.q1(conn, "SELECT * FROM bundle WHERE id = %s", (bundle_id,))
    assert bundle is not None
    stage = db.q1(conn, "SELECT * FROM stage WHERE id = %s", (bundle["stage_id"],))
    assert stage is not None
    text = render_bundle(conn, store, bundle_id)
    render_hash, text_ref = store.put(text)
    directory = Path(outdir) if outdir else paths.bundles_dir()
    directory.mkdir(parents=True, exist_ok=True)
    name = f"{stage['stage_key']}-r{stage['outer_round']}.bundle.txt"
    path = directory / name
    receipt = None
    evidence_payloads: dict[Path, bytes] = {}
    evidence_paths: list[str] = []
    if stage["stage_key"] == "m2_gate":
        source = _source_tree(conn, store, bundle, stage) or {}
        provenance = _m2_provenance(conn, store, bundle)
        raw_outputs = {
            row["gate_def_id"]: store.get(row["raw_output_ref"])
            for row in gates.results_for_bundle(conn, bundle_id)
        }
        raw_hashes = {gate: sha256_text(output) for gate, output in raw_outputs.items()}
        if raw_hashes != provenance.get("raw_gate_output_sha256"):
            raise BundleError("the exact stored gate output does not match the M2 candidate provenance")
        evidence_files: dict[str, str] = {}
        raw_path = path.with_suffix(".gate-outputs.json")
        raw_bytes = (json.dumps(raw_outputs, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
        evidence_payloads[raw_path] = raw_bytes
        evidence_files[raw_path.name] = sha256(raw_bytes).hexdigest()
        if provenance.get("snapshot_project_id"):
            traces = provenance.get("canary_trace_sha256", {})
            if set(traces) != {"scenario1", "scenario2a", "scenario2b"}:
                raise BundleError("verified M2 restore must bind all three canary traces")
            evidence_specs = [
                ("m2-row-state.json", ".row-state.json", provenance.get("snapshot_manifest_sha256")),
                ("m2-chaos-rollback.json", ".chaos-rollback.json", provenance.get("chaos_rollback_sha256")),
                ("m2-canary-capture.json", ".canary-capture.json", provenance.get("canary_capture_sha256")),
            ] + [(f"m2-canary-{sid}.trace", f".canary-{sid}.trace", digest)
                 for sid, digest in sorted(traces.items())]
            for name, suffix, expected_digest in evidence_specs:
                artifact = db.q1(conn, "SELECT v.storage_ref FROM artifact_version v "
                                 "JOIN artifact a ON a.id=v.artifact_id WHERE a.logical_name=%s AND v.id=ANY(%s)",
                                 (f"m2_gate/{name}", list(bundle["version_ids"])))
                if artifact is None:
                    raise BundleError(f"verified M2 restore has no candidate {name}")
                payload = store.get(artifact["storage_ref"]).encode("utf-8")
                digest = sha256(payload).hexdigest()
                if digest != expected_digest:
                    raise BundleError(f"stored M2 {name} does not reproduce its evidence digest")
                evidence_path = path.with_suffix(suffix)
                evidence_payloads[evidence_path] = payload
                evidence_files[evidence_path.name] = digest
        receipt_path = path.with_suffix(".receipt.json")
        evidence_paths = [str(path) for path in evidence_payloads]
        evidence_payloads[receipt_path] = (json.dumps({
            "bundle_id": bundle_id, "bundle_hash": bundle["bundle_hash"], "render_hash": render_hash,
            "render_hash_rule": "SHA-256 of exact LF-terminated UTF-8 full render (no banner or split markers)",
            "source_commit": source.get("commit"), "source_tree": source.get("tree_sha256"),
            "filename": path.name, "evidence_files_sha256": evidence_files,
        }, indent=2, sort_keys=True, default=str) + "\n").encode("utf-8")
        receipt = str(receipt_path)
    if stage["stage_key"] == "m2_gate":
        # The first exact export freezes the render that review checks. A later rendering must
        # not silently retarget the same artifact-scoped bundle ID to different prose.
        attached = db.q1(conn, """
            UPDATE bundle SET render_hash=%s WHERE id=%s AND (render_hash IS NULL OR render_hash=%s)
            RETURNING render_hash
            """, (render_hash, bundle_id, render_hash))
        if attached is None:
            raise BundleError("M2 render differs from the frozen export; preserve the original render and receipt")
    for evidence_path, payload in evidence_payloads.items():
        evidence_path.write_bytes(payload)
    path.write_text(text, encoding="utf-8")
    parts = split_bundle(text)
    part_paths: list[str] = []
    if len(parts) > 1:
        for index, part in enumerate(parts, start=1):
            part_path = directory / f"{stage['stage_key']}-r{stage['outer_round']}.part{index}of{len(parts)}.txt"
            part_path.write_text(part, encoding="utf-8")
            part_paths.append(str(part_path))
    return {
        "bundle_id": bundle_id,
        "path": str(path),
        "part_paths": part_paths,
        "tokens": estimate_tokens(text),
        "text_ref": text_ref,
        "render_hash": render_hash,
        "render_receipt": receipt,
        "evidence_paths": evidence_paths,
        "bytes": len(text),
    }
