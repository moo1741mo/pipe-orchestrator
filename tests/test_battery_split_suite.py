"""The split suite: two measured commands, each keeping its own exit code and duration.

One command carrying the JUnit report and coverage together outlasts the shell limit a run is
executed under, and a run killed part way leaves no usable record at all. Split mode runs the same
suite twice instead, once per report, and this file holds it to that: both commands recorded, both
exit codes kept, the same selection, and no file taken from a command that did not produce it.
"""
from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:  # pragma: no cover - the file is in this tree
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


battery = _load("m1_battery_run", ROOT / "scripts" / "m1_battery_run.py")


def fake_pytest(written: list[str], fail_on: str | None = None):
    """Stand in for the suite: write the files the command asked for, record the command."""

    def run(command, cwd=None, capture_output=True, text=True, check=False):
        written.append(" ".join(command))
        for argument in command:
            if argument.startswith("--junitxml="):
                Path(argument.split("=", 1)[1]).write_text("<testsuites/>", encoding="utf-8")
            if argument.startswith("--cov-report=xml:"):
                Path(argument.split(":", 1)[1]).write_text("<coverage/>", encoding="utf-8")
            if argument.startswith("--cov-report=json:"):
                Path(argument.split(":", 1)[1]).write_text("{}", encoding="utf-8")
        red = bool(fail_on) and fail_on in " ".join(command)
        return subprocess.CompletedProcess(command, 1 if red else 0,
                                           "1 failed" if red else "1 passed", "")

    return run


@pytest.fixture()
def run_dir(tmp_path: Path) -> Path:
    made = tmp_path / "run"
    made.mkdir()
    return made


def test_the_split_suite_records_both_commands_and_which_file_each_produced(
        run_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    written: list[str] = []
    monkeypatch.setattr(battery.subprocess, "run", fake_pytest(written))

    record = battery.run_pytest(run_dir, split=True)

    assert record["split"] is True
    assert len(record["commands"]) == 2
    assert record["commands"][0]["produces"] == ["junit.xml"]
    assert record["commands"][1]["produces"] == ["coverage.xml", "coverage.json"]
    assert "--junitxml=" in record["commands"][0]["command"]
    assert "--cov=pipe" not in record["commands"][0]["command"]
    assert "--cov=pipe" in record["commands"][1]["command"]
    assert "--junitxml=" not in record["commands"][1]["command"]
    assert (run_dir / "junit.xml").exists()
    assert (run_dir / "coverage.xml").exists()
    assert (run_dir / "coverage.json").exists()
    assert (run_dir / "pytest-junit.log").exists()
    assert (run_dir / "pytest-coverage.log").exists()
    assert record["exit_code"] == 0
    assert record["duration_s"] == round(
        record["commands"][0]["duration_s"] + record["commands"][1]["duration_s"], 1)
    assert len(written) == 2


def test_both_commands_select_exactly_the_same_tests(
        run_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """No test excluded, no marker filtered, no reduced coverage: the selection is the same."""
    written: list[str] = []
    monkeypatch.setattr(battery.subprocess, "run", fake_pytest(written))

    battery.run_pytest(run_dir, split=True)

    for command in written:
        tokens = command.split()
        after = tokens[tokens.index("pytest") + 1:]
        # nothing selects, deselects, ignores or switches coverage off
        assert not [token for token in after
                    if token in ("-k", "-m", "-x", "--no-cov", "--deselect", "--ignore")]
        assert "-q" in after
    # the same interpreter, the same pytest, the same quiet mode, in both commands
    assert written[0].split()[:4] == written[1].split()[:4]


def test_a_red_second_command_makes_the_split_suite_red_and_names_it(
        run_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(battery.subprocess, "run", fake_pytest([], fail_on="--cov=pipe"))

    record = battery.run_pytest(run_dir, split=True)

    assert record["exit_code"] == 1
    assert record["commands"][0]["exit_code"] == 0
    assert record["commands"][1]["exit_code"] == 1
    assert record["stdout_tail"] == "1 failed"


def test_a_red_first_command_makes_the_split_suite_red_and_keeps_both_codes(
        run_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(battery.subprocess, "run", fake_pytest([], fail_on="--junitxml="))

    record = battery.run_pytest(run_dir, split=True)

    assert record["exit_code"] == 1
    assert record["commands"][0]["exit_code"] == 1
    assert record["commands"][1]["exit_code"] == 0
    assert record["stdout_tail"] == "1 failed"


def test_the_single_command_mode_is_still_one_command(
        run_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(battery.subprocess, "run", fake_pytest([]))

    record = battery.run_pytest(run_dir)

    assert "split" not in record
    assert "--junitxml=" in record["command"]
    assert "--cov=pipe" in record["command"]
    assert (run_dir / "pytest.log").exists()
