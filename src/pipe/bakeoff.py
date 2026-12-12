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

from . import paths

THRESHOLDS_PATH = "fixtures/bakeoff_thresholds.json"


class BakeoffRefused(RuntimeError):
    """The bake-off cannot produce the number it was asked for, and says which one and why."""


@dataclass(frozen=True)
class Thresholds:
    """The recorded pass-rate floors, highest tier first, with the record the decision lives in."""

    floors: tuple[tuple[str, float], ...]
    recorded_on: str
    record_path: str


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
                      recorded_on=str(data.get("recorded_on") or ""), record_path=record)


def label(pass_rate: float, thresholds: Thresholds) -> str:
    """The tier a measured pass rate earns, or a refusal when it earns none of them."""
    if not 0.0 <= pass_rate <= 1.0:
        raise BakeoffRefused(f"{pass_rate!r} is not a pass rate: it is between 0 and 1")
    for tier, floor in thresholds.floors:
        if pass_rate >= floor:
            return tier
    raise BakeoffRefused(
        f"a pass rate of {pass_rate:.3f} clears none of the recorded floors "
        f"({', '.join(f'{tier}>={floor:.2f}' for tier, floor in thresholds.floors)}), so this "
        "model earns no tier rather than the lowest one by default")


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
