"""Stage execution: the inner loop (author <-> gates) up to the review bundle.

Release 1 is operator driven. ``run_stage`` checks the preconditions, authors (or
repairs), records gate results, runs the inner repair loop within its budget, and
leaves the stage ``in_review`` with a bundle written to disk.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, cast

import psycopg

from . import (
    artifacts,
    attempts,
    bundles,
    checklist,
    critic,
    db,
    events,
    execution,
    failures,
    faults,
    gate_plans,
    gates,
    hashing,
    headroom,
    invalidation,
    live_gates,
    paths,
    projects,
    prompt,
    protected,
    registry,
    routed_call,
    selfbundle,
    state,
)
from . import (
    budget as budget_mod,
)
from .hashing import sha256_text
from .store import ArtifactStore
from .stubs import StubAgents

# The replay marker lives with the gate rows that carry it, so a reader of gate_result
# does not have to import the runner to find out what a replay looks like.
STUB_TOOL_VERSION = gates.REPLAY_TOOL_VERSION

_RUN_TREE: dict[str, str] = {}


def _run_tree() -> str:
    """The tree the gates run on, measured once per process.

    Measured, not remembered: selfbundle.source_tree reads the files and hashes them. Once
    per process is once per run for the CLI, and it keeps a test that runs a dozen stages
    from hashing the tree a dozen times.
    """
    if "tree_sha256" not in _RUN_TREE:
        _RUN_TREE["tree_sha256"] = selfbundle.source_tree(paths.ROOT)["tree_sha256"]
    return _RUN_TREE["tree_sha256"]


class RunRefused(RuntimeError):
    pass


def _fault_point(name: str) -> None:
    """Block at a named point so a test can SIGKILL this process (M1 review D-06).

    The points live in ``pipe.faults``; this wrapper keeps the call sites short. A
    normal run never sets ``PIPE_KILL_AT``.
    """
    faults.fault_point(name)


def _catalog() -> dict[str, Any]:
    return cast(dict[str, Any],
                json.loads((paths.fixtures_dir() / "catalog.json").read_text(encoding="utf-8")))


def _input_bundle_hash(upstream: list[dict[str, Any]], brief: dict[str, Any] | None = None) -> str:
    return projects.input_hash(upstream, brief)


def _pinned_brief(conn: psycopg.Connection, store: ArtifactStore, project: dict[str, Any],
                  stage: dict[str, Any], upstream: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The revision of the brief the stage's latest author attempt was made against.

    A repair must not read "the newest brief": a version registered after the author ran would
    give the repair words the author never saw. The revision comes from the author attempt's own
    input hash. If none reproduces it the repair refuses rather than guess.
    """
    if projects.BRIEF_FOR_STAGE.get(stage["stage_key"]) is None:
        return None
    brief = projects.brief_used(conn, store, project, stage, upstream)
    if brief is None:
        raise RunRefused(
            f"no registered {projects.BRIEF_FOR_STAGE[stage['stage_key']]} brief reproduces the "
            "author attempt's input hash; the repair will not guess which words the author was given")
    return brief


def _store_output(conn: psycopg.Connection, store: ArtifactStore, *, project: dict[str, Any],
                  stage: dict[str, Any], attempt: dict[str, Any], output: dict[str, Any]) -> list[str]:
    """Write the agent's files and its structured output as immutable versions."""
    # D-31: the set is completed against the list this attempt is supposed to produce,
    # never trusted as a whole because one version exists. A kill between two files used
    # to leave a partial set that the next run accepted as complete.
    version_ids: list[str] = []
    for index, file in enumerate(output["files"]):
        logical_name = f"{stage['stage_key']}/{file['path']}"
        version = artifacts.version_for_attempt(conn, attempt["id"], logical_name)
        if version is None:
            version = artifacts.create_version(
                conn, store,
                project_id=project["id"],
                logical_name=logical_name,
                content=file["content"],
                attempt_id=attempt["id"],
            )
        version_ids.append(version["id"])
        if index == 0:
            _fault_point("artifacts-between-files")
    summary = {
        "files": [file["path"] for file in output["files"]],
        "checklist": output.get("checklist", []),
        "assumptions": output.get("assumptions", []),
        "asks": output.get("asks", []),
        "contract_issues": output.get("contract_issues", []),
        "change_log": output.get("change_log", {}),
    }
    summary_name = f"{stage['stage_key']}/agent_output.json"
    summary_version = artifacts.version_for_attempt(conn, attempt["id"], summary_name)
    if summary_version is None:
        summary_version = artifacts.create_version(
            conn, store,
            project_id=project["id"],
            logical_name=summary_name,
            content=json.dumps(summary, indent=2, sort_keys=True) + "\n",
            attempt_id=attempt["id"],
        )
    version_ids.append(summary_version["id"])
    return version_ids


def _link_edges(conn: psycopg.Connection, upstream: list[dict[str, Any]], version_ids: list[str]) -> None:
    for version_id in version_ids:
        for source in upstream:
            artifacts.add_edge(conn, source["id"], version_id)


def _record_replay_gates(conn: psycopg.Connection, store: ArtifactStore, stage: dict[str, Any],
                  attempt: dict[str, Any], stubs: StubAgents, scenario_index: int,
                  *, source_tree_hash: str) -> list[dict[str, Any]]:
    scenario = stubs.gate_scenario(stage["stage_key"], scenario_index)
    failures = scenario.get("failures", {})
    scores = scenario.get("scores", {})
    results: list[dict[str, Any]] = []
    for gate in registry.gate_defs_for_stage(conn, stage["stage_key"]):
        spec = failures.get(gate["id"])
        if spec:
            status = spec.get("status", "fail")
            raw = spec.get("raw", f"$ {gate['command']}\n{status}\n")
            findings = spec.get("findings", [])
            duration = spec.get("duration_ms", 55)
        else:
            status = "pass"
            raw = f"$ {gate['command']}\nok: 0 findings\n"
            findings = []
            duration = 40
        result = gates.record_gate_result(
            conn, store,
            attempt_id=attempt["id"],
            gate_def=gate,
            status=status,
            raw_output=raw,
            findings=findings,
            score=scores.get(gate["id"]),
            duration_ms=duration,
            # M1 runs stub agents: no command ran, and the evidence says so instead of
            # borrowing a real exit code. The tree hash is the tree this replay was
            # recorded for: a real digest, which is what makes a bundle built on another
            # tree refusable, and the stub tool version above is what stops that digest
            # being read as a live run.
            exit_code=0 if status == "pass" else (2 if status == "error" else 1),
            started_at=datetime.now(timezone.utc),
            tool_version=STUB_TOOL_VERSION,
            source_tree_hash=source_tree_hash,
        )
        results.append(result)
        _fault_point("gates-between-results")
    _fault_point("gates")
    return results


def _record_refusal(conn: psycopg.Connection, project_ref: str, stage_key: str, reason: str) -> None:
    """Persist a refused run against its stage, naming what was refused."""
    try:
        project = projects.require_project(conn, project_ref)
        stage = projects.stage_row(conn, project["id"], stage_key)
    except Exception:  # a refusal about a project that does not exist is still a refusal
        events.log_event(conn, "orchestrator", "run.refused",
                         {"stage": stage_key, "reason": reason})
        return
    events.log_event(conn, "orchestrator", "run.refused",
                     {"stage": stage_key, "reason": reason, "state": stage["state"]},
                     project_id=project["id"], stage_id=stage["id"])


def _critic_pass(conn: psycopg.Connection, store: ArtifactStore, project: dict[str, Any],
                 stage: dict[str, Any], stubs: StubAgents) -> dict[str, Any] | None:
    """Record the critic's report for the attempt it judges, or leave the stage without one.

    A stage with no critic pin has no critic pass: staging_acceptance is the case, and its review records a
    human instead. A stage whose stub carries no report payload produces no artifact, which is how the
    absence case is exercised against a real run rather than against a test that deleted a file.
    """
    pin = registry.model_pin(conn, stage["stage_key"], "critic")
    if pin is None:
        return None
    payload = stubs.critic_output(stage["stage_key"])
    if payload is None:
        return None
    judged = db.q1(
        conn,
        "SELECT * FROM attempt WHERE stage_id = %s AND outer_round = %s AND kind <> 'critic' "
        "ORDER BY inner_index DESC, started_at DESC LIMIT 1",
        (stage["id"], stage["outer_round"]),
    )
    if judged is None:
        return None
    logical_name = f"{stage['stage_key']}/critic_report.json"
    existing = artifacts.version_for_attempt(conn, judged["id"], logical_name)
    if existing is not None:
        return existing  # the pass already ran for this attempt; a re-run must not add a second report
    attempt, _ = attempts.get_or_create(
        # The critic attempt carries the inner index of the attempt it judges, so a repaired stage has one
        # critic pass per attempt rather than several rows that look like duplicates of each other.
        conn, stage=stage, kind="critic", inner_index=int(judged["inner_index"]), pin=pin,
        prompt_hash=hashing.canonical_hash({"critic_pass": stage["stage_key"], "judged": judged["id"]}),
        input_bundle_hash=judged["input_bundle_hash"],
        input_version_ids=list(judged["input_version_ids"] or []),
    )
    version = artifacts.create_version(
        conn, store, project_id=project["id"], logical_name=logical_name,
        content=critic.build(payload, model_id=pin["model_id"]), attempt_id=attempt["id"],
    )
    attempts.finish(conn, attempt["id"], status="ok", serving_transport="stub",
                    output_version_ids=[version["id"]])
    events.log_event(conn, "critic", "critic.report",
                     {"stage": stage["stage_key"], "report_version": version["id"],
                      "report_hash": version["content_hash"], "judged_attempt": judged["id"]},
                     project_id=project["id"], stage_id=stage["id"])
    return version


def _record_gates(conn: psycopg.Connection, store: ArtifactStore, stage: dict[str, Any],
                  attempt: dict[str, Any], stubs: StubAgents, scenario_index: int, *,
                  source_tree_hash: str, gate_plan: live_gates.PlanForAttempt | None = None,
                  replay_gates_for_test: bool = False) -> list[dict[str, Any]]:
    if gate_plan is not None and not replay_gates_for_test:
        result = live_gates.record(conn, store, stage_key=stage["stage_key"], attempt_id=attempt["id"],
                                   source_tree_hash=source_tree_hash, plan=gate_plan(attempt),
                                   after_result=lambda: _fault_point("gates-between-results"))
        _fault_point("gates")
        return result
    if replay_gates_for_test and gate_plan is None:
        return _record_replay_gates(conn, store, stage, attempt, stubs, scenario_index,
                                    source_tree_hash=source_tree_hash)
    raise RunRefused("exactly one reviewed live gate plan or explicit test replay is required")


def _context_budget(pin: dict[str, Any]) -> int | None:
    """The tokens the prompt may use: the model's window less a reserve for its answer.

    No window in the registry means no budget, and then the prompt is built whole rather than
    guessed at. The reserve is a quarter of the window, which is the same proportion the plan's
    free-quota measurement basis uses for an answer it does not measure.
    """
    window = pin.get("context_tokens")
    if not window:
        return None
    return max(int(window) - int(window) // 4, 1)


def _answer_budget(conn: psycopg.Connection, stage: dict[str, Any]) -> int:
    """How large an answer this stage asks the provider for.

    A context window is a cap, not a target. The stage declares the answer its job needs in
    ``stage_def.answer_tokens`` and the window only limits it; asking for the window-derived maximum
    is what produced a 24000-token completion request for a stage that writes one document. A stage
    that declares nothing gets the smallest sensible answer, never the window.

    The column arrives with 0018, and some tests build a database at an older level on purpose, so
    its absence is answered rather than raised: a schema without the column declares nothing.
    """
    present = db.q1(
        conn,
        "SELECT 1 AS present FROM information_schema.columns "
        "WHERE table_name = 'stage_def' AND column_name = 'answer_tokens'",
    )
    if present is None:
        return 1024
    row = db.q1(conn, "SELECT answer_tokens FROM stage_def WHERE key = %s", (stage["stage_key"],))
    declared = row["answer_tokens"] if row is not None else None
    return int(declared) if declared else 1024


@dataclass(frozen=True)
class Shrink:
    """What a provider's measured ceiling left for the prompt, and the terms it left it in."""

    budget: int
    ceiling: int
    answer: int
    headroom: int
    # the completion the request will ask for, floor and headroom included, so the reason a shrunk
    # prompt produces names the number that actually took the room
    ask: int = 0


def _overflow_caused_by_the_answer_budget(overflow: failures.ContextOverflow,
                                          shrink: Shrink | None) -> failures.ContextOverflow:
    """An overflow from a shrunk prompt is a budget problem, not a context-ladder problem.

    Without a ceiling the ladder's refusal stands exactly as it is. With one, the reason names the
    terms that produced the small prompt, so the next reader is sent to the answer budget rather
    than to the context ladder, which has already done everything it can.
    """
    if shrink is None:
        return overflow
    return failures.ContextOverflow(
        f"{overflow.reason}; the {shrink.budget}-token prompt budget is what the provider's "
        f"{shrink.ceiling}-token request budget left after this stage's {shrink.ask}-token "
        f"completion ask ({shrink.answer}-token answer plus {shrink.headroom} tokens of reasoning "
        f"headroom, floored at {budget_mod.COMPLETION_FLOOR_TOKENS} for a model that reasons), so "
        f"the answer budget is the number to bring down, not the context ladder",
        reduced=True,
        protected_keys=overflow.protected_keys,
        protected_tokens=overflow.protected_tokens,
        budget=overflow.budget)


def _answer_effort(conn: psycopg.Connection, stage: dict[str, Any],
                   model_id: str) -> tuple[str | None, str | None]:
    """What the stage declared for this model, and what the call may send: (declared, applied).

    The value is declared per stage, like the model and the answer budget, and it comes from
    ``stage_def`` and from nowhere else. A family that accepts efforts refuses one it does not list,
    here, because the provider answers that with a 400 and a 400 costs a call to learn what the
    registry already knows. A model that takes no effort gets ``None`` as the applied value, and the
    declared value is returned beside it so the attempt can record that the stage asked for depth
    the model could not give rather than losing the fact.
    """
    present = db.q1(
        conn,
        "SELECT 1 AS present FROM information_schema.columns "
        "WHERE table_name = 'stage_def' AND column_name = 'reasoning_effort'",
    )
    if present is None:
        return None, None
    row = db.q1(conn, "SELECT reasoning_effort FROM stage_def WHERE key = %s",
                (stage["stage_key"],))
    declared = row["reasoning_effort"] if row is not None else None
    try:
        return declared, budget_mod.validate_effort(model_id, declared)
    except ValueError as refused:
        raise RunRefused(str(refused)) from refused


def _recorded_correction(conn: psycopg.Connection, stage: dict[str, Any],
                         wanted: int) -> tuple[int, str, str, int] | None:
    """The corrected ask a cut completion earned for this stage: (headroom, basis, attempt id).

    Read from the latest attempt at the stage, and only while that attempt is the one that carries
    the correction: once the retry has run, its own row is the latest and the correction is history.
    """
    row = db.q1(
        conn,
        "SELECT id, corrected_completion, retry_index FROM attempt WHERE stage_id = %s "
        "ORDER BY finished_at DESC NULLS LAST, started_at DESC LIMIT 1",
        (stage["id"],),
    )
    if row is None or row["corrected_completion"] is None:
        return None
    corrected = int(row["corrected_completion"])
    # the index is read from the row the retry answers, never counted, so a re-run after a crash
    # computes the same key and finds the retry it already made
    index = int(row["retry_index"] or 1)
    return (max(corrected - int(wanted), 0),
            (f"the corrected ask recorded on the attempt that was cut at the budget: {corrected} "
             f"completion tokens for a {wanted}-token answer"),
            str(row["id"]), index)


def _record_effort(conn: psycopg.Connection, attempt_id: str, *, declared: str | None,
                   applied: str | None) -> None:
    """Write what the stage declared and what the call sent, on a schema that has the columns."""
    present = db.q1(
        conn,
        "SELECT 1 AS present FROM information_schema.columns "
        "WHERE table_name = 'attempt' AND column_name = 'reasoning_effort_declared'",
    )
    if present is not None:
        db.x(conn, "UPDATE attempt SET reasoning_effort_declared = %s, reasoning_effort_applied = %s "
                   "WHERE id = %s", (declared, applied, attempt_id))


def _reasoning_headroom(conn: psycopg.Connection, *, stage_id: str | None, model_id: str,
                        reasoning_effort: str | None) -> tuple[int, str]:
    """The headroom for this stage, from the one implementation in ``headroom``."""
    return headroom.for_stage(conn, stage_id=stage_id, model_id=model_id,
                              reasoning_effort=reasoning_effort)


def _pin_model(pin: dict[str, Any]) -> str:
    """The model a pin names, or the empty string when it names none.

    Three places ask this question - the ceiling reader, the serve path and the repair path - and
    they must answer it the same way: a pin without a model id reaches the effort and headroom
    lookups as the empty string, which is a state the lookups answer for, rather than as the string
    "None", which is a model nobody pinned.
    """
    return str(pin.get("model_id") or "")


def _shrink_to_the_ceiling(conn: psycopg.Connection, stage: dict[str, Any],
                           pin: dict[str, Any], budget: int | None,
                           *, wanted: int, headroom: int) -> Shrink | None:
    """Apply the ceiling the last 413 measured to this attempt's prompt budget.

    A 413 measured the whole request, so the prompt may only take what the ceiling leaves after the
    completion the call will ask for: the answer plus the reasoning headroom. Shrinking the prompt to
    the ceiling itself re-sends a request that is still over it and earns a second 413. The reduced
    pack is a materially different input, so its record is written on the attempt like any other
    reduction (R4-3).

    ``wanted`` is the answer budget the request asks for, and it is a separate number from
    ``budget``, which is how large the prompt may be. They are not interchangeable: feeding the
    prompt budget in as the answer computes a completion larger than the whole ceiling, which leaves
    zero for the prompt and would build an empty pack. When the ceiling cannot cover the completion
    the stage asks for at all, this refuses and names both numbers rather than packing nothing.
    """
    model_id = _pin_model(pin)
    row = db.q1(
        conn,
        """
        SELECT shrink_to, error_class FROM attempt
         WHERE stage_id = %s AND error_class IN ('request_too_large', 'token_window_exhausted')
           AND model_id = %s AND shrink_to IS NOT NULL
         ORDER BY finished_at DESC NULLS LAST
         LIMIT 1
        """,
        (stage["id"], model_id),
    )
    if row is None or row["shrink_to"] is None:
        return None
    ceiling = int(row["shrink_to"])
    # A refusal about the minute's token window measures the request against the window's budget,
    # not against a per-request ceiling, so the number is the same and its name is not.
    basis = ("the provider's per-minute window of" if row["error_class"] == "token_window_exhausted"
             else "the provider's ceiling of")
    ask = budget_mod.output_budget(model_id, wanted, headroom=headroom)
    allowance = budget_mod.prompt_allowance(ceiling, ask)
    if allowance <= 0:
        raise RunRefused(
            f"{basis} {ceiling} tokens leaves nothing for the prompt once the "
            f"{wanted}-token answer and {headroom} tokens of headroom are counted, so no retry is "
            f"built: the answer budget is the number to bring down")
    shrunk = allowance if budget is None else min(budget, allowance)
    return Shrink(budget=shrunk, ceiling=ceiling, answer=int(wanted), headroom=headroom,
                  ask=ask)


def _serve(conn: psycopg.Connection, *, attempt: dict[str, Any], stage: dict[str, Any],
           project: dict[str, Any], prompt_text: str | None, max_output_tokens: int,
           stubs: StubAgents, reasoning_effort: str | None = None, headroom: int | None = None,
           defects: list[str] | None = None, serve_with: str | None = None) -> dict[str, Any]:
    """One stage answer: from the browser worker when that route is named, otherwise the pin's.

    The route is chosen here and only here, so the stage path has one place that decides what
    serves a stage, and the browser route cannot be entered by a pin or by a provider refusing.
    """
    if serve_with == "browser":
        return execution.run_browser(conn, attempt=attempt, stage_key=stage["stage_key"],
                                     project=project, prompt_text=prompt_text,
                                     max_output_tokens=max_output_tokens, serve_with=serve_with)
    call_kwargs: dict[str, Any] = {
        "attempt": attempt, "stage_key": stage["stage_key"], "role": "author", "project": project,
        "stubs": stubs, "prompt_text": prompt_text, "max_output_tokens": max_output_tokens,
        "reasoning_effort": reasoning_effort, "headroom": headroom}
    if defects is not None:
        # only a repair carries defects: passing the key with None would make every author call
        # look like a repair to anything that reads the call by its arguments
        call_kwargs["defects"] = defects
    return execution.run(conn, **call_kwargs)


def _author(conn: psycopg.Connection, store: ArtifactStore, project: dict[str, Any],
            stage: dict[str, Any], stubs: StubAgents, catalog: dict[str, Any],
            serve_with: str | None = None) -> dict[str, Any]:
    upstream = prompt.upstream_versions(conn, project, stage)
    pin = registry.model_pin(conn, stage["stage_key"], "author")
    if pin is None:
        raise RunRefused(f"no author model pinned for {stage['stage_key']}")
    brief = None
    brief_name = projects.BRIEF_FOR_STAGE.get(stage["stage_key"])
    if brief_name is not None:
        brief = projects.latest_brief(conn, store, project["id"], brief_name)
        if brief is None:
            raise RunRefused(
                f"{stage['stage_key']} needs a {brief_name} brief and the project has none; "
                f"register one with `pipe project brief {project['name']} --name {brief_name} --file F`. "
                "There is no fall back to the catalog title.")
    # The pack is built against the pinned model's context window when the registry knows it, and
    # the record of that pack is written on the attempt: a reduced prompt is a materially different
    # input, so it is never silent (R4-3).
    wanted = _answer_budget(conn, stage)
    model_id = _pin_model(pin)
    declared_effort, effort = _answer_effort(conn, stage, model_id)
    headroom, headroom_basis = _reasoning_headroom(conn, stage_id=stage["id"], model_id=model_id,
                                                   reasoning_effort=effort)
    correction = _recorded_correction(conn, stage, wanted)
    corrected_from: str | None = None
    corrected_index: int | None = None
    if correction is not None:
        headroom, headroom_basis, corrected_from, corrected_index = correction
    events.log_event(conn, "orchestrator", "budget.headroom",
                     {"tokens": headroom, "basis": headroom_basis, "stage": stage["stage_key"],
                      "model": model_id, "reasoning_effort": effort,
                      "declared_reasoning_effort": declared_effort},
                     project_id=project["id"], stage_id=stage["id"])
    shrink = _shrink_to_the_ceiling(conn, stage, pin, _context_budget(pin), wanted=wanted,
                                    headroom=headroom)
    budget = shrink.budget if shrink is not None else _context_budget(pin)
    packed = None
    if budget is None:
        prompt_text = prompt.build_author_prompt(
            conn, store, project=project, stage=stage, catalog=catalog, upstream_versions=upstream,
            brief=brief,
        )
    else:
        try:
            prompt_text, packed = prompt.packed_author_prompt(
                conn, store, project=project, stage=stage, catalog=catalog,
                upstream_versions=upstream, budget=budget, brief=brief
            )
        except failures.ContextOverflow as overflow:
            raise _overflow_caused_by_the_answer_budget(overflow, shrink) from overflow
    attempt, _created = attempts.get_or_create(
        conn,
        stage=stage,
        kind="author",
        inner_index=stage["inner_repairs_used"],
        pin=pin,
        prompt_hash=sha256_text(prompt_text),
        input_bundle_hash=_input_bundle_hash(upstream, brief),
        input_version_ids=[v["id"] for v in upstream],
        # a retry answers the attempt that was cut, and the key carries that, so the second attempt
        # is a new row by construction rather than by a later update on the row it replaces
        retry_of=corrected_from,
        retry_index=corrected_index,
    )
    _record_effort(conn, attempt["id"], declared=declared_effort, applied=effort)
    # The routing decision is written by the execution path, against this exact attempt, whether
    # the call may proceed or not. It is not written here: a second writer is a second route, and
    # this module no longer decides whether a provider may be dialled.
    if packed is not None:
        db.x(conn, "UPDATE attempt SET pack_hash = %s, reduction_record = %s WHERE id = %s",
             (packed.pack_hash, json.dumps(packed.record), attempt["id"]))
        # the row was just updated, so this read-back is a row
        attempt = cast(dict[str, Any],
                       db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt["id"],)))
    _fault_point("attempt")
    if attempt["status"] != "ok":
        # The author's call goes through the single execution path, stub or live: the pin decides
        # which, and a transport failure is classified where every other call is classified and
        # applied exactly once. A caller that catches CallFailed reports it and does not apply it
        # again. This module constructs no transport and holds no route of its own.
        try:
            served = _serve(conn, attempt=attempt, stage=stage, project=project,
                            prompt_text=prompt_text,
                            # the reasoning headroom is applied once, inside
                            # prompt.author_request, so this is the answer the stage wants
                            max_output_tokens=wanted, stubs=stubs, reasoning_effort=effort,
                            headroom=headroom, serve_with=serve_with)
        except routed_call.CallRefused as refused:
            # The call may not be made at all: no transport was constructed, and the stage stops
            # here with the reason the decision recorded.
            events.log_event(conn, "orchestrator", "attempt.refused",
                             {"stage": stage["stage_key"], "kind": "author", "reason": str(refused)},
                             project_id=project["id"], stage_id=stage["id"])
            raise RunRefused(f"{stage['stage_key']}: {refused}") from refused
        except routed_call.CallFailed as failed:
            events.log_event(conn, "author", "attempt.failed",
                             {"stage": stage["stage_key"],
                              "error_class": failed.outcome["answer"].error_class,
                              "reason": str(failed)},
                             project_id=project["id"], stage_id=stage["id"])
            raise RunRefused(f"{stage['stage_key']}: {failed}") from failed
        output = served["output"]
        violations = protected.check_project(conn, project, output["files"], stage["stage_key"])
        if violations:
            # The attempt fails and the stage records its disposition through the one place that
            # classifies failures, so the row and the stage agree instead of the runner inventing
            # a status here. The protected-path classification is kept as its own error class.
            failures.apply(
                conn, stage=stage, attempt=attempt,
                answer=failures.Answer(
                    kind=failures.INVALID_OUTPUT, stage_state="repairing",
                    attempt_status="invalid_output", error_class="protected_path", repair=True,
                    reason="the attempt wrote a protected path: "
                           + "; ".join(f"{v.path} ({v.rule})" for v in violations)),
            )
            events.log_event(conn, "gatekeeper", "attempt.failed",
                             {"stage": stage["stage_key"], "reason": "protected path",
                              "violations": [v.as_dict() for v in violations]},
                             project_id=project["id"], stage_id=stage["id"])
            raise RunRefused(
                f"{stage['stage_key']}: attempt rejected before gates: "
                + "; ".join(f"{v.path} ({v.rule})" for v in violations)
            )
        version_ids = _store_output(conn, store, project=project, stage=stage, attempt=attempt, output=output)
        _link_edges(conn, upstream, version_ids)
        _fault_point("artifacts")
        attempt = attempts.finish(
            conn, attempt["id"], status="ok", output_version_ids=version_ids,
            tokens_in=served["tokens_in"] if served["tokens_in"] is not None else len(prompt_text) // 4,
            tokens_out=served["tokens_out"] if served["tokens_out"] is not None else 400,
            serving_model_id=served["serving_model_id"],
            serving_provider_id=served["serving_provider_id"],
            serving_transport=served["serving_transport"],
            deviation_reason=served.get("deviation_reason"))
        events.log_event(conn, "author", "attempt.completed",
                         {"stage": stage["stage_key"], "kind": "author", "versions": len(version_ids),
                          "served_by": served["serving_transport"]},
                         project_id=project["id"], stage_id=stage["id"])
    return attempt


def _change_log_entries(change_log: Any) -> list[dict[str, Any]]:
    """The repair change log as a list of entries, which is the shape REPAIR_ROLE asks for.

    D-43: the runner read a map keyed by defect id, so an agent that followed the prompt
    and returned a list was silently ignored. A map is still accepted, because a stub or
    an older fixture may send one, but a list is the contract.
    """
    if not change_log:
        return []
    if isinstance(change_log, dict):
        return [{"id": key, **(value if isinstance(value, dict) else {"change": str(value)})}
                for key, value in change_log.items()]
    return [entry for entry in change_log if isinstance(entry, dict)]


def _repair(conn: psycopg.Connection, store: ArtifactStore, project: dict[str, Any],
            stage: dict[str, Any], stubs: StubAgents, catalog: dict[str, Any],
            serve_with: str | None = None) -> dict[str, Any]:
    from . import repair as repair_mod

    upstream = prompt.upstream_versions(conn, project, stage)
    pin = registry.model_pin(conn, stage["stage_key"], "author")
    if pin is None:
        raise RunRefused(f"no author model pinned for {stage['stage_key']}")
    brief = repair_mod.build_repair_brief(
        conn, store, stage, checklist_gaps=checklist.gaps(conn, store, stage, catalog))
    pinned = _pinned_brief(conn, store, project, stage, upstream)
    prompt_text = prompt.build_repair_prompt(brief=brief["text"], input_brief=pinned)
    attempt, _created = attempts.get_or_create(
        conn,
        stage=stage,
        kind="repair",
        inner_index=stage["inner_repairs_used"],
        pin=pin,
        prompt_hash=sha256_text(prompt_text),
        input_bundle_hash=_input_bundle_hash(upstream, pinned),
        input_version_ids=[v["id"] for v in upstream],
    )
    repair_model = _pin_model(pin)
    repair_declared, repair_effort = _answer_effort(conn, stage, repair_model)
    repair_headroom, _repair_basis = _reasoning_headroom(conn, stage_id=stage["id"],
                                                         model_id=repair_model,
                                                         reasoning_effort=repair_effort)
    _record_effort(conn, attempt["id"], declared=repair_declared, applied=repair_effort)
    if attempt["status"] != "ok":
        try:
            served = _serve(conn, attempt=attempt, stage=stage, project=project,
                            prompt_text=prompt_text,
                            max_output_tokens=_answer_budget(conn, stage), stubs=stubs,
                            reasoning_effort=repair_effort, headroom=repair_headroom,
                            defects=list(brief["defect_ids"]), serve_with=serve_with)
        except routed_call.CallRefused as refused:
            events.log_event(conn, "orchestrator", "attempt.refused",
                             {"stage": stage["stage_key"], "kind": "repair", "reason": str(refused)},
                             project_id=project["id"], stage_id=stage["id"])
            raise RunRefused(f"{stage['stage_key']}: {refused}") from refused
        except routed_call.CallFailed as failed:
            events.log_event(conn, "author", "attempt.failed",
                             {"stage": stage["stage_key"], "kind": "repair",
                              "error_class": failed.outcome["answer"].error_class,
                              "reason": str(failed)},
                             project_id=project["id"], stage_id=stage["id"])
            raise RunRefused(f"{stage['stage_key']}: {failed}") from failed
        output = served["output"]
        violations = protected.check_project(conn, project, output["files"], stage["stage_key"])
        if violations:
            attempts.finish(conn, attempt["id"], status="invalid_output", error_class="protected_path")
            raise RunRefused(
                f"{stage['stage_key']}: repair rejected before gates: "
                + "; ".join(f"{v.path} ({v.rule})" for v in violations)
            )
        version_ids = _store_output(conn, store, project=project, stage=stage, attempt=attempt, output=output)
        _link_edges(conn, upstream, version_ids)
        for entry in _change_log_entries(output.get("change_log")):
            if not brief.get("review_id"):
                break
            defect_id = entry.get("id")
            if not defect_id:
                raise RunRefused(
                    f"{stage['stage_key']}: a repair change_log entry has no id; REPAIR_ROLE "
                    "asks for one entry per defect, each carrying its own id")
            db.x(
                conn,
                """
                UPDATE defect SET change_log = %s
                 WHERE local_id = %s AND review_id = (
                     SELECT id FROM review WHERE stage_id = %s ORDER BY created_at DESC LIMIT 1)
                """,
                (json.dumps({key: value for key, value in entry.items() if key != "id"}, sort_keys=True),
                 defect_id, stage["id"]),
            )
        attempt = attempts.finish(
            conn, attempt["id"], status="ok", output_version_ids=version_ids,
            tokens_in=served["tokens_in"] if served["tokens_in"] is not None else len(prompt_text) // 4,
            tokens_out=served["tokens_out"] if served["tokens_out"] is not None else 400,
            serving_model_id=served["serving_model_id"],
            serving_provider_id=served["serving_provider_id"],
            serving_transport=served["serving_transport"],
            deviation_reason=served.get("deviation_reason"))
        events.log_event(conn, "author", "attempt.completed",
                         {"stage": stage["stage_key"], "kind": "repair", "versions": len(version_ids),
                          "served_by": served["serving_transport"]},
                         project_id=project["id"], stage_id=stage["id"])
    return attempt


def _capacity_park(conn: psycopg.Connection, project: dict[str, Any], stage: dict[str, Any],
                   *, reason: str) -> dict[str, Any] | None:
    """Park the stage when no configured provider may serve its data class.

    Returns the run result for the park, or ``None`` when the stage may proceed. The decision is
    the typed classification, never the absence of an activation: a provider that is not
    activated is an authorization problem and is refused further down, not parked here. A park
    writes no attempt, so it cannot consume a retry, fabricate output or move the tier.
    """
    result = projects.availability(conn, project)
    if not result.is_capacity:
        return None
    parked = state.transition(conn, stage, "waiting_capacity", actor="orchestrator",
                              reason=reason, ctx={"availability": result.outcome})
    events.log_event(conn, "orchestrator", "stage.capacity_park",
                     {"stage": stage["stage_key"], "availability": result.outcome,
                      "data_class": result.data_class, "candidates": list(result.candidates)},
                     project_id=project["id"], stage_id=parked["id"])
    return {"stage": stage["stage_key"], "state": parked["state"], "parked": True,
            "error_class": failures.CAPACITY_UNKNOWN, "availability": result.as_dict(),
            "attempt": None, "retry_at": None,
            "problems": projects.preconditions(conn, project, stage["stage_key"])}


def run_stage(conn: psycopg.Connection, store: ArtifactStore, project_ref: str,
              stage_key: str, stubs: StubAgents | None = None,
              outdir: str | None = None, serve_with: str | None = None, *,
              gate_plan: live_gates.PlanForAttempt | None = None,
              replay_gates_for_test: bool = False) -> dict[str, Any]:
    """Run one stage. A refused transition is reported as a refused run.

    ``serve_with="browser"`` serves the stage from the browser worker instead of the pinned
    provider. It is opt-in by name and it is not a fallback: nothing selects it implicitly.
    """
    try:
        return _run_stage(conn, store, project_ref, stage_key, stubs=stubs, outdir=outdir,
                          serve_with=serve_with, gate_plan=gate_plan, replay_gates_for_test=replay_gates_for_test)
    except (state.TransitionRefused, gates.GateEvidenceError, gate_plans.PlanRefused) as exc:
        if isinstance(exc, gate_plans.PlanRefused):
            # A refusal that leaves no trace is indistinguishable from a stage that never ran, and the
            # evidence cites these refusals as proof that absence is not a pass.
            _record_refusal(conn, project_ref, stage_key, str(exc))
        raise RunRefused(str(exc)) from exc


def _run_stage(conn: psycopg.Connection, store: ArtifactStore, project_ref: str,
               stage_key: str, stubs: StubAgents | None = None,
               outdir: str | None = None, serve_with: str | None = None, *,
              gate_plan: live_gates.PlanForAttempt | None = None,
              replay_gates_for_test: bool = False) -> dict[str, Any]:
    if (gate_plan is not None) == replay_gates_for_test:
        raise RunRefused("exactly one reviewed live gate plan or explicit test replay is required")
    stubs = stubs or StubAgents()
    catalog = _catalog()
    project = projects.require_project(conn, project_ref)
    stage = projects.stage_row(conn, project["id"], stage_key)

    if stage["state"] == "approved":
        raise RunRefused(f"{stage_key} is already approved")
    if stage["state"] in ("in_review", "passed", "awaiting_approval"):
        raise RunRefused(f"{stage_key} is {stage['state']}; record the review verdict before running it again")
    if stage["state"] == "invalidated":
        stage = state.transition(conn, stage, "ready", actor="operator", reason="re-run after invalidation")
    if stage["state"] == "pending":
        stage = state.transition(conn, stage, "ready", actor="orchestrator", reason="predecessors approved")
    if stage["state"] == "waiting_capacity":
        # Recovery re-evaluates the condition instead of resuming on a stale decision: while no
        # provider may serve the data class the stage stays parked, and once one may, the return
        # edge still runs the preconditions before the stage is ready again.
        park = _capacity_park(conn, project, stage, reason="capacity re-checked before resuming")
        if park is not None:
            return park
        stage = state.transition(conn, stage, "ready", actor="orchestrator",
                                 reason="capacity restored: a provider may serve this data class")
    if stage["state"] == "ready":
        park = _capacity_park(conn, project, stage, reason="no provider may serve this data class")
        if park is not None:
            return park
        stage = state.transition(conn, stage, "authoring", actor="operator", reason="run requested")
    if stage["state"] == "authoring":
        # Resumable: a killed run leaves the stage in authoring with its attempt row.
        # _author reuses that attempt and restores any artifact it had not stored.
        _author(conn, store, project, stage, stubs, catalog, serve_with=serve_with)
        stage = state.transition(conn, stage, "gating", actor="orchestrator", reason="authoring finished")
    elif stage["state"] == "repairing":
        _repair(conn, store, project, stage, stubs, catalog, serve_with=serve_with)
        stage = state.transition(conn, stage, "gating", actor="orchestrator", reason="repair finished")
    elif stage["state"] != "gating":
        raise RunRefused(f"{stage_key} is {stage['state']} and cannot be run")

    while stage["state"] == "gating":
        # The critic report is an artifact of the stage, and a gate over a report has to have the report:
        # the pass runs here, after the authoring attempt it judges and before the gates that read it.
        _critic_pass(conn, store, project, stage, stubs)
        attempt = db.q1(
            conn,
            "SELECT * FROM attempt WHERE stage_id = %s AND outer_round = %s AND kind <> 'critic' "
            "ORDER BY inner_index DESC, started_at DESC LIMIT 1",
            (stage["id"], stage["outer_round"]),
        )
        if attempt is None:
            raise RunRefused(f"{stage_key}: no attempt to gate")
        _record_gates(conn, store, stage, attempt, stubs, stage["inner_repairs_used"],
                      source_tree_hash=_run_tree(), gate_plan=gate_plan,
                      replay_gates_for_test=replay_gates_for_test)
        failures = gates.blocking_failures(conn, attempt["id"])
        checklist_gaps = checklist.gaps(conn, store, stage, catalog)
        # A gate that could not run and left no finding is not a defect in the artifact, so a repair round
        # would be an author asked to fix a crash it cannot see. A gate that errored *with* a finding is
        # repairable, which is the case the replay scenarios already exercise.
        errored = [failure for failure in failures
                   if failure["status"] == "error" and not gates.findings_for(conn, failure["id"])]
        if errored and len(errored) == len(failures):
            # A gate that could not run is not a defect in the artifact, so a repair round would be an
            # author asked to fix a crash it cannot see. Stop and say which gate and why.
            raise RunRefused(
                f"{stage_key}: {', '.join(sorted({str(f['gate_def_id']) for f in errored}))} could not "
                f"run (exit {', '.join(str(f['exit_code']) for f in errored)}); that is a gate or input "
                f"error, not something a repair round can fix")
        if (failures or checklist_gaps) and stage["inner_repairs_used"] < stage["max_inner_repairs"]:
            if failures:
                reason = f"blocking gates failed: {', '.join(f['gate_def_id'] for f in failures)}"
            else:
                reason = (f"{len(checklist_gaps)} checklist items left unfilled by the submission")
                events.log_event(conn, "orchestrator", "checklist.incomplete",
                                 {"stage": stage_key, "gaps": checklist_gaps},
                                 project_id=project["id"], stage_id=stage["id"])
            stage = state.transition(conn, stage, "repairing", actor="orchestrator", reason=reason)
            db.x(conn, "UPDATE stage SET inner_repairs_used = inner_repairs_used + 1 WHERE id = %s",
                 (stage["id"],))
            stage = projects.stage_row(conn, project["id"], stage_key)
            _repair(conn, store, project, stage, stubs, catalog, serve_with=serve_with)
            stage = state.transition(conn, stage, "gating", actor="orchestrator", reason="repair finished")
            continue
        # The stage moves to in_review only once its bundle exists on disk (D-31): a crash
        # between creating the bundle row and writing the text would otherwise leave a
        # stage that is in review with nothing for the reviewer to read, and the resume
        # path refuses to run a stage that is in review.
        # The gate rows carry the tree measured at the first gate record in this process, and
        # the bundle is checked against that same cached value, so on its own the check compares
        # a value with itself. Measure again here: a tree edited during a long run would
        # otherwise bundle evidence from another tree and pass.
        expected_tree = _run_tree()
        measured_now = selfbundle.source_tree(paths.ROOT)["tree_sha256"]
        if measured_now != expected_tree:
            raise RunRefused(
                f"{stage_key}: the tree changed during the run: the gates ran on {expected_tree} "
                f"and the tree now measures {measured_now}; a bundle whose evidence names another "
                "tree is refused")
        bundle = bundles.create_bundle(conn, stage, store, expected_tree_hash=expected_tree)
        _fault_point("bundle-created")
        written = bundles.write_bundle(conn, store, bundle["id"], outdir=outdir)
        stage = state.transition(conn, stage, "in_review", actor="orchestrator",
                                 reason="gates passed" if not failures else "inner repair budget spent")
        events.log_event(conn, "orchestrator", "bundle.written",
                         {"stage": stage_key, "bundle_hash": bundle["bundle_hash"], "path": written["path"]},
                         project_id=project["id"], stage_id=stage["id"])
        return {"stage": stage_key, "state": stage["state"], "bundle_id": bundle["id"],
                "bundle_hash": bundle["bundle_hash"], "bundle_path": written["path"],
                "tokens": written["tokens"], "text_ref": written["text_ref"],
                "inner_repairs_used": stage["inner_repairs_used"],
                "blocking_failures": [f["gate_def_id"] for f in failures],
                "checklist_gaps": checklist_gaps}
    raise RunRefused(f"{stage_key}: ended in {stage['state']}")


def new_version_for_artifact(conn: psycopg.Connection, store: ArtifactStore, *,
                             project_ref: str, logical_name: str, content: str,
                             actor: str = "operator") -> dict[str, Any]:
    """Create a new upstream version and invalidate what derived from the old one.

    This is the operator's change path for M1: a person edits an artifact, and the
    invalidation cascade marks downstream versions stale.
    """
    project = projects.require_project(conn, project_ref)
    artifact = artifacts.get_artifact(conn, project["id"], logical_name)
    if artifact is None:
        raise RunRefused(f"no artifact {logical_name!r} in project {project['name']}")
    latest = artifacts.latest_version(conn, artifact["id"])
    if latest is None:
        raise RunRefused(f"artifact {logical_name!r} has no version")
    version = artifacts.create_version(
        conn, store, project_id=project["id"], logical_name=logical_name,
        content=content, attempt_id=latest["produced_by_attempt_id"], status="submitted",
    )
    report = invalidation.propagate(conn, project_id=project["id"], artifact_id=artifact["id"],
                                    new_version_id=version["id"], actor=actor)
    return {"version_id": version["id"], "version_no": version["version_no"], **report}
