"""baseline_ok must be able to be true, and must be false when the baseline is broken.

The field was added so a reader could see the baseline instead of inferring it from a log line that
did not appear, and then it was written in a way that could only ever be false: the reader looked
for a line the harness never printed. A field that is always false is worse than no field, because
it asserts a falsehood about a baseline that passed.

This test exercises both halves against each other rather than against a shape: the harness's own
baseline() is run with its test runner and classifier faked, the line it prints is read back by the
battery's own reader, and the verdict is computed by the battery's own rule. The rule is not copied
here, it is ``battery._baseline_ok``, so the record and this test cannot drift apart.

All-pass and all-fail agree under every way of combining the checks, so neither can catch a
conjunction that became a disjunction. The mixed cases are the ones that can: one broken target set
among passing ones, and one check whose exit code is clean while its verdict is not.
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

SETS = sorted(set(harness.TARGETS.values()))


def _baseline_run(monkeypatch, capsys, tmp_path, codes: list[int], verdicts: list[str]):
    """Run baseline() with its runner and classifier faked, one answer per target set.

    Returns the printed log and baseline()'s own return value, so a test can hold the printed
    verdict and the returned one against each other instead of trusting either one alone.
    """
    pending_codes = list(codes)
    pending_verdicts = list(verdicts)
    monkeypatch.setattr(harness, "run_tests", lambda env, tests, junit: pending_codes.pop(0))
    monkeypatch.setattr(harness, "classify", lambda junit: pending_verdicts.pop(0))
    broken = harness.baseline(tmp_path, {}, tmp_path)
    return capsys.readouterr().out, broken


def test_a_passing_baseline_is_recorded_as_true(monkeypatch, capsys, tmp_path) -> None:
    output, broken = _baseline_run(monkeypatch, capsys, tmp_path,
                                   [0] * len(SETS), ["survived"] * len(SETS))
    checks = battery._baseline_checks(output)
    assert len(checks) == len(SETS), (
        "every target set the harness checks must appear as a line, not just the last one")
    assert battery._baseline_ok(checks) is True, checks
    assert broken == [], f"baseline() returned a broken set on a clean run: {broken}"
    assert all(check["tests"] and isinstance(check["tests"], list) for check in checks), checks


def test_a_broken_baseline_is_recorded_as_false(monkeypatch, capsys, tmp_path) -> None:
    output, broken = _baseline_run(monkeypatch, capsys, tmp_path,
                                   [1] * len(SETS), ["killed"] * len(SETS))
    checks = battery._baseline_checks(output)
    assert checks, "the failing baseline printed nothing to read"
    assert battery._baseline_ok(checks) is False, checks
    assert broken, "baseline() must name the sets that failed, not only refuse to continue"


def test_one_broken_target_set_among_passing_ones_is_recorded_as_false(
        monkeypatch, capsys, tmp_path) -> None:
    """The case that separates a conjunction from a disjunction: 0, 1, 0, 0 is not a pass."""
    codes = [0] * len(SETS)
    codes[1] = 1
    verdicts = ["survived"] * len(SETS)
    verdicts[1] = "killed"
    output, broken = _baseline_run(monkeypatch, capsys, tmp_path, codes, verdicts)
    checks = battery._baseline_checks(output)
    assert len(checks) == len(SETS), checks
    assert [check["exit_code"] for check in checks] == codes, checks
    assert battery._baseline_ok(checks) is False, (
        "one broken target set among passing ones must not read as a passing baseline")
    assert broken == [", ".join(SETS[1])], broken


def test_a_clean_exit_with_a_bad_verdict_is_recorded_as_false(monkeypatch, capsys, tmp_path) -> None:
    """The other half of the conjunction: an exit code alone is not the verdict."""
    verdicts = ["survived"] * len(SETS)
    verdicts[2] = "invalid"
    output, broken = _baseline_run(monkeypatch, capsys, tmp_path, [0] * len(SETS), verdicts)
    checks = battery._baseline_checks(output)
    assert [check["classify"] for check in checks] == verdicts, checks
    assert battery._baseline_ok(checks) is False, checks
    assert broken == [", ".join(SETS[2])], broken


def test_a_run_with_no_baseline_line_fails_closed() -> None:
    assert battery._baseline_checks("no structured line here") == []
    assert battery._baseline_ok([]) is False, "an absent baseline must never read as a passing one"


def test_the_targets_line_is_matched_on_the_module() -> None:
    log = ('{"targets": {"module": "state.py", "tests": ["tests/test_state_guards.py"]}}\n'
           '{"targets": {"module": "runner.py", "tests": ["tests/test_rounds.py"]}}\n')
    assert battery._targets(log, "runner.py") == ["tests/test_rounds.py"]
    assert battery._targets(log, "state.py") == ["tests/test_state_guards.py"]
    assert battery._targets(log, "invalidation.py") == [], (
        "a module with no line must get no kill set rather than another module's")
