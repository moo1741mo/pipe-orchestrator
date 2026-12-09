"""baseline_ok must be able to be true, and must be false when the baseline is broken.

The field was added so a reader could see the baseline instead of inferring it from a log line that
did not appear, and then it was written in a way that could only ever be false: the reader looked
for a line the harness never printed. A field that is always false is worse than no field, because
it asserts a falsehood about a baseline that passed.

This test exercises both halves against each other rather than against a shape: the harness's own
baseline() is run with its test runner and classifier faked, the line it prints is read back by the
battery's own reader, and the verdict is computed the way the shard record computes it.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


harness = _load("run_mutations_under_test", ROOT / "tests" / "mutation" / "run_mutations.py")
battery = _load("m1_battery_run_under_test", ROOT / "scripts" / "m1_battery_run.py")


def _recorded_ok(checks: list[dict]) -> bool:
    """The expression the shard record uses, kept in one place so this test cannot drift from it."""
    return bool(checks) and all(check.get("exit_code") == 0 and check.get("classify") == "survived"
                                for check in checks)


def _baseline_output(monkeypatch, capsys, tmp_path, exit_code: int, verdict: str) -> str:
    monkeypatch.setattr(harness, "run_tests", lambda env, tests, junit: exit_code)
    monkeypatch.setattr(harness, "classify", lambda junit: verdict)
    harness.baseline(tmp_path, {}, tmp_path)
    return capsys.readouterr().out


def test_a_passing_baseline_is_recorded_as_true(monkeypatch, capsys, tmp_path) -> None:
    output = _baseline_output(monkeypatch, capsys, tmp_path, 0, "survived")
    checks = battery._baseline_checks(output)
    assert len(checks) == len(set(harness.TARGETS.values())), (
        "every target set the harness checks must appear as a line, not just the last one")
    assert _recorded_ok(checks) is True, checks
    assert all(check["tests"] and isinstance(check["tests"], list) for check in checks), checks


def test_a_broken_baseline_is_recorded_as_false(monkeypatch, capsys, tmp_path) -> None:
    output = _baseline_output(monkeypatch, capsys, tmp_path, 1, "killed")
    checks = battery._baseline_checks(output)
    assert checks, "the failing baseline printed nothing to read"
    assert _recorded_ok(checks) is False, checks


def test_a_run_with_no_baseline_line_fails_closed() -> None:
    assert battery._baseline_checks("no structured line here") == []
    assert _recorded_ok([]) is False, "an absent baseline must never read as a passing one"


def test_the_targets_line_is_matched_on_the_module() -> None:
    log = ('{"targets": {"module": "state.py", "tests": ["tests/test_state_guards.py"]}}\n'
           '{"targets": {"module": "runner.py", "tests": ["tests/test_rounds.py"]}}\n')
    assert battery._targets(log, "runner.py") == ["tests/test_rounds.py"]
    assert battery._targets(log, "state.py") == ["tests/test_state_guards.py"]
    assert battery._targets(log, "invalidation.py") == [], (
        "a module with no line must get no kill set rather than another module's")
