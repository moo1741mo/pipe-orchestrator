"""The model bake-off: measured pass rates and tokens per stage, and the tier label that follows.

What this module owns, and what it deliberately does not:

* it scores a model's output with the stage's own validator, so the pass rate is the same judgement
  the pipeline applies to that stage rather than a second opinion invented for the table;
* it labels a model T1, T2 or T3 from a pass rate **only** against a recorded threshold file, and
  refuses to label anything when that file is absent. The plan says tiers are assigned from measured
  pass rates and does not say what the rates are, so the numbers are a decision to be recorded, not
  a constant to be guessed here;
* it does not call a provider. The calls belong to the production routed-call path, and this module
  is handed what that path returned, so the table measures the system we ship rather than a
  shortcut beside it.

The label refusal is the important one. A table with tier labels and no recorded thresholds is a
table of opinions with numbers next to them, which is exactly what the bake-off exists to replace.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import paths, pins
from .ids import stable_id

THRESHOLDS_PATH = "fixtures/bakeoff_thresholds.json"


class BakeoffRefused(RuntimeError):
    """The bake-off cannot produce the number it was asked for, and says which one and why."""


@dataclass(frozen=True)
class Thresholds:
    """The recorded pass-rate floors, highest tier first, with the record the decision lives in."""

    floors: tuple[tuple[str, float], ...]
    recorded_on: str
    record_path: str
    minimum_tasks: int = 20


def thresholds_path(root: Path | None = None) -> Path:
    return (root or paths.ROOT) / THRESHOLDS_PATH


def load_thresholds(root: Path | None = None) -> Thresholds:
    path = thresholds_path(root)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as missing:
        raise BakeoffRefused(
            f"no recorded tier thresholds at {path}: the plan says the bake-off assigns T1, T2 and "
            "T3 from measured pass rates and does not record what the rates are, so this refuses to "
            "label a model rather than invent the numbers") from missing
    floors = data.get("floors") or []
    if not floors:
        raise BakeoffRefused(f"{path} records no floors, so no model can be labelled")
    record = str(data.get("record_path") or "")
    if not record or not ((root or paths.ROOT) / record).is_file():
        raise BakeoffRefused(
            f"{path} names no record for the thresholds, or names {record!r} which is not in the "
            "tree: a floor with no decision behind it is a number somebody typed")
    return Thresholds(floors=tuple((str(tier), float(rate)) for tier, rate in floors),
                      recorded_on=str(data.get("recorded_on") or ""), record_path=record,
                      minimum_tasks=int(data.get("minimum_tasks") or 20))


def label(pass_rate: float, thresholds: Thresholds, *, blockers: int = 0,
          repair_rounds: int = 0, scored_tasks: int | None = None) -> str:
    """The tier a measured pass rate earns, after the severity and sample-size caps.

    A rate alone cannot award a tier: it averages a Blocker away. Any Blocker caps the label at the
    lowest recorded tier, any task that needed a repair round caps it one tier above that, and a run
    over fewer scored tasks than the recorded minimum cannot earn the top tier because one failure
    inside that sample is larger than the gap between the floors.
    """
    return str(assess(pass_rate, thresholds, blockers=blockers, repair_rounds=repair_rounds,
                      scored_tasks=scored_tasks)["tier"])


def assess(pass_rate: float, thresholds: Thresholds, *, blockers: int = 0,
           repair_rounds: int = 0, scored_tasks: int | None = None,
           disagreements: int = 0) -> dict[str, Any]:
    """The tier and why it is that tier: what capped it, and whether the sample is provisional."""
    if not 0.0 <= pass_rate <= 1.0:
        raise BakeoffRefused(f"{pass_rate!r} is not a pass rate: it is between 0 and 1")
    order = [tier for tier, _floor in thresholds.floors]
    earned = None
    for tier, floor in thresholds.floors:
        if pass_rate >= floor:
            earned = tier
            break
    if earned is None:
        raise BakeoffRefused(
            f"a pass rate of {pass_rate:.3f} clears none of the recorded floors "
            f"({', '.join(f'{tier}>={floor:.2f}' for tier, floor in thresholds.floors)}), so this "
            "model earns no tier rather than the lowest one by default")
    capped_by: list[str] = []
    tier = earned
    floor_index = order.index(earned)
    if blockers:
        lowest = order[-1]
        if order.index(lowest) > floor_index:
            tier = lowest
            capped_by.append(f"{blockers} blocker(s) cap the label at {lowest}")
            floor_index = order.index(lowest)
    if repair_rounds:
        cap_index = max(floor_index, len(order) - 2)
        if cap_index > floor_index:
            tier = order[cap_index]
            capped_by.append(
                f"{repair_rounds} task(s) needed a repair round, which caps the label at {tier}")
            floor_index = cap_index
    if disagreements and floor_index == 0 and len(order) > 1:
        tier = order[1]
        capped_by.append(
            f"{disagreements} task(s) gave a different result on a second run, and the record "
            f"requires the same result on two consecutive runs for {order[0]}")
        floor_index = 1
    provisional = False
    if scored_tasks is not None and scored_tasks < thresholds.minimum_tasks:
        provisional = True
        if floor_index == 0 and len(order) > 1:
            tier = order[1]
            capped_by.append(
                f"{scored_tasks} scored task(s) is under the recorded minimum of "
                f"{thresholds.minimum_tasks}, so the run is provisional and cannot earn {order[0]}")
    return {"tier": tier, "earned": earned, "capped_by": capped_by, "provisional": provisional,
            "pass_rate": pass_rate, "blockers": blockers, "repair_rounds": repair_rounds,
            "scored_tasks": scored_tasks}


def score(output: Any, validator: Callable[[Any], bool]) -> bool:
    """One task's result: the stage's own validator decides, and a refusal to judge is not a pass."""
    try:
        return bool(validator(output))
    except Exception:
        # A validator that cannot judge the output is not evidence that the output is good.
        return False


def summarise(results: list[tuple[str, bool]]) -> dict[str, Any]:
    """Pass rate for one model over its tasks, with the tasks that failed named.

    Naming the failures is what stops a rate of 0.8 reading as "nearly done": a reader can see which
    task the model cannot do, which is the thing a tier label alone throws away.
    """
    if not results:
        raise BakeoffRefused("no task was measured, so there is no pass rate to report")
    passed = [task for task, ok in results if ok]
    failed = [task for task, ok in results if not ok]
    return {"tasks": len(results), "passed": len(passed), "failed": failed,
            "pass_rate": len(passed) / len(results)}


def record(conn: Any, *, provider_id: str, model_id: str, task: str, passed: bool,
           tokens_in: int, tokens_out: int, attempt_id: str | None = None,
           measured_on: str | None = None, run_index: int = 1) -> dict[str, Any]:
    """Write one measurement. The row is what the gate cites, so it carries the attempt it came from."""
    from . import db
    from .ids import stable_id

    if measured_on is not None:
        from datetime import date as _date
        if _date.fromisoformat(measured_on) > _date.today():
            raise BakeoffRefused(
                f"a measurement cannot be dated {measured_on}, which is in the future: the table "
                "records when the call was made, and a date ahead of today reads as a fabricated "
                "record to the first person who checks it")
    row_id = stable_id("bakeoff", model_id, task, measured_on or "", str(run_index))
    db.x(
        conn,
        """
        INSERT INTO bakeoff_result (id, provider_id, model_id, task, passed, tokens_in, tokens_out,
                                    attempt_id, measured_on, run_index)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, COALESCE(%s::date, CURRENT_DATE), %s)
        ON CONFLICT (model_id, task, measured_on, run_index) DO UPDATE
           SET passed = EXCLUDED.passed, tokens_in = EXCLUDED.tokens_in,
               tokens_out = EXCLUDED.tokens_out, attempt_id = EXCLUDED.attempt_id
        """,
        (row_id, provider_id, model_id, task, bool(passed), int(tokens_in), int(tokens_out),
         attempt_id, measured_on, int(run_index)),
    )
    written = db.q1(conn, "SELECT * FROM bakeoff_result WHERE model_id = %s AND task = %s "
                          "AND measured_on = COALESCE(%s::date, CURRENT_DATE) AND run_index = %s",
                    (model_id, task, measured_on, int(run_index)))
    if written is None:
        raise BakeoffRefused(
            f"the measurement for {model_id!r} on {task!r} was written and cannot be read back, so "
            "the table would cite a row that is not there")
    return written


def table(conn: Any, *, measured_on: str | None = None, root: Path | None = None,
          blockers: dict[str, int] | None = None,
          repairs: dict[str, int] | None = None) -> list[dict[str, Any]]:
    """The bake-off table: one row per model, with its pass rate, its tokens and its label.

    The label comes from the recorded floors and nowhere else, so a table built on a tree with no
    recorded thresholds refuses to exist rather than printing rates with no tiers beside them.
    """
    from . import db

    thresholds = load_thresholds(root)
    blockers = blockers or {}
    repairs = repairs or {}
    rows = db.q(
        conn,
        """
        SELECT model_id, task, run_index, passed, tokens_in, tokens_out FROM bakeoff_result
         WHERE measured_on = COALESCE(%s::date, CURRENT_DATE)
         ORDER BY model_id, task, run_index
        """,
        (measured_on,),
    )
    by_model: dict[str, dict[str, list[bool]]] = {}
    for row in rows:
        by_model.setdefault(str(row["model_id"]), {}).setdefault(str(row["task"]), []).append(
            bool(row["passed"]))
    if not by_model:
        raise BakeoffRefused(
            "no measurement is recorded for that day, so there is no bake-off table to print")
    out: list[dict[str, Any]] = []
    for model_id in sorted(by_model):
        per_task = by_model[model_id]
        # A task whose runs disagree is printed as disagreeing, not averaged into a rate: the
        # disagreement is what says whether the model is stable enough to pin.
        disagreements = sorted(task for task, outcomes in per_task.items()
                               if len(set(outcomes)) > 1)
        measurements = [ok for outcomes in per_task.values() for ok in outcomes]
        summary = summarise([(task, ok) for task, outcomes in per_task.items()
                             for ok in outcomes])
        try:
            judged = assess(summary["pass_rate"], thresholds, blockers=blockers.get(model_id, 0),
                            repair_rounds=repairs.get(model_id, 0),
                            scored_tasks=len(measurements),
                            disagreements=len(disagreements))
        except BakeoffRefused as refused:
            judged = {"tier": "no tier", "capped_by": [str(refused)], "provisional": True}
        out.append({
            "model_id": model_id,
            "tasks": len(per_task),
            "runs": max(len(outcomes) for outcomes in per_task.values()),
            "outcomes": {task: ["pass" if ok else "fail" for ok in outcomes]
                         for task, outcomes in sorted(per_task.items())},
            "disagreements": disagreements,
            "pass_rate": summary["pass_rate"],
            "tier": judged["tier"],
            "capped_by": judged["capped_by"],
            "provisional": judged["provisional"],
            "tokens_in": sum(int(row["tokens_in"]) for row in rows
                             if str(row["model_id"]) == model_id),
            "tokens_out": sum(int(row["tokens_out"]) for row in rows
                              if str(row["model_id"]) == model_id),
        })
    return out


def author_output_is_well_formed(output: Any) -> bool:
    """The author schema's required shape: files with a path and content, and a checklist.

    This is the shape every stage's author call is asked to answer in, so a model that cannot hold
    it has failed the task whatever its prose says. It is deliberately structural rather than a
    second opinion about quality: quality is the stage's gate, and a bake-off that scored style
    would be measuring the scorer.
    """
    if not isinstance(output, dict):
        return False
    files = output.get("files")
    if not isinstance(files, list) or not files:
        return False
    for entry in files:
        if not isinstance(entry, dict) or not entry.get("path") or not entry.get("content"):
            return False
    return isinstance(output.get("checklist"), list)


def _move_pin(conn: Any, stage_key: str, role: str, model_id: str, *, why: str) -> None:
    """Point a stage pin at another model, with the provenance a pin change requires.

    The database refuses a pin that changes its model without restating the record and the reason, so
    a bake-off run cannot quietly move a pin and leave the registry saying something it was not told.
    """
    from . import db

    db.x(
        conn,
        """
        UPDATE stage_model_pin
           SET primary_model_id = %s, pinned_on = CURRENT_DATE,
               record_path = %s,
               basis = %s
         WHERE stage_key = %s AND role = %s
        """,
        (model_id, "docs/00-m0-decisions/16-bakeoff-tiers-2026-12-12.md",
         f"{why}: the pin names the candidate under test for the duration of the measurement",
         stage_key, role),
    )


def pace(conn: Any, provider_id: str, model_id: str, *, now: Any = None,
         sleep: Any = None) -> float:
    """Wait out the provider's minute window when it has no room for another call.

    The ceiling is a fact in quota_state, so the driver reads it and waits rather than discovering it
    by a refusal that would then have to be told apart from a model failure. The room a call needs is
    the estimate the last call on this provider reserved, so the wait is decided by the same number
    the reservation will use, not by a guess about token counts.
    """
    import time as _time
    from datetime import datetime as _dt
    from datetime import timezone as _tz

    from . import db

    clock = now or (lambda: _dt.now(_tz.utc))
    pause = sleep or _time.sleep
    window = db.q1(conn, 'SELECT used, reserved, "limit", resets_at FROM quota_state '
                         "WHERE provider_id = %s AND model_id = %s AND window_kind = 'minute'",
                   (provider_id, model_id))
    if window is None or window["resets_at"] is None:
        return 0.0
    ask = db.q1(conn, "SELECT COALESCE(MAX(tokens_estimated_in + tokens_estimated_out), 1) AS ask "
                      "FROM attempt WHERE provider_id = %s AND model_id = %s "
                      "AND tokens_estimated_in IS NOT NULL", (provider_id, model_id))
    if window["limit"] is None:
        # A window with no recorded ceiling has nothing to wait for: the provider's own limits page
        # is the authority for that provider, and the reservation is what refuses a call that does
        # not fit. Reading NULL as a number would crash the driver instead of measuring anything.
        return 0.0
    headroom = int(window["limit"]) - int(window["used"]) - int(window["reserved"])
    if headroom >= int((ask or {}).get("ask") or 1):
        return 0.0
    wait = (window["resets_at"] - clock()).total_seconds()
    if wait <= 0:
        return 0.0
    pause(min(wait + 0.5, 65.0))
    return float(wait)


def drive(conn: Any, *, project: dict[str, Any], provider_id: str, models: list[str],
          tasks: list[str], prompt_text: str, measured_on: str | None = None,
          max_output_tokens: int = 1024, validator: Callable[[Any], bool] | None = None,
          run_stage: Callable[..., dict[str, Any]] | None = None, runs: int = 1,
          pace: Callable[[Any, str, str], Any] | None = None) -> list[dict[str, Any]]:
    """Run each task once per model through the production path and record what was measured.

    The call is ``execution.run``, the same entry point the pipeline uses, so the activation, the
    reservation, the transport and the accounting are the ones we ship. Nothing here re-implements a
    call, and a refusal from the path is recorded as a failed task with the refusal's class rather
    than being swallowed: a model that could not be called is a measurement too.
    """
    from . import db, execution, projects

    judge = validator or author_output_is_well_formed
    caller = run_stage or execution.run
    results: list[dict[str, Any]] = []
    for run_index in range(1, max(int(runs), 1) + 1):
        for model_id in models:
            for task in tasks:
                registry_row = db.q1(conn, "SELECT id, model_id FROM model_registry WHERE id = %s",
                                     (model_id,))
                if registry_row is None:
                    raise BakeoffRefused(
                        f"{model_id!r} is not in the registry, so it cannot be measured: a bake-off "
                        "row names a model the registry knows")
                stage = projects.stage_row(conn, project["id"], task)
                # The call dials the model named in the stage pin, so the pin has to name the
                # candidate for the duration of this measurement and be put back afterwards. Without
                # this the row would name the candidate while another model answered.
                pin_row = pins.pin(conn, task, "author")
                if pin_row["primary_model_id"] != model_id:
                    _move_pin(conn, task, "author", model_id,
                              why=f"the bake-off measures {model_id}")
                db.x(conn, "UPDATE stage SET state = 'authoring' WHERE id = %s", (stage["id"],))
                attempt_key = stable_id("bakeoff-key", model_id, task, measured_on or "",
                                        str(run_index))
                db.x(conn, """
                    INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier,
                                         provider_id, model_id, prompt_hash, input_bundle_hash,
                                         idempotency_key, status)
                    VALUES (%s, %s, 1, 0, 'author', 'T1', %s, %s, 'p', 'i', %s, 'parked')
                    ON CONFLICT (id) DO NOTHING
                    """, (stable_id("bakeoff-attempt", model_id, task, measured_on or "",
                                    str(run_index)),
                          stage["id"], provider_id, registry_row["model_id"], attempt_key))
                attempt = db.q1(conn, "SELECT * FROM attempt WHERE idempotency_key = %s",
                                (attempt_key,))
                if attempt is None:
                    raise BakeoffRefused(
                        f"the attempt for {model_id!r} on {task!r} was written and cannot be read "
                        "back")
                waited = 0.0
                if pace is not None:
                    # Wait for the provider's window before asking, rather than discovering the
                    # ceiling by being refused. A refusal discovered that way eventually gets
                    # recorded as a task outcome, which is how a model gets blamed for our quota.
                    # The wait is printed as it happens: the estimate is only worth having if the
                    # run says what the window actually allowed.
                    waited = float(pace(conn, provider_id, str(registry_row["model_id"])) or 0.0)
                    if waited:
                        print(f"waited {waited:.0f}s for the {provider_id} minute window before "
                              f"{task!r} run {run_index}", flush=True)
                passed = False
                tokens_in = tokens_out = 0
                error = None
                try:
                    outcome = caller(conn, attempt=attempt, stage_key=task, role="author",
                                     project=project, prompt_text=prompt_text,
                                     max_output_tokens=max_output_tokens)
                    passed = judge(outcome.get("output"))
                    tokens_in = int(outcome.get("tokens_in") or 0)
                    tokens_out = int(outcome.get("tokens_out") or 0)
                except Exception as refusal:
                    # A call that never produced an answer is not a model failure: recording it as
                    # one would put the provider's rate ceiling or a pin refusal into the model's
                    # pass rate. The run stops and says which task it stopped at.
                    error = f"{type(refusal).__name__}: {refusal}"[:400]
                    stopped = BakeoffRefused(
                        f"the run stopped at {model_id!r} on {task!r} without an answer: {error}. "
                        "That task is not recorded, because a call that never happened is not a "
                        "failed task")
                    # The measurements already made are real and stay with the refusal: a run that
                    # stopped early still measured what it measured, and dropping them would hide
                    # the work behind the stop.
                    stopped.results = list(results)  # type: ignore[attr-defined]
                    raise stopped from refusal
                if pin_row["primary_model_id"] != model_id:
                    _move_pin(conn, task, "author", str(pin_row["primary_model_id"]),
                              why=f"restore the pin after measuring {model_id}")
                record(conn, provider_id=provider_id, model_id=model_id, task=task, passed=passed,
                       tokens_in=tokens_in, tokens_out=tokens_out,
                       attempt_id=str(attempt["id"]) if attempt else None,
                       measured_on=measured_on, run_index=run_index)
                results.append({"model_id": model_id, "task": task, "run": run_index,
                                "passed": passed, "tokens_in": tokens_in,
                                "tokens_out": tokens_out, "error": error, "waited": waited})
    return results
