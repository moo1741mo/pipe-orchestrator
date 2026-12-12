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


def test_a_measurement_round_trips_and_the_table_labels_it(conn, project, tmp_path) -> None:
    """The table is derived from measurements, and it refuses to exist without recorded floors."""
    from pipe import db

    model = db.q1(conn, "SELECT id, provider_id FROM model_registry ORDER BY id LIMIT 1")
    with pytest.raises(bakeoff.BakeoffRefused, match="no recorded tier thresholds"):
        bakeoff.table(conn, root=tmp_path)
    bakeoff.record(conn, provider_id=model["provider_id"], model_id=model["id"],
                   task="requirements", passed=True, tokens_in=100, tokens_out=40,
                   measured_on="2026-12-12")
    bakeoff.record(conn, provider_id=model["provider_id"], model_id=model["id"],
                   task="design", passed=False, tokens_in=80, tokens_out=20,
                   measured_on="2026-12-12")
    # Writing the same task again corrects the row rather than duplicating the measurement.
    bakeoff.record(conn, provider_id=model["provider_id"], model_id=model["id"],
                   task="design", passed=True, tokens_in=80, tokens_out=25,
                   measured_on="2026-12-12")
    rows = db.q(conn, "SELECT * FROM bakeoff_result WHERE model_id = %s", (model["id"],))
    assert len(rows) == 2, "a second measurement of the same task on the same day duplicated the row"

    root = tmp_path
    (root / "docs").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "thresholds.md").write_text("# floors\n", encoding="utf-8")
    (root / "fixtures").mkdir(parents=True, exist_ok=True)
    (root / "fixtures" / "bakeoff_thresholds.json").write_text(
        json.dumps({"floors": [["T1", 0.95], ["T2", 0.8], ["T3", 0.5]], "recorded_on": "2026-12-12",
                    "record_path": "docs/thresholds.md"}), encoding="utf-8")
    table = bakeoff.table(conn, measured_on="2026-12-12", root=root)
    assert len(table) == 1, table
    row = table[0]
    assert row["model_id"] == model["id"]
    assert row["tasks"] == 2 and row["pass_rate"] == 1.0, row
    assert row["tier"] == "T2" and row["provisional"] is True, (
        "two scored tasks is under the recorded minimum of 20, so a perfect rate cannot earn T1")
    assert "cannot earn T1" in " ".join(row["capped_by"]), row
    assert row["tokens_in"] == 180 and row["tokens_out"] == 65, row


def test_a_blocker_caps_the_label_and_the_reason_is_printed(tmp_path) -> None:
    """A rate cannot average a Blocker away, which is the whole point of the second input."""
    root = _thresholds(tmp_path, [["T1", 0.95], ["T2", 0.85], ["T3", 0.60]])
    loaded = bakeoff.load_thresholds(root)
    perfect = bakeoff.assess(1.0, loaded, scored_tasks=40)
    assert perfect["tier"] == "T1" and perfect["capped_by"] == [] and not perfect["provisional"]
    blocked = bakeoff.assess(1.0, loaded, blockers=1, scored_tasks=40)
    assert blocked["tier"] == "T3", blocked
    assert blocked["earned"] == "T1"
    assert "blocker" in blocked["capped_by"][0]
    repaired = bakeoff.assess(1.0, loaded, repair_rounds=1, scored_tasks=40)
    assert repaired["tier"] == "T2", repaired
    assert "repair round" in repaired["capped_by"][0]
    assert bakeoff.assess(0.61, loaded, blockers=1, scored_tasks=40)["tier"] == "T3"


def test_a_rate_is_never_rounded_up_to_a_floor(tmp_path) -> None:
    root = _thresholds(tmp_path, [["T1", 0.95], ["T2", 0.85], ["T3", 0.60]])
    loaded = bakeoff.load_thresholds(root)
    assert bakeoff.label(0.949, loaded, scored_tasks=40) == "T2"
    assert bakeoff.label(0.95, loaded, scored_tasks=40) == "T1"


def test_the_driver_runs_the_production_path_and_records_what_it_measured(conn, project) -> None:
    """The driver goes through the stage call, and a task that failed is recorded, not left out."""
    from pipe import db

    model = db.q1(conn, "SELECT id, provider_id FROM model_registry "
                        "WHERE provider_id = 'local-stub' ORDER BY id LIMIT 1")
    assert model is not None, "no stub model to drive"
    db.x(conn, "UPDATE stage_model_pin SET primary_model_id = %s "
               "WHERE stage_key = 'requirements' AND role = 'author'", (model["id"],))
    calls: list[dict] = []

    def fake_run(conn, *, attempt, stage_key, role, project, prompt_text, max_output_tokens=1024):
        calls.append({"stage": stage_key, "model": attempt["model_id"]})
        return {"output": {"files": [{"path": "a.md", "content": "x"}], "checklist": []},
                "tokens_in": 120, "tokens_out": 40}

    results = bakeoff.drive(conn, project=project, provider_id=model["provider_id"],
                            models=[model["id"]], tasks=["requirements"], prompt_text="ROLE\n",
                            measured_on="2026-12-01", run_stage=fake_run)
    assert [call["stage"] for call in calls] == ["requirements"], calls
    assert results[0]["passed"] is True and results[0]["tokens_in"] == 120
    row = db.q1(conn, "SELECT * FROM bakeoff_result WHERE model_id = %s "
                      "AND measured_on = '2026-12-01'", (model["id"],))
    assert row["passed"] is True and row["tokens_in"] == 120 and row["tokens_out"] == 40
    assert row["attempt_id"] is not None, "the measurement names the attempt that produced it"

    bakeoff.drive(conn, project=project, provider_id=model["provider_id"], models=[model["id"]],
                  tasks=["requirements"], prompt_text="ROLE\n", measured_on="2026-12-02",
                  validator=lambda output: False, run_stage=fake_run)
    failed = db.q1(conn, "SELECT * FROM bakeoff_result WHERE model_id = %s "
                         "AND measured_on = '2026-12-02'", (model["id"],))
    assert failed["passed"] is False

    def refusing(conn, **kwargs):
        raise RuntimeError("no capacity until the window resets")

    with pytest.raises(bakeoff.BakeoffRefused, match="without an answer") as stopped:
        bakeoff.drive(conn, project=project, provider_id=model["provider_id"],
                      models=[model["id"]], tasks=["requirements"], prompt_text="ROLE\n",
                      measured_on="2026-12-03", run_stage=refusing)
    assert "no capacity until the window resets" in str(stopped.value)
    assert db.q(conn, "SELECT * FROM bakeoff_result WHERE model_id = %s "
                      "AND measured_on = '2026-12-03'", (model["id"],)) == [], (
        "a call that never happened must not be recorded as a failed task")
    # A stop on the second task must not throw away the first task's measurement.
    def refuses_the_second(conn, *, stage_key, **kwargs):
        if stage_key == "design":
            raise RuntimeError("the window closed")
        return {"output": {"files": [{"path": "a.md", "content": "x"}], "checklist": []},
                "tokens_in": 10, "tokens_out": 5}

    with pytest.raises(bakeoff.BakeoffRefused) as stopped_late:
        bakeoff.drive(conn, project=project, provider_id=model["provider_id"],
                      models=[model["id"]], tasks=["requirements", "design"],
                      prompt_text="ROLE\n", measured_on="2026-12-04",
                      run_stage=refuses_the_second)
    kept = getattr(stopped_late.value, "results", None)
    assert kept is not None and [r["task"] for r in kept] == ["requirements"], kept


def test_a_measurement_dated_in_the_future_is_refused(conn, project) -> None:
    """A row dated ahead of today reads as a fabricated record, so it is refused."""
    from pipe import db

    model = db.q1(conn, "SELECT id, provider_id FROM model_registry "
                        "WHERE provider_id = 'local-stub' ORDER BY id LIMIT 1")
    with pytest.raises(bakeoff.BakeoffRefused, match="in the future"):
        bakeoff.record(conn, provider_id=model["provider_id"], model_id=model["id"],
                       task="requirements", passed=True, tokens_in=1, tokens_out=1,
                       measured_on="2999-01-01")
    assert db.q(conn, "SELECT * FROM bakeoff_result WHERE model_id = %s", (model["id"],)) == []


def test_two_runs_that_disagree_are_printed_as_disagreeing_not_averaged(conn, project, tmp_path):
    """A rate that averages one pass and one fail hides the disagreement that decides the pin."""
    from pipe import db

    model = db.q1(conn, "SELECT id, provider_id FROM model_registry "
                        "WHERE provider_id = 'local-stub' ORDER BY id LIMIT 1")
    for task, outcomes in (("design", [True, False]), ("backend", [True, True])):
        for index, passed in enumerate(outcomes, start=1):
            bakeoff.record(conn, provider_id=model["provider_id"], model_id=model["id"],
                           task=task, passed=passed, tokens_in=10, tokens_out=5,
                           measured_on="2026-12-01", run_index=index)
    row = bakeoff.table(conn, measured_on="2026-12-01", root=_thresholds_root(tmp_path))[0]
    assert row["tasks"] == 2 and row["runs"] == 2, row
    assert row["outcomes"] == {"backend": ["pass", "pass"], "design": ["pass", "fail"]}, row
    assert row["disagreements"] == ["design"], row
    assert row["pass_rate"] == 0.75


def test_a_disagreement_stops_a_model_earning_the_top_tier_on_its_rate_alone(conn, project,
                                                                            tmp_path):
    """39 of 40 clears the T1 floor of 0.95, but a task that answered differently on the second
    run is not a stable model, so the label stops at T2 and says which task it was."""
    from pipe import db

    model = db.q1(conn, "SELECT id, provider_id FROM model_registry "
                        "WHERE provider_id = 'local-stub' ORDER BY id LIMIT 1")
    tasks = [f"task-{index:02d}" for index in range(20)]
    for task in tasks:
        for index in (1, 2):
            bakeoff.record(conn, provider_id=model["provider_id"], model_id=model["id"],
                           task=task, passed=not (task == "task-07" and index == 2),
                           tokens_in=10, tokens_out=5, measured_on="2026-12-01",
                           run_index=index)
    row = bakeoff.table(conn, measured_on="2026-12-01", root=_thresholds_root(tmp_path))[0]
    assert row["pass_rate"] == 0.975 and row["disagreements"] == ["task-07"], row
    assert row["tier"] == "T2", row
    assert any("different result on a second run" in reason for reason in row["capped_by"]), row


def _thresholds_root(root):
    (root / "docs").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "thresholds.md").write_text("# floors\n", encoding="utf-8")
    (root / "fixtures").mkdir(parents=True, exist_ok=True)
    (root / "fixtures" / "bakeoff_thresholds.json").write_text(
        json.dumps({"floors": [["T1", 0.95], ["T2", 0.85], ["T3", 0.60]],
                    "recorded_on": "2026-12-01", "record_path": "docs/thresholds.md",
                    "minimum_tasks": 1}), encoding="utf-8")
    return root


def test_the_driver_waits_for_the_minute_window_instead_of_being_refused(conn, project):
    """The window is full, so the driver waits until the reset rather than asking and being refused:
    a refusal discovered that way ends up recorded as the model's failure."""
    from datetime import datetime, timedelta, timezone

    from pipe import db

    model = db.q1(conn, "SELECT id, provider_id FROM model_registry "
                        "WHERE provider_id = 'local-stub' ORDER BY id LIMIT 1")
    reset = datetime(2026, 12, 1, 12, 0, 30, tzinfo=timezone.utc)
    db.x(conn, """INSERT INTO quota_state (provider_id, model_id, window_kind, used, reserved,
                                           "limit", resets_at)
                  VALUES (%s, %s, 'minute', 8000, 0, 8000, %s)""",
         (model["provider_id"], model["id"], reset))
    waits: list[float] = []
    waited = bakeoff.pace(conn, model["provider_id"], model["id"],
                          now=lambda: reset - timedelta(seconds=30), sleep=waits.append)
    assert waited == 30.0 and len(waits) == 1, (waited, waits)
    assert waits[0] == 30.5, waits


def test_the_driver_does_not_wait_when_the_window_has_room(conn, project):
    from datetime import datetime, timedelta, timezone

    from pipe import db

    model = db.q1(conn, "SELECT id, provider_id FROM model_registry "
                        "WHERE provider_id = 'local-stub' ORDER BY id LIMIT 1")
    reset = datetime(2026, 12, 1, 12, 0, 30, tzinfo=timezone.utc)
    db.x(conn, """INSERT INTO quota_state (provider_id, model_id, window_kind, used, reserved,
                                           "limit", resets_at)
                  VALUES (%s, %s, 'minute', 100, 0, 8000, %s)""",
         (model["provider_id"], model["id"], reset))
    waits: list[float] = []
    waited = bakeoff.pace(conn, model["provider_id"], model["id"],
                          now=lambda: reset - timedelta(seconds=30), sleep=waits.append)
    assert waited == 0.0 and waits == [], (waited, waits)


def test_a_window_with_no_recorded_ceiling_does_not_stop_the_driver(conn, project):
    """A provider whose limit is not recorded in quota_state has nothing to wait for; the
    reservation is what refuses a call that does not fit, and the driver must not crash on NULL."""
    from pipe import db

    model = db.q1(conn, "SELECT id, provider_id FROM model_registry "
                        "WHERE provider_id = 'local-stub' ORDER BY id LIMIT 1")
    db.x(conn, """INSERT INTO quota_state (provider_id, model_id, window_kind, used, reserved,
                                           "limit", resets_at)
                  VALUES (%s, %s, 'day', 0, 0, NULL, NULL)""",
         (model["provider_id"], model["id"]))
    assert bakeoff.pace(conn, model["provider_id"], model["id"],
                        sleep=lambda seconds: pytest.fail(f"waited {seconds}s for no reason")) == 0.0


def test_a_lookalike_data_class_is_not_allowed_by_substring() -> None:
    """`public` is not allowed by an allow-list whose only entry is `public_sector`.

    The stored value arrives as the enum array's text form, so the check has to be membership. The
    enum is closed today, which is why this never bit: it is the shape of the check that is fixed,
    so adding a class later cannot widen the boundary silently.
    """
    from pipe import policy

    assert policy.class_allowed("{public_sector}", "public") is False
    assert policy.class_allowed(["public_sector"], "public") is False
    assert policy.class_allowed("{synthetic,public}", "public") is True
    assert policy.class_allowed(["synthetic", "public"], "public") is True
    assert policy.class_allowed(None, "public") is False
