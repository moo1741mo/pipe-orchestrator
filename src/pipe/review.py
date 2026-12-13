"""Review verdicts and approvals (plan sections 4.3, 4.5, 4.8).

A review is recorded against a bundle. An approval references the bundle hash of
the exact artifact versions reviewed; if any artifact changes afterwards the
approval no longer matches and the stage cannot advance.
"""
from __future__ import annotations

import re
from typing import Any

import psycopg

from . import attempts, bundles, checklist, db, events, faults, projects, registry, state
from .hashing import canonical_hash, sha256_text
from .ids import stable_id
from .store import ArtifactStore

AUTOMATED_REVIEWER = "automated_reviewer"
_VERDICT_HASH = re.compile(r"^[0-9a-f]{64}$")


class ReviewError(RuntimeError):
    pass


class ApprovalRefused(ReviewError):
    pass


def _m2_render_reference(store: ArtifactStore, bundle: dict[str, Any], render_hash: str | None) -> str:
    if not render_hash or not _VERDICT_HASH.fullmatch(render_hash) or render_hash != bundle["render_hash"]:
        raise ApprovalRefused("M2 review requires the exact frozen render_hash from the export receipt")
    from .store import StoreError

    try:
        text = store.get(f"store:{render_hash[:2]}/{render_hash}")
    except StoreError as exc:
        raise ApprovalRefused("the exact M2 render is not in the artifact store") from exc
    if sha256_text(text) != render_hash:
        raise ApprovalRefused("the stored M2 render does not reproduce its receipt hash")
    return f"bundle:{bundle['bundle_hash']};render:{render_hash}"


def _require_m2_c02(output: dict[str, Any], provenance: dict[str, Any]) -> None:
    terms_entry: dict[str, Any] = next((entry for entry in output.get("checklist", [])
                        if entry.get("id") == "M2-C02"), {})
    if not terms_entry:
        raise ApprovalRefused("M2-C02 provider terms criterion is absent from the submitted checklist")
    computed_terms = provenance.get("c02_provider_terms") or {}
    if (terms_entry.get("status") != "done" or computed_terms.get("status") != "done"
            or not terms_entry.get("evidence")
            or terms_entry.get("evidence") != computed_terms.get("evidence")):
        raise ApprovalRefused("M2-C02 provider terms criterion is not done with matching computed evidence")


def _require_m2_scope(provenance: dict[str, Any], commit: str, evidence_ref: str) -> None:
    from . import m2_scope, paths

    try:
        policy, digest = m2_scope.load(paths.ROOT, commit=commit)
    except m2_scope.ScopeError as exc:
        raise ApprovalRefused(str(exc)) from exc
    proof = provenance.get("fixture_only_provider")
    if provenance.get("c02_scope_policy_sha256") != digest or not isinstance(proof, dict):
        raise ApprovalRefused("M2 approval requires bound C02 fixture-only scope proof")
    for key, value in policy.items():
        if proof.get("id" if key == "provider_id" else key) != value:
            raise ApprovalRefused("bound C02 fixture-only proof differs from the committed policy")
    if policy["approval_token"] not in evidence_ref.split(";"):
        raise ApprovalRefused(f"M2 approval must explicitly cite {policy['approval_token']} in the evidence reference")


def _activate_next(conn: psycopg.Connection, project_id: str, current_ord: int) -> str | None:
    rows = [s for s in projects.stages(conn, project_id) if s["ord"] == current_ord + 1]
    if not rows:
        return None
    nxt = rows[0]
    if nxt["state"] == "pending":
        state.transition(conn, nxt, "ready", actor="orchestrator", reason="predecessor approved")
        return str(nxt["stage_key"])
    return None


def record_review(conn: psycopg.Connection, store: ArtifactStore, stage: dict[str, Any],
                  **kwargs: Any) -> dict[str, Any]:
    """Record a review, and the transition it causes, as one unit.

    A review that cannot move the stage (an early escalation with no reason, say) must
    not leave a review row behind: the round would then look reviewed and the next
    attempt would be refused as a rewrite. One transaction, so it is all or nothing.
    """
    with conn.transaction():
        return _record_review(conn, store, stage, **kwargs)


def _record_review(
    conn: psycopg.Connection,
    store: ArtifactStore,
    stage: dict[str, Any],
    *,
    verdict: str,
    defects: list[dict[str, Any]],
    reviewer: str = "critic",
    actor: str = "critic",
    prompt_hash: str | None = None,
    evidence_ref: str = "",
    render_hash: str | None = None,
) -> dict[str, Any]:
    if verdict not in ("pass", "fail", "escalate"):
        raise ReviewError(f"unknown verdict {verdict!r}")
    if stage["state"] != "in_review":
        raise ReviewError(f"{stage['stage_key']} is {stage['state']}, not in_review")

    bundle = bundles.current_bundle(conn, stage["id"])
    if bundle is None:
        raise ReviewError(f"{stage['stage_key']} has no bundle to review")

    if stage["stage_key"] == "m2_gate":
        binding = _m2_render_reference(store, bundle, render_hash)
        if evidence_ref:
            binding += f";evidence:{evidence_ref}"
        evidence_ref = binding
    pin = registry.model_pin(conn, stage["stage_key"], "critic")
    if pin is None:
        # staging_acceptance has no critic: the gates are the only automated check and
        # the client approval follows. The review row records who confirmed it.
        if verdict != "pass":
            raise ReviewError(f"{stage['stage_key']} has no critic; only a gate pass can advance it")
        reviewer = "human"
        events.log_event(conn, actor, "review.no_critic",
                         {"stage": stage["stage_key"], "bundle_hash": bundle["bundle_hash"]},
                         project_id=stage["project_id"], stage_id=stage["id"])
    else:
        attempt, _ = attempts.get_or_create(
            conn,
            stage=stage,
            kind="critic",
            inner_index=0,
            pin=pin,
            prompt_hash=prompt_hash or canonical_hash({"critic": stage["stage_key"],
                                                               "bundle": bundle["bundle_hash"]}),
            input_bundle_hash=bundle["bundle_hash"],
            input_version_ids=list(bundle["version_ids"]),
        )
        attempts.finish(conn, attempt["id"], status="ok", serving_transport="stub")

    # Which round is this review? The round that already reviewed this bundle, or the
    # next one. A re-run after an invalidation produces a new bundle in the same stage,
    # and a review of it is a new round, not a rewrite of the old one (D-32, D-37).
    rounds = state.review_rounds(conn, stage["id"])
    same = next((row["outer_round"] for row in rounds
                 if str(row["bundle_id"] or "") == str(bundle["id"])), None)
    if same is not None:
        round_no = int(same)
    elif rounds:
        round_no = max(int(row["outer_round"]) for row in rounds) + 1
    else:
        round_no = 1
    if round_no > stage["outer_round"]:
        # D-44b: one writer for the round column. begin_round derives the next round from
        # the review rows, which is the same number computed above, so a second raw UPDATE
        # here only created a way for the two to disagree.
        stage = state.begin_round(conn, stage, actor=actor, reason="review of a new bundle")
    review_id = stable_id("review", stage["id"], round_no, verdict)
    evidence = evidence_ref or f"bundle:{bundle['bundle_hash']}"
    # A recorded review is history (D-37): the same round is compared, never rewritten, so
    # a build interrupted after the insert finishes the walk instead of changing what a
    # reviewer said.
    existing = db.q1(conn, "SELECT * FROM review WHERE stage_id = %s AND outer_round = %s",
                     (stage["id"], round_no))
    fresh = existing is None
    if existing is not None:
        if (existing["verdict"] != verdict or existing["reviewer"] != reviewer
                or existing["evidence_ref"] != evidence):
            raise ReviewError(
                f"{stage['stage_key']}: round {round_no} is already recorded as "
                f"{existing['verdict']} by {existing['reviewer']} ({existing['evidence_ref']}); "
                f"this call would rewrite it as {verdict} by {reviewer} ({evidence})")
        review_id = str(existing["id"])
    else:
        db.x(
            conn,
            """
            INSERT INTO review (id, stage_id, outer_round, reviewer, bundle_id, verdict, evidence_ref)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (review_id, stage["id"], round_no, reviewer, bundle["id"], verdict, evidence),
        )
    faults.fault_point("review-recorded")
    for index, defect in enumerate(defects if fresh else [], start=1):
        local_id = defect.get("id") or f"D{index}"
        db.x(
            conn,
            """
            INSERT INTO defect (id, review_id, local_id, severity, location, description, required_fix)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (stable_id("defect", review_id, local_id), review_id, local_id,
             defect.get("severity", "major"), defect.get("location", ""),
             defect.get("description", ""), defect.get("required_fix", "")),
        )
    events.log_event(conn, actor, "review.recorded",
                     {"stage": stage["stage_key"], "verdict": verdict, "defects": len(defects),
                      "bundle_hash": bundle["bundle_hash"]},
                     project_id=stage["project_id"], stage_id=stage["id"])

    if verdict == "pass":
        stage = state.transition(conn, stage, "passed", actor=actor, reason="review passed")
        if stage["needs_approval"]:
            stage = state.transition(conn, stage, "awaiting_approval", actor=actor,
                                     reason=f"{stage['approval_role']} approval required")
            outcome = "awaiting_approval"
        else:
            stage = state.transition(conn, stage, "approved", actor=actor, reason="no approval needed")
            _activate_next(conn, stage["project_id"], stage["ord"])
            outcome = "approved"
        return {"review_id": review_id, "state": outcome, "bundle_hash": bundle["bundle_hash"]}

    if verdict == "escalate":
        stage = state.transition(conn, stage, "escalated", actor=actor,
                                 reason=f"reviewer escalated round {round_no}",
                                 ctx={"escalation_reason": evidence})
        return {"review_id": review_id, "state": stage["state"], "bundle_hash": bundle["bundle_hash"]}

    # verdict == fail
    if stage["outer_round"] >= stage["max_outer_rounds"]:
        stage = state.transition(conn, stage, "escalated", actor=actor,
                                 reason=f"round {stage['outer_round']} failed and the round limit is reached")
        events.log_event(conn, actor, "stage.escalated",
                         {"stage": stage["stage_key"], "outer_round": stage["outer_round"]},
                         project_id=stage["project_id"], stage_id=stage["id"])
        return {"review_id": review_id, "state": stage["state"], "bundle_hash": bundle["bundle_hash"]}

    stage = state.transition(conn, stage, "failed", actor=actor, reason="review failed")
    stage = state.begin_round(conn, stage, actor=actor, reason="review failed; next round")
    stage = state.transition(conn, stage, "repairing", actor=actor,
                             reason=f"outer round {stage['outer_round']} repair")
    return {"review_id": review_id, "state": stage["state"], "bundle_hash": bundle["bundle_hash"]}


def record_verdict(
    conn: psycopg.Connection,
    store: ArtifactStore,
    stage: dict[str, Any],
    *,
    reviewer: str,
    verdict: str,
    content: str,
    note: str = "",
    actor: str = "operator",
) -> dict[str, Any]:
    """Store a reviewer's verdict artifact against the stage's current bundle.

    The verdict is a document, kept by hash, so the approval that cites it can be re-read later.
    Nothing here approves anything: a verdict is the input an automated approval must point at.
    """
    if verdict not in ("pass", "fail", "escalate"):
        raise ReviewError(f"unknown verdict {verdict!r}")
    if not reviewer.strip():
        raise ReviewError("a verdict needs a named reviewer")
    stage = projects.stage_row(conn, stage["project_id"], stage["stage_key"])
    bundle = bundles.current_bundle(conn, stage["id"])
    if bundle is None:
        raise ReviewError(f"{stage['stage_key']} has no bundle")
    artifact_hash = sha256_text(content)
    _, storage_ref = store.put(content)
    verdict_id = stable_id("verdict", stage["id"], bundle["id"], reviewer, verdict, artifact_hash)
    db.x(
        conn,
        """
        INSERT INTO reviewer_verdict (id, stage_id, bundle_id, reviewer, verdict, artifact_hash,
                                      storage_ref, note)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (id) DO NOTHING
        """,
        (verdict_id, stage["id"], bundle["id"], reviewer, verdict, artifact_hash, storage_ref, note),
    )
    events.log_event(conn, actor, "reviewer.verdict",
                     {"stage": stage["stage_key"], "reviewer": reviewer, "verdict": verdict,
                      "artifact_hash": artifact_hash, "bundle_hash": bundle["bundle_hash"]},
                     project_id=stage["project_id"], stage_id=stage["id"])
    return {"verdict_id": verdict_id, "verdict": verdict, "artifact_hash": artifact_hash,
            "bundle_hash": bundle["bundle_hash"]}


def _require_verdict(conn: psycopg.Connection, stage: dict[str, Any], bundle: dict[str, Any], *,
                     approver: str, evidence_ref: str) -> None:
    """An automated approval cites a stored verdict by hash, for this bundle, from this reviewer.

    A matching hash is not provenance on its own: it says which document is meant, and the row
    says who recorded it and what it said. An approval in this role with no such row is refused,
    so a stale or invented reference cannot stand in for a verdict.
    """
    reference = evidence_ref.strip()
    if not _VERDICT_HASH.match(reference):
        raise ApprovalRefused(
            "an automated reviewer's approval must cite the sha256 of its verdict artifact as the "
            "evidence reference, not a description of one")
    row = db.q1(
        conn,
        "SELECT * FROM reviewer_verdict WHERE bundle_id = %s AND reviewer = %s AND artifact_hash = %s",
        (bundle["id"], approver, reference),
    )
    if row is None:
        raise ApprovalRefused(
            f"no verdict artifact {reference[:12]} by {approver} is on record for bundle "
            f"{bundle['bundle_hash'][:12]}")
    if row["verdict"] != "pass":
        raise ApprovalRefused(
            f"{approver}'s verdict on bundle {bundle['bundle_hash'][:12]} is {row['verdict']}, "
            "not pass")


def record_approval(
    conn: psycopg.Connection,
    stage: dict[str, Any],
    store: ArtifactStore | None = None,
    *,
    approver: str,
    role: str,
    decision: str = "approve",
    evidence_ref: str,
    comment: str = "",
    bundle_hash: str | None = None,
    render_hash: str | None = None,
    actor: str = "operator",
) -> dict[str, Any]:
    if decision not in ("approve", "reject", "changes"):
        raise ReviewError(f"unknown decision {decision!r}")
    if not evidence_ref.strip():
        raise ReviewError("an approval needs an evidence reference")
    # Always judge the current row: the caller may hold a snapshot from before a change.
    stage = projects.stage_row(conn, stage["project_id"], stage["stage_key"])
    bundle = bundles.current_bundle(conn, stage["id"])
    if bundle is None:
        raise ReviewError(f"{stage['stage_key']} has no bundle")
    if stage["state"] != "awaiting_approval":
        raise ApprovalRefused(
            f"{stage['stage_key']} is {stage['state']}; only a stage awaiting approval can be approved"
        )
    stale = db.q(
        conn,
        "SELECT a.logical_name FROM artifact_version v JOIN artifact a ON a.id = v.artifact_id "
        "WHERE v.id = ANY(%s) AND v.status = 'stale' ORDER BY a.logical_name",
        (list(bundle["version_ids"]),),
    )
    if stale:
        raise ApprovalRefused(
            "approval refused: the bundle contains stale versions ("
            + ", ".join(row["logical_name"] for row in stale) + ")"
        )
    if bundle_hash is not None and bundle_hash != bundle["bundle_hash"]:
        raise ApprovalRefused(
            f"approval refused: bundle {bundle_hash[:12]} is not the current bundle "
            f"{bundle['bundle_hash'][:12]}"
        )
    if store is None:
        raise ApprovalRefused(
            "approval needs the artifact store: the submission's checklist has to be read before "
            "the bundle can be approved")
    if stage["stage_key"] == "m2_gate":
        binding = _m2_render_reference(store, bundle, render_hash)
        if decision == "approve":
            cited = db.q1(conn, "SELECT evidence_ref FROM review WHERE bundle_id=%s AND verdict='pass' "
                         "ORDER BY outer_round DESC LIMIT 1", (bundle["id"],))
            if not cited or not (cited["evidence_ref"] == binding
                                 or cited["evidence_ref"].startswith(binding + ";evidence:")):
                raise ApprovalRefused("M2 approval requires a pass review bound to the same exact render")
            source = bundles._source_tree(conn, store, bundle, stage) or {}
            if source.get("commit_kind") != "git" or source.get("working_tree_clean") is not True:
                raise ApprovalRefused("M2 approval requires evidence from a clean committed tree")
            output = bundles._bundle_agent_output(conn, store, stage, bundle)
            provenance = bundles._m2_provenance(conn, store, bundle)
            if not all(provenance.get(key) for key in ("snapshot_project_id", "snapshot_manifest_sha256",
                                                        "chaos_rollback_sha256")):
                raise ApprovalRefused("M2 approval requires a verified restored snapshot, manifest and rollback")
            from . import gates

            results = gates.results_for_bundle(conn, bundle["id"])
            expected = bundles.expected_gate_set(conn, stage["stage_key"])
            if ({r["gate_def_id"] for r in results} != set(expected)
                    or any(r["status"] != "pass" for r in results)):
                raise ApprovalRefused("M2 approval requires the full passing gate set")
            _require_m2_scope(provenance, str(source["commit"]), evidence_ref)
            _require_m2_c02(output, provenance)
        evidence_ref = f"{binding};evidence:{evidence_ref}"
    gaps = checklist.gaps(conn, store, stage, checklist.catalog(), bundle=bundle)
    if gaps:
        # A human may read an incomplete bundle; nobody may approve it. The bundle keeps printing
        # the MISSING lines, and this is the path that stops it advancing.
        raise ApprovalRefused(
            f"approval refused: {len(gaps)} required checklist items are unanswered in this bundle "
            f"({gaps[0]}{'...' if len(gaps) > 1 else ''})")
    if role == AUTOMATED_REVIEWER:
        _require_verdict(conn, stage, bundle, approver=approver, evidence_ref=evidence_ref)
    if stage["needs_approval"] and role != stage["approval_role"]:
        raise ApprovalRefused(
            f"{stage['stage_key']} needs a {stage['approval_role']} approval, not {role}"
        )
    approval_id = stable_id("approval", stage["id"], bundle["id"], approver, decision)
    db.x(
        conn,
        """
        INSERT INTO approval (id, stage_id, bundle_id, approver, role, decision, evidence_ref, comment)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (id) DO UPDATE SET decision = EXCLUDED.decision,
            evidence_ref = EXCLUDED.evidence_ref, comment = EXCLUDED.comment
        """,
        (approval_id, stage["id"], bundle["id"], approver, role, decision, evidence_ref, comment),
    )
    events.log_event(conn, actor, "approval.recorded",
                     {"stage": stage["stage_key"], "role": role, "decision": decision,
                      "bundle_hash": bundle["bundle_hash"], "evidence_ref": evidence_ref},
                     project_id=stage["project_id"], stage_id=stage["id"])
    if decision == "approve" and stage["state"] == "awaiting_approval":
        stage = state.transition(conn, stage, "approved", actor=actor,
                                 reason=f"{role} approval recorded")
        _activate_next(conn, stage["project_id"], stage["ord"])
    return {"approval_id": approval_id, "state": stage["state"], "bundle_hash": bundle["bundle_hash"]}
