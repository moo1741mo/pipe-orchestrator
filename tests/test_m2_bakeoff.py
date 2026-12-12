"""The bake-off's scoring and labelling, and the refusals that keep it honest.

What is proved here:

* a model is labelled only against recorded thresholds, and a missing or unattributed threshold file
  refuses rather than labelling by guess;
* a pass rate that clears no recorded floor earns no tier instead of the lowest one by default;
* a validator that cannot judge an output scores it as failing, not as passing, which is the planted
  negative for the scoring rule: the same call with a good output scores true, so the rule bites in
  both directions;
* a summary names the tasks that failed rather than only a rate.
"""
from __future__ import annotations

import json

import pytest

from pipe import bakeoff


def _thresholds(tmp_path, floors, record=True):
    root = tmp_path
    (root / "docs").mkdir(parents=True, exist_ok=True)
    if record:
        (root / "docs" / "thresholds.md").write_text("# thresholds\n", encoding="utf-8")
    target = root / "fixtures" / "bakeoff_thresholds.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({
        "floors": floors,
        "recorded_on": "2026-12-12",
        "record_path": "docs/thresholds.md" if record else "docs/absent.md",
    }), encoding="utf-8")
    return root


def test_a_recorded_threshold_file_labels_by_the_highest_floor_cleared(tmp_path) -> None:
    root = _thresholds(tmp_path, [["T1", 0.95], ["T2", 0.8], ["T3", 0.5]])
    loaded = bakeoff.load_thresholds(root)
    assert loaded.recorded_on == "2026-12-12"
    assert bakeoff.label(1.0, loaded) == "T1"
    assert bakeoff.label(0.95, loaded) == "T1"
    assert bakeoff.label(0.94, loaded) == "T2"
    assert bakeoff.label(0.5, loaded) == "T3"


def test_a_pass_rate_under_every_floor_earns_no_tier(tmp_path) -> None:
    root = _thresholds(tmp_path, [["T1", 0.95], ["T2", 0.8], ["T3", 0.5]])
    with pytest.raises(bakeoff.BakeoffRefused, match="earns no tier"):
        bakeoff.label(0.2, bakeoff.load_thresholds(root))


def test_a_missing_threshold_file_refuses_to_label(tmp_path) -> None:
    """The plan records no floors, so the bake-off must not supply them itself."""
    with pytest.raises(bakeoff.BakeoffRefused, match="no recorded tier thresholds"):
        bakeoff.load_thresholds(tmp_path)


def test_a_threshold_with_no_record_behind_it_is_refused(tmp_path) -> None:
    root = _thresholds(tmp_path, [["T1", 0.95]], record=False)
    with pytest.raises(bakeoff.BakeoffRefused, match="no decision behind it"):
        bakeoff.load_thresholds(root)


def test_an_output_the_validator_cannot_judge_scores_as_failing() -> None:
    """The planted negative: the same call scores true on a good output and false on a bad one."""
    good = {"summary": "a requirements document"}

    def validator(output):
        return isinstance(output, dict) and bool(output.get("summary"))

    assert bakeoff.score(good, validator) is True
    assert bakeoff.score({"summary": ""}, validator) is False
    assert bakeoff.score(None, validator) is False

    def explodes(output):
        raise ValueError("this validator cannot read that output")

    assert bakeoff.score(good, explodes) is False, (
        "a validator that raised was counted as a pass, which is how a broken task reads as done")


def test_the_summary_names_the_tasks_that_failed() -> None:
    summary = bakeoff.summarise([("requirements", True), ("design", False), ("qa", True)])
    assert summary["pass_rate"] == pytest.approx(2 / 3)
    assert summary["failed"] == ["design"]
    with pytest.raises(bakeoff.BakeoffRefused, match="no pass rate"):
        bakeoff.summarise([])
