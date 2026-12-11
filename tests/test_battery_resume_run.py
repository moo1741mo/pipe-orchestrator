"""Resuming a run directory: continue what an interrupted attempt started, never re-measure it.

The suite is two measured commands, and a single shell command carrying both outlasts the limit the
run is executed under. These tests hold the battery to finishing a run across two invocations: a
command already measured and still matching its recorded hashes is not run again, a run that
finished is not resumed, a run from another tree is refused, and what was measured survives a kill
between the two commands.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:  # pragma: no cover - the file is in this tree
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


battery = _load("m1_battery_run", ROOT / "scripts" / "m1_battery_run.py")

TREE = "1" * 64
OTHER_TREE = "2" * 64
FAKE_TREE = {"tree_sha256": TREE, "definition": "v2-workflows", "commit": "test",
             "commit_kind": "clean", "working_tree_clean": True}
JUNIT = b"<testsuites/>"


def fake_pytest(written: list[str], interrupt_on: str | None = None):
    def run(command, cwd=None, capture_output=True, text=True, check=False):
        written.append(" ".join(command))
        if interrupt_on and interrupt_on in " ".join(command):
            raise KeyboardInterrupt()
        for argument in command:
            if argument.startswith("--junitxml="):
                Path(argument.split("=", 1)[1]).write_bytes(JUNIT)
            if argument.startswith("--cov-report=xml:"):
                Path(argument.split(":", 1)[1]).write_text("<coverage/>", encoding="utf-8")
            if argument.startswith("--cov-report=json:"):
                Path(argument.split(":", 1)[1]).write_text("{}", encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "1 passed", "")

    return run


def interrupted_run(base: Path, *, status: str = "interrupted", tree: str = TREE,
                    split: bool = True, with_junit: bool = True) -> Path:
    run = base / "run"
    run.mkdir()
    if with_junit:
        (run / "junit.xml").write_bytes(JUNIT)
    record: dict[str, Any] = {"run_id": "run", "label": "x", "tree_sha256": tree,
                             "tree_definition": "v2-workflows", "commit": "test",
                             "started_at": "2026-12-08T12:00:00+00:00", "status": status,
                             "files": {},
                             "invocations": [{"started_at": "2026-12-08T12:00:00+00:00",
                                              "argv": ["m1_battery_run.py"], "commands": []}]}
    if split and with_junit:
        record["tests"] = {
            "split": True,
            "commands": [{
                "command": "pytest --junitxml=junit.xml", "exit_code": 0, "duration_s": 92.0,
                "stdout_tail": "656 passed", "produces": ["junit.xml"],
                "sha256": {"junit.xml": battery.sha256_file(run / "junit.xml")},
            }],
            "exit_code": 0, "duration_s": 92.0, "stdout_tail": "656 passed",
        }
    if split and with_junit:
        record["invocations"][0]["commands"] = ["pytest --junitxml=junit.xml"]
    (run / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return run


@pytest.fixture()
def base(tmp_path: Path) -> Iterator[Path]:
    made = tmp_path / "base"
    made.mkdir()
    yield made


def test_a_command_already_measured_is_not_run_again(
        base: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run = interrupted_run(base)
    written: list[str] = []
    monkeypatch.setattr(battery.subprocess, "run", fake_pytest(written))
    monkeypatch.setattr(battery, "source_tree", lambda root: dict(FAKE_TREE))
    monkeypatch.setattr(battery.sys, "argv",
                        ["m1_battery_run.py", "--resume-run", str(run), "--split-suite"])

    assert battery.main() == 0

    suite_commands = [command for command in written if "pytest" in command]
    assert len(suite_commands) == 1
    assert "--cov=pipe" in suite_commands[0]
    assert "--junitxml=" not in suite_commands[0]

    record = json.loads((run / "run.json").read_text(encoding="utf-8"))
    assert record["status"] == "complete"
    assert [step["produces"] for step in record["tests"]["commands"]] == [
        ["junit.xml"], ["coverage.xml", "coverage.json"]]
    assert record["tests"]["duration_s"] == round(
        record["tests"]["commands"][0]["duration_s"] + record["tests"]["commands"][1]["duration_s"], 1)
    # the record says how many invocations there were, when each started and finished, and which
    # command each one measured
    assert len(record["invocations"]) == 2
    first, second = record["invocations"]
    assert first["commands"] == ["pytest --junitxml=junit.xml"]
    assert second["commands"] and "--cov=pipe" in second["commands"][0]
    assert second["finished_at"]
    assert record["tests"]["commands"][1]["invocation"] == 1


def test_what_was_measured_survives_a_kill_between_the_two_commands(
        base: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run = interrupted_run(base, with_junit=False, split=False)
    monkeypatch.setattr(battery.subprocess, "run", fake_pytest([], interrupt_on="--cov=pipe"))
    monkeypatch.setattr(battery, "source_tree", lambda root: dict(FAKE_TREE))
    monkeypatch.setattr(battery.sys, "argv",
                        ["m1_battery_run.py", "--resume-run", str(run), "--split-suite"])

    with pytest.raises(KeyboardInterrupt):
        battery.main()

    record = json.loads((run / "run.json").read_text(encoding="utf-8"))
    assert record["status"] == "interrupted"
    assert [step["produces"] for step in record["tests"]["commands"]] == [["junit.xml"]]
    assert record["tests"]["commands"][0]["sha256"]["junit.xml"] == battery.sha256_file(
        run / "junit.xml")


def test_a_run_that_finished_is_not_resumed(
        base: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    run = interrupted_run(base, status="complete")
    monkeypatch.setattr(battery, "source_tree", lambda root: dict(FAKE_TREE))
    # the battery refuses to run on a tree whose committed checklist does not match it, and a
    # branch with changes can never match; this test is about the resume, so the check is stubbed
    monkeypatch.setattr(battery.subprocess, "run", fake_pytest([]))
    monkeypatch.setattr(battery.sys, "argv", ["m1_battery_run.py", "--resume-run", str(run)])

    assert battery.main() == 2
    assert "nothing to continue" in capsys.readouterr().out


def test_a_resumed_run_at_another_commit_is_refused(
        base: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    run = interrupted_run(base)
    record = json.loads((run / "run.json").read_text(encoding="utf-8"))
    record["commit"] = "a-different-commit"
    (run / "run.json").write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setattr(battery, "source_tree", lambda root: dict(FAKE_TREE))
    monkeypatch.setattr(battery.subprocess, "run", fake_pytest([]))
    monkeypatch.setattr(battery.sys, "argv",
                        ["m1_battery_run.py", "--resume-run", str(run), "--split-suite"])

    assert battery.main() == 2
    assert "continued on the commit it was started on" in capsys.readouterr().out


def test_a_resumed_run_on_a_dirty_worktree_is_refused(
        base: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    run = interrupted_run(base)
    dirty = dict(FAKE_TREE, working_tree_clean=False)
    monkeypatch.setattr(battery, "source_tree", lambda root: dict(dirty))
    monkeypatch.setattr(battery.subprocess, "run", fake_pytest([]))
    monkeypatch.setattr(battery.sys, "argv",
                        ["m1_battery_run.py", "--resume-run", str(run), "--split-suite"])

    assert battery.main() == 2
    assert "uncommitted changes" in capsys.readouterr().out


def test_a_run_from_another_tree_is_not_resumed(
        base: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    run = interrupted_run(base, tree=OTHER_TREE)
    monkeypatch.setattr(battery, "source_tree", lambda root: dict(FAKE_TREE))
    monkeypatch.setattr(battery.subprocess, "run", fake_pytest([]))
    monkeypatch.setattr(battery.sys, "argv",
                        ["m1_battery_run.py", "--resume-run", str(run), "--split-suite"])

    assert battery.main() == 2
    assert "continued on the tree it was started on" in capsys.readouterr().out


def test_a_run_started_as_two_commands_is_continued_as_two_commands(
        base: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    run = interrupted_run(base)
    monkeypatch.setattr(battery, "source_tree", lambda root: dict(FAKE_TREE))
    # the checklist check cannot hold on a branch with changes; this test is about the resume
    monkeypatch.setattr(battery.subprocess, "run", fake_pytest([]))
    monkeypatch.setattr(battery.sys, "argv", ["m1_battery_run.py", "--resume-run", str(run)])

    assert battery.main() == 2
    assert "continue it with --split-suite" in capsys.readouterr().out
