"""The stage state machine (plan section 2.4).

Two loops, kept separate:

* inner loop, author <-> gates, automatic, at most ``max_inner_repairs`` per round;
* outer loop, author <-> reviewer, at most ``max_outer_rounds`` per stage.

Every legal transition is listed in ``ALLOWED``; every transition that needs
evidence has a guard. An illegal transition raises ``TransitionRefused`` and
writes nothing.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import psycopg

from . import db, events, projects

Guard = Callable[[psycopg.Connection, dict[str, Any], str, dict[str, Any]], None]


class TransitionRefused(RuntimeError):
    pass


ALLOWED: dict[str, set[str]] = {
    "pending": {"ready", "waiting_capacity", "invalidated"},
    "ready": {"authoring", "waiting_capacity", "waiting_provider", "waiting_reconciliation",
              "invalidated"},
    "authoring": {"gating", "waiting_capacity", "waiting_provider", "waiting_reconciliation",
                  "invalidated"},
    "gating": {"repairing", "in_review", "waiting_capacity", "invalidated"},
    "repairing": {"gating", "waiting_capacity", "waiting_provider", "waiting_reconciliation",
                  "invalidated"},
    "in_review": {"passed", "failed", "escalated", "waiting_capacity", "invalidated"},
    "passed": {"awaiting_approval", "approved", "waiting_capacity", "invalidated"},
    "awaiting_approval": {"approved", "waiting_capacity", "invalidated"},
    "failed": {"repairing", "waiting_capacity", "waiting_provider", "waiting_reconciliation",
               "invalidated"},
    "escalated": {"human_takeover", "rerun_on_higher_tier", "waiting_capacity", "invalidated"},
    "human_takeover": {"waiting_capacity", "invalidated"},
    "rerun_on_higher_tier": {"ready", "waiting_capacity", "waiting_provider",
                             "waiting_reconciliation", "invalidated"},
    "approved": {"invalidated"},
    "invalidated": {"ready", "invalidated"},
    "waiting_capacity": {"ready", "authoring", "waiting_provider", "waiting_reconciliation",
                         "invalidated"},
    # M2 step 1: a provider that cannot serve the call parks the stage without spending
    # a repair; an ambiguous call parks it until someone reconciles the usage.
    "waiting_provider": {"ready", "authoring", "waiting_capacity", "invalidated"},
    "waiting_reconciliation": {"ready", "authoring", "waiting_capacity", "invalidated"},
}

# Transitions the plan allows from any state.
WILDCARD_TARGETS = {"invalidated", "waiting_capacity"}

TERMINAL_OPEN_STATES = {"approved", "passed", "awaiting_approval", "in_review"}


def _predecessors_approved(conn: psycopg.Connection, stage: dict[str, Any], to_state: str,
                           ctx: dict[str, Any]) -> None:
    for other in projects.stages(conn, stage["project_id"]):
        if other["ord"] < stage["ord"] and other["state"] != "approved":
            raise TransitionRefused(
                f"{stage['stage_key']}: predecessor {other['stage_key']} is {other['state']}, not approved"
            )


def _run_preconditions(conn: psycopg.Connection, stage: dict[str, Any], to_state: str,
                       ctx: dict[str, Any]) -> None:
    project = db.q1(conn, "SELECT * FROM project WHERE id = %s", (stage["project_id"],))
    assert project is not None
    problems = projects.preconditions(conn, project, stage["stage_key"])
    if problems:
        raise TransitionRefused(f"{stage['stage_key']}: " + "; ".join(problems))


def _capacity_park_justified(conn: psycopg.Connection, stage: dict[str, Any], to_state: str,
                            ctx: dict[str, Any]) -> None:
    """Only a classified capacity condition may park a ready stage (M2 step 7).

    The park is a recoverable answer, so it has to be earned: a ready stage may move to
    waiting_capacity only when active providers exist and none of them may receive this
    project's data class. A disabled provider, an empty registry or a missing activation is a
    refusal, not capacity, and it is refused here rather than quietly parked.
    """
    project = db.q1(conn, "SELECT * FROM project WHERE id = %s", (stage["project_id"],))
    assert project is not None
    result = projects.availability(conn, project)
    if not result.is_capacity:
        raise TransitionRefused(
            f"{stage['stage_key']}: {result.outcome} is not a capacity condition, so it cannot "
            "park the stage")


def _inner_budget_left(conn: psycopg.Connection, stage: dict[str, Any], to_state: str,
                       ctx: dict[str, Any]) -> None:
    if stage["inner_repairs_used"] >= stage["max_inner_repairs"]:
        raise TransitionRefused(
            f"{stage['stage_key']}: inner repair budget spent "
            f"({stage['inner_repairs_used']}/{stage['max_inner_repairs']}); "
            "the candidate goes to review as a FAIL bundle"
        )


def _blocking_gates_pass(conn: psycopg.Connection, stage: dict[str, Any], to_state: str,
                         ctx: dict[str, Any]) -> None:
    from .bundles import current_bundle

    bundle = current_bundle(conn, stage["id"])
    if bundle is None:
        raise TransitionRefused(f"{stage['stage_key']}: no bundle to pass; run the stage first")
    from . import gates, live_gates

    rows = gates.results_for_bundle(conn, bundle['id'])
    try:
        for attempt_id in {row['attempt_id'] for row in rows}:
            attached = [row for row in rows if row['attempt_id'] == attempt_id]
            live_gates.assert_pinned_results(conn, attempt_id, attached)
    except gates.GateEvidenceError as exc:
        raise TransitionRefused(f"{stage['stage_key']}: {exc}") from exc
    failing = db.q(
        conn,
        """
        SELECT g.gate_def_id, g.status
          FROM gate_result g JOIN gate_def d ON d.id = g.gate_def_id AND d.version = g.gate_def_version
         WHERE g.bundle_id = %s AND d.blocking AND g.status IN ('fail', 'error')
         ORDER BY g.gate_def_id
        """,
        (bundle["id"],),
    )
    if failing:
        listed = ", ".join(f"{row['gate_def_id']}={row['status']}" for row in failing)
        raise TransitionRefused(f"{stage['stage_key']}: blocking gates did not pass ({listed})")


def _needs_approval(conn: psycopg.Connection, stage: dict[str, Any], to_state: str,
                    ctx: dict[str, Any]) -> None:
    if not stage["needs_approval"]:
        raise TransitionRefused(f"{stage['stage_key']}: stage needs no approval")


def _no_approval_needed(conn: psycopg.Connection, stage: dict[str, Any], to_state: str,
                        ctx: dict[str, Any]) -> None:
    if stage["needs_approval"]:
        raise TransitionRefused(
            f"{stage['stage_key']}: stage needs {stage['approval_role']} approval before it can be approved"
        )


def _approval_recorded(conn: psycopg.Connection, stage: dict[str, Any], to_state: str,
                       ctx: dict[str, Any]) -> None:
    from .bundles import current_bundle

    bundle = current_bundle(conn, stage["id"])
    if bundle is None:
        raise TransitionRefused(f"{stage['stage_key']}: no bundle to approve")
    approval = db.q1(
        conn,
        """
        SELECT * FROM approval
         WHERE stage_id = %s AND bundle_id = %s AND decision = 'approve' AND role = %s
         ORDER BY signed_at DESC LIMIT 1
        """,
        (stage["id"], bundle["id"], stage["approval_role"]),
    )
    if approval is None:
        raise TransitionRefused(
            f"{stage['stage_key']}: no {stage['approval_role']} approval recorded against the current bundle "
            f"{bundle['bundle_hash'][:12]}"
        )


def _outer_budget_left(conn: psycopg.Connection, stage: dict[str, Any], to_state: str,
                       ctx: dict[str, Any]) -> None:
    if stage["outer_round"] > stage["max_outer_rounds"]:
        raise TransitionRefused(
            f"{stage['stage_key']}: outer round {stage['outer_round']} exceeds the limit "
            f"{stage['max_outer_rounds']}; escalate instead"
        )


def _escalation_justified(conn: psycopg.Connection, stage: dict[str, Any], to_state: str,
                          ctx: dict[str, Any]) -> None:
    """A stage escalates when its rounds are spent, or earlier for a recorded reason.

    Plan 4.4 lets a reviewer escalate before the round limit when the finding is beyond
    the author's reach (D-30). The reason is the reviewer's evidence reference, and an
    early escalation without one is refused: an escalation nobody can explain is a stage
    that silently stops.
    """
    if stage["outer_round"] >= stage["max_outer_rounds"]:
        return
    reason = str(ctx.get("escalation_reason", "")).strip()
    if not reason:
        raise TransitionRefused(
            f"{stage['stage_key']}: escalation at round {stage['outer_round']} of "
            f"{stage['max_outer_rounds']} needs a recorded reason (plan 4.4 level 1)"
        )
    # D-44c: any non-empty evidence_ref used to count, including the bundle hash the
    # system generates for itself. An escalation is justified by the reviewer's own
    # reference, so the system's own reference is refused: it says nothing a person wrote.
    if reason.startswith("bundle:"):
        raise TransitionRefused(
            f"{stage['stage_key']}: escalation at round {stage['outer_round']} needs a recorded "
            "reason from the reviewer, not the bundle's own hash")


def _upstream_stale(conn: psycopg.Connection, stage: dict[str, Any], to_state: str,
                    ctx: dict[str, Any]) -> None:
    """Invalidated needs the change itself, not a sentence about it (D-44a).

    ``transition`` seeds ``ctx["reason"]`` from the caller's free text, so accepting a
    reason here meant any non-empty sentence satisfied the guard. What has to be present
    is the upstream change: the stale version ids the cascade marked.
    """
    if not ctx.get("stale_versions") and not ctx.get("upstream_change"):
        raise TransitionRefused(
            f"{stage['stage_key']}: invalidated needs the upstream change that caused it "
            "(the artifact and version that moved, or the versions it made stale), not only "
            "a reason")


GUARDS: dict[tuple[str, str], Guard] = {
    ("pending", "ready"): _predecessors_approved,
    ("invalidated", "ready"): _predecessors_approved,
    ("ready", "authoring"): _run_preconditions,
    ("ready", "waiting_capacity"): _capacity_park_justified,
    ("waiting_capacity", "ready"): _run_preconditions,
    ("waiting_capacity", "authoring"): _run_preconditions,
    ("gating", "repairing"): _inner_budget_left,
    ("in_review", "passed"): _blocking_gates_pass,
    ("in_review", "escalated"): _escalation_justified,
    ("passed", "awaiting_approval"): _needs_approval,
    ("passed", "approved"): _no_approval_needed,
    ("awaiting_approval", "approved"): _approval_recorded,
    ("failed", "repairing"): _outer_budget_left,
    ("*", "invalidated"): _upstream_stale,
}


def review_rounds(conn: psycopg.Connection, stage_id: str) -> list[dict[str, Any]]:
    return db.q(
        conn,
        "SELECT outer_round, reviewer, verdict, evidence_ref, bundle_id FROM review "
        "WHERE stage_id = %s ORDER BY outer_round, created_at",
        (stage_id,),
    )


def derive_round(conn: psycopg.Connection, stage_id: str, current_round: int) -> int:
    """The round a bundle for this stage is in, derived from the review rows.

    Round 1 until a review exists; then the highest reviewed round, plus one when the
    review for that round has already been recorded and the stage has moved on. The
    stage column is a cache of this, never the source of truth (M1 review D-22).
    """
    rounds = {row["outer_round"] for row in review_rounds(conn, stage_id)}
    if current_round in rounds:
        return current_round
    return (max(rounds) + 1) if rounds else 1


def begin_round(conn: psycopg.Connection, stage: dict[str, Any], *, actor: str = "orchestrator",
                reason: str = "") -> dict[str, Any]:
    """Move the stage to its next round, derived from the review rows, and log it.

    The next round is the highest reviewed round plus one: a review has just been
    recorded, so the round it judged is over. Nothing here counts attempts or trusts a
    column the caller set.
    """
    rounds = {row["outer_round"] for row in review_rounds(conn, stage["id"])}
    derived = (max(rounds) + 1) if rounds else stage["outer_round"] + 1
    if derived <= stage["outer_round"]:
        return stage
    db.x(conn, "UPDATE stage SET outer_round = %s, inner_repairs_used = 0 WHERE id = %s",
         (derived, stage["id"]))
    events.log_event(conn, actor, "stage.round",
                     {"stage": stage["stage_key"], "outer_round": derived, "reason": reason},
                     project_id=stage["project_id"], stage_id=stage["id"])
    return projects.stage_row(conn, stage["project_id"], stage["stage_key"])


TAKEOVER_DECISIONS = {
    "fix_by_hand": "fix it by hand",
    "split_and_rerun": "split the task and re-run",
    "loop_back_upstream": "loop back and change an upstream artifact, which invalidates it",
    "defer_with_client": "defer the item through a change request with the client's agreement",
}


def record_human_takeover(
    conn: psycopg.Connection,
    stage: dict[str, Any],
    *,
    actor: str,
    decision: str,
    authorizes: list[str],
    evidence_ref: str,
    note: str = "",
) -> dict[str, Any]:
    """Plan 4.4 level 2: the owner takes an escalated stage over and says what happens next.

    The takeover is a real transition (``escalated`` -> ``human_takeover``, which sets
    ``escalation_level`` to 2), not a flag written beside the state, and the decision it
    carries is written to the audit log in one row that names the person, the decision,
    what it authorizes and where the decision was given. A takeover with no evidence, no
    named decision or nothing authorized is refused: it is the record a reviewer reads to
    know who took responsibility and for what.
    """
    from_state = stage["state"]
    if from_state != "escalated":
        raise TransitionRefused(
            f"{stage['stage_key']}: a human takeover is recorded on an escalated stage; this one "
            f"is {from_state}")
    if decision not in TAKEOVER_DECISIONS:
        raise TransitionRefused(
            f"unknown takeover decision {decision!r}; choose from {sorted(TAKEOVER_DECISIONS)}")
    if not actor.strip() or not evidence_ref.strip() or not authorizes:
        raise TransitionRefused(
            "a human takeover needs who took it, where the decision was given, and what it "
            "authorizes")
    moved = transition(conn, stage, "human_takeover", actor=actor,
                       reason=f"plan 4.4 level 2: {TAKEOVER_DECISIONS[decision]} ({evidence_ref})",
                       ctx={"takeover_decision": decision})
    events.log_event(
        conn,
        actor,
        "stage.human_takeover",
        {"stage": stage["stage_key"], "from": from_state, "to": moved["state"],
         "escalation_level": moved["escalation_level"], "decision": decision,
         "decision_text": TAKEOVER_DECISIONS[decision], "authorizes": list(authorizes),
         "evidence_ref": evidence_ref, "note": note},
        project_id=stage["project_id"], stage_id=stage["id"],
    )
    row = db.q1(
        conn,
        "SELECT id, ts, actor, type, payload_json FROM event_log "
        "WHERE stage_id = %s AND type = 'stage.human_takeover' ORDER BY id DESC LIMIT 1",
        (stage["id"],),
    )
    if row is None:  # pragma: no cover - the insert above either wrote or raised
        raise TransitionRefused("the takeover was not written to the audit log")
    return {
        "stage": stage["stage_key"],
        "from_state": from_state,
        "to_state": moved["state"],
        "escalation_level": moved["escalation_level"],
        "decision": decision,
        "decision_text": TAKEOVER_DECISIONS[decision],
        "authorizes": list(authorizes),
        "evidence_ref": evidence_ref,
        "recorded_by": actor,
        "event_id": row["id"],
        "recorded_at": row["ts"].isoformat(),
    }


def can_transition(from_state: str, to_state: str) -> bool:
    return to_state in WILDCARD_TARGETS or to_state in ALLOWED.get(from_state, set())


def transition(
    conn: psycopg.Connection,
    stage: dict[str, Any],
    to_state: str,
    *,
    actor: str = "orchestrator",
    reason: str = "",
    ctx: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Move a stage to ``to_state`` or refuse. Returns the refreshed stage row."""
    ctx = dict(ctx or {})
    ctx.setdefault("reason", reason)
    from_state = stage["state"]
    if from_state == to_state:
        return stage
    if not can_transition(from_state, to_state):
        raise TransitionRefused(f"{stage['stage_key']}: {from_state} -> {to_state} is not a legal transition")
    guard = GUARDS.get((from_state, to_state)) or GUARDS.get(("*", to_state))
    if guard is not None:
        guard(conn, stage, to_state, ctx)
    db.x(
        conn,
        """
        UPDATE stage
           SET state = %s,
               opened_at = CASE WHEN %s = 'authoring' AND opened_at IS NULL THEN now() ELSE opened_at END,
               closed_at = CASE WHEN %s IN ('approved', 'invalidated') THEN now() ELSE closed_at END,
               -- plan 4.4: level 1 is the escalation itself, level 2 is human takeover.
               escalation_level = CASE
                   WHEN %s = 'escalated' THEN GREATEST(escalation_level, 1)
                   WHEN %s = 'human_takeover' THEN 2
                   ELSE escalation_level
               END
         WHERE id = %s
        """,
        (to_state, to_state, to_state, to_state, to_state, stage["id"]),
    )
    events.log_event(
        conn,
        actor,
        "stage.transition",
        {"stage": stage["stage_key"], "from": from_state, "to": to_state, "reason": reason},
        project_id=stage["project_id"],
        stage_id=stage["id"],
    )
    return projects.stage_row(conn, stage["project_id"], stage["stage_key"])
