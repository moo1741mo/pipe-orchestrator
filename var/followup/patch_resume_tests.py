"""Update the resume tests for the invocation record and add the tree-identity refusals."""
from pathlib import Path

p = Path('/tmp/work/pipe-orchestrator/tests/test_battery_resume_run.py')
s = p.read_text()

old = '''    record = json.loads((run / "run.json").read_text(encoding="utf-8"))
    assert record["status"] == "complete"
    assert [step["produces"] for step in record["tests"]["commands"]] == [
        ["junit.xml"], ["coverage.xml", "coverage.json"]]
    assert record["resumed_at"]
    assert record["tests"]["duration_s"] == round(
        record["tests"]["commands"][0]["duration_s"] + record["tests"]["commands"][1]["duration_s"], 1)
'''
new = '''    record = json.loads((run / "run.json").read_text(encoding="utf-8"))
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
'''
assert old in s
s = s.replace(old, new, 1)

old = '''def test_a_run_from_another_tree_is_not_resumed('''
new = '''def test_a_resumed_run_at_another_commit_is_refused(
        base: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    run = interrupted_run(base)
    record = json.loads((run / "run.json").read_text(encoding="utf-8"))
    record["commit"] = "a-different-commit"
    (run / "run.json").write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setattr(battery, "source_tree", lambda root: dict(FAKE_TREE))
    monkeypatch.setattr(battery.sys, "argv",
                        ["m1_battery_run.py", "--resume-run", str(run), "--split-suite"])

    assert battery.main() == 2
    assert "continued on the commit it was started on" in capsys.readouterr().out


def test_a_resumed_run_on_a_dirty_worktree_is_refused(
        base: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    run = interrupted_run(base)
    dirty = dict(FAKE_TREE, working_tree_clean=False)
    monkeypatch.setattr(battery, "source_tree", lambda root: dict(dirty))
    monkeypatch.setattr(battery.sys, "argv",
                        ["m1_battery_run.py", "--resume-run", str(run), "--split-suite"])

    assert battery.main() == 2
    assert "uncommitted changes" in capsys.readouterr().out


def test_a_run_from_another_tree_is_not_resumed('''
assert old in s
s = s.replace(old, new, 1)
p.write_text(s)
print("tests updated")
