"""The battery tool's own two defects, held closed (D-FOLLOW-1 and D-FOLLOW-2).

D-FOLLOW-1: ``--resume-from`` was used as given, so a relative path crashed on
``prior_dir.relative_to(ROOT)`` while the absolute form worked. D-FOLLOW-2: an attempt killed at
the command limit left a run directory with no ``run.json``, so a reader could not tell it from a
run that failed, and the checklist writer refused it without saying it had been interrupted.
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:  # pragma: no cover - the files are in this tree
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


battery = _load("m1_battery_run", ROOT / "scripts" / "m1_battery_run.py")
evidence = _load("m1_checklist_evidence", ROOT / "scripts" / "m1_checklist_evidence.py")

# a tree hash that is not this tree's, so no reuse can happen by accident
OTHER_TREE = "0" * 64
FAKE_TREE = {
    "tree_sha256": OTHER_TREE,
    "definition": "v2-workflows",
    "commit": "test",
    "commit_kind": "clean",
    "working_tree_clean": True,
}


@pytest.fixture()
def scratch(tmp_path: Path) -> Iterator[Path]:
    """A scratch directory inside the repository, because a run record names paths that way."""
    base = ROOT / "var" / "runs-test" / tmp_path.name
    base.mkdir(parents=True)
    yield base
    shutil.rmtree(base, ignore_errors=True)


def prior_run(base: Path, module: str = "invalidation.py", shards: int = 2) -> Path:
    """A prior run directory holding one complete shard record per shard of this module."""
    plan = battery._mutation_plan(module, shards)
    prior = base / "prior"
    for label, ids in plan.items():
        index = label.split("/")[0]
        shard_dir = prior / f"mutation-{module}-shard-{index}of{shards}"
        shard_dir.mkdir(parents=True)
        results = shard_dir / f"{module}.jsonl"
        results.write_text(
            "".join(json.dumps({"name": name, "status": "killed"}) + "\n" for name in ids),
            encoding="utf-8")
        record = {
            "module": module,
            "shard": label,
            "run_dir": f"prior/mutation-{module}-shard-{index}of{shards}",
            "command": "measured there",
            "exit_code": 0,
            "duration_s": 1.0,
            "known": len(ids),
            "covered": len(ids),
            "complete": True,
            "mutant_ids": ids,
            "status_counts": {"killed": len(ids)},
            "survivors": [],
            "results": results.name,
            "results_sha256": battery.sha256_file(results),
            "tree_sha256": OTHER_TREE,
            "measured_in_this_run": True,
            "reused_from": None,
            "tail": "ok",
        }
        (shard_dir / "shard.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return prior


def test_a_relative_resume_path_reuses_the_same_shards_as_the_absolute_one(scratch: Path) -> None:
    """D-FOLLOW-1: the relative form must reuse exactly what the absolute form reuses."""
    prior = prior_run(scratch)
    relative = str(prior.relative_to(ROOT))
    assert not Path(relative).is_absolute()

    from_absolute = battery.run_mutations(
        scratch / "absolute", ["invalidation.py"], 2, tree_sha256=OTHER_TREE, commit="test",
        resume_from=[str(prior)])
    from_relative = battery.run_mutations(
        scratch / "relative", ["invalidation.py"], 2, tree_sha256=OTHER_TREE, commit="test",
        resume_from=[relative])

    absolute_shards = from_absolute["invalidation.py"]["shards"]
    relative_shards = from_relative["invalidation.py"]["shards"]
    assert len(relative_shards) == len(absolute_shards) == 2
    for measured, reused in zip(absolute_shards, relative_shards, strict=True):
        assert reused["measured_in_this_run"] is False
        assert reused["reused_from"] == measured["reused_from"]
        assert reused["results_sha256"] == measured["results_sha256"]
        assert reused["mutant_ids"] == measured["mutant_ids"]
    assert from_relative["invalidation.py"]["exit_code"] == 0
    assert from_relative["invalidation.py"]["measured_here"] == []
    assert len(from_relative["invalidation.py"]["reused"]) == 2


def test_a_killed_attempt_leaves_a_record_that_says_it_was_interrupted(
        scratch: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """D-FOLLOW-2: the record is written before anything is measured."""
    run_dir = scratch / "killed"
    monkeypatch.setattr(battery, "run_dir_for", lambda label, tree: run_dir)
    monkeypatch.setattr(battery, "source_tree", lambda root: dict(FAKE_TREE))
    monkeypatch.setattr(battery.subprocess, "run",
                        lambda *args, **kwargs: subprocess.CompletedProcess([], 0, "", ""))
    monkeypatch.setattr(battery, "run_pytest",
                        lambda path, **kwargs: (_ for _ in ()).throw(KeyboardInterrupt()))
    monkeypatch.setattr(battery.sys, "argv", ["m1_battery_run.py", "--label", "killed"])

    with pytest.raises(KeyboardInterrupt):
        battery.main()

    record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert record["status"] == "interrupted"
    assert record["tree_sha256"] == OTHER_TREE
    assert record["argv"] == ["m1_battery_run.py", "--label", "killed"]
    assert "tests" not in record
    assert "finished_at" not in record


def test_a_finished_attempt_replaces_the_interrupted_record_with_a_complete_one(
        scratch: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run_dir = scratch / "finished"
    monkeypatch.setattr(battery, "run_dir_for", lambda label, tree: run_dir)
    monkeypatch.setattr(battery, "source_tree", lambda root: dict(FAKE_TREE))
    monkeypatch.setattr(battery.subprocess, "run",
                        lambda *args, **kwargs: subprocess.CompletedProcess([], 0, "", ""))
    monkeypatch.setattr(battery, "run_pytest",
                        lambda path, **kwargs: {"command": "pytest", "exit_code": 0,
                                                "duration_s": 0.1, "stdout_tail": "1 passed"})
    monkeypatch.setattr(battery.sys, "argv", ["m1_battery_run.py", "--label", "finished"])

    assert battery.main() == 0

    record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert record["status"] == "complete"
    assert record["finished_at"]
    assert record["tests"]["stdout_tail"] == "1 passed"


def test_the_writer_names_an_interrupted_attempt_as_interrupted(scratch: Path) -> None:
    """D-FOLLOW-2: not another tree's run, and not a run that failed. Named for what it is."""
    run_dir = scratch / "killed"
    run_dir.mkdir()
    (run_dir / "run.json").write_text(
        json.dumps({"run_id": "killed", "tree_sha256": OTHER_TREE, "status": "interrupted",
                    "started_at": "2026-12-08T12:00:00+00:00"}) + "\n",
        encoding="utf-8")

    # the tree matches on purpose: the interruption is what must be named, before any comparison
    with pytest.raises(evidence.RunRefused) as refused:
        evidence.load_run(run_dir, OTHER_TREE, "v2-workflows")

    message = str(refused.value)
    assert "interrupted" in message
    assert "another tree" not in message


def _refuse_before_measuring(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make a started battery fail loudly and immediately, so a missing guard cannot pass quietly."""
    def started(*args: object, **kwargs: object) -> None:
        raise AssertionError("the battery was started")

    monkeypatch.setattr(battery, "source_tree", started)
    monkeypatch.setattr(battery, "run_pytest", started)


def test_a_resume_path_outside_the_repository_is_refused_before_anything_is_measured(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    outside = tmp_path / "somewhere"
    outside.mkdir()
    _refuse_before_measuring(monkeypatch)
    monkeypatch.setattr(battery.sys, "argv",
                        ["m1_battery_run.py", "--resume-from", str(outside)])

    assert battery.main() == 2

    assert "outside the repository" in capsys.readouterr().out


def test_a_resume_path_that_is_not_a_directory_is_refused(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    missing = tmp_path / "not-there"
    _refuse_before_measuring(monkeypatch)
    monkeypatch.setattr(battery.sys, "argv",
                        ["m1_battery_run.py", "--resume-from", str(missing)])

    assert battery.main() == 2

    assert "is not a directory" in capsys.readouterr().out
