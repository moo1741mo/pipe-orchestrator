"""The checklist evidence reads one run and refuses a run from another tree (D-36).

M1-02 said 105 tests when 244 ran, M1-03 named migrations 0001 and 0002, and M1-08 quoted
96% from a coverage file nobody could tie to a tree. The script that writes those numbers
now takes them from one run directory, and these tests hold it to that: a run from another
tree, a file changed after the run, and a red run are each refused.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "m1_checklist_evidence", ROOT / "scripts" / "m1_checklist_evidence.py")
evidence = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(evidence)

JUNIT = """<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest" tests="331" failures="{failures}" errors="0" skipped="0">
<testcase classname="tests.test_x" name="test_y"/></testsuite></testsuites>
"""
COVERAGE = """<?xml version="1.0" ?>
<coverage line-rate="0.9"><packages><package name="pipe"><classes>
<class filename="src/pipe/state.py" line-rate="0.966"/>
<class filename="src/pipe/invalidation.py" line-rate="0.912"/>
</classes></package></packages></coverage>
"""


def make_run(tmp_path: Path, tree_sha256: str, failures: int = 0,
             junit_text: str | None = None) -> Path:
    run = tmp_path / "run"
    run.mkdir()
    (run / "junit.xml").write_text(junit_text or JUNIT.format(failures=failures), encoding="utf-8")
    (run / "coverage.xml").write_text(COVERAGE, encoding="utf-8")
    (run / "coverage.json").write_text("{}", encoding="utf-8")
    (run / "state.py.jsonl").write_text(
        "\n".join(json.dumps({"name": f"state.py:{n}", "status": "killed"}) for n in range(29))
        + "\n" + json.dumps({"name": "state.py:survivor", "status": "survived"}) + "\n",
        encoding="utf-8")
    (run / "invalidation.py.jsonl").write_text(
        "\n".join(json.dumps({"name": f"invalidation.py:{n}", "status": "killed"}) for n in range(8))
        + "\n", encoding="utf-8")
    record = {
        "run_id": run.name,
        "tree_sha256": tree_sha256,
        "commit": "test",
        "tests": {"command": "pytest", "exit_code": 0, "duration_s": 1.0, "stdout_tail": "331 passed"},
        "files": {name: evidence.sha256_file(run / name)
                  for name in ("junit.xml", "coverage.xml", "coverage.json")},
        "mutations": {
            module: {"results": f"{module}.jsonl",
                     "results_sha256": evidence.sha256_file(run / f"{module}.jsonl"),
                     "exit_code": 0}
            for module in ("state.py", "invalidation.py")
        },
    }
    (run / "run.json").write_text(json.dumps(record), encoding="utf-8")
    return run


def test_a_run_from_another_tree_is_refused(tmp_path):
    run = make_run(tmp_path, "0" * 64)
    with pytest.raises(evidence.RunRefused) as refusal:
        evidence.load_run(run, "1" * 64)
    assert "another tree's numbers" in str(refusal.value)
    assert "0" * 64 in str(refusal.value) and "1" * 64 in str(refusal.value)


def test_a_file_changed_after_the_run_is_refused(tmp_path):
    tree = evidence.source_tree(ROOT)["tree_sha256"]
    run = make_run(tmp_path, tree)
    (run / "junit.xml").write_text(JUNIT.format(failures=0) + "<!-- edited -->", encoding="utf-8")
    with pytest.raises(evidence.RunRefused) as refusal:
        evidence.load_run(run, tree)
    assert "changed or swapped after the run" in str(refusal.value)


def test_a_red_run_is_refused(tmp_path):
    tree = evidence.source_tree(ROOT)["tree_sha256"]
    run = make_run(tmp_path, tree, failures=3)
    evidence.load_run(run, tree)
    with pytest.raises(evidence.RunRefused) as refusal:
        evidence.junit_numbers(run)
    assert "3 failures" in str(refusal.value)


def test_a_run_with_no_tests_is_refused(tmp_path):
    tree = evidence.source_tree(ROOT)["tree_sha256"]
    run = make_run(tmp_path, tree, junit_text=JUNIT.format(failures=0).replace('tests="331"', 'tests="0"'))
    with pytest.raises(evidence.RunRefused) as refusal:
        evidence.junit_numbers(run)
    assert "no tests ran" in str(refusal.value)


def test_the_numbers_come_from_this_runs_files(tmp_path):
    tree = evidence.source_tree(ROOT)["tree_sha256"]
    run = make_run(tmp_path, tree)
    record = evidence.load_run(run, tree)
    tests = evidence.junit_numbers(run)
    cov = evidence.coverage_numbers(run)
    mut = evidence.mutation_numbers(run, record)
    assert tests["tests"] == 331 and tests["failures"] == 0
    assert cov == {"state.py": 96.6, "invalidation.py": 91.2}
    assert mut["state.py"] == {"total": 30, "killed": 29, "survived": 1}
    assert mut["invalidation.py"] == {"total": 8, "killed": 8}
    written = evidence.evidence(record, tests, cov, mut,
                                [{"id": "GG-01", "status": "closed"}, {"id": "GG-06"}])
    assert "331 tests ran" in written["M1-02"]
    assert "state.py 97% and invalidation.py 91% line coverage" in written["M1-08"]
    assert "state.py 29 of 30 mutants killed, invalidation.py 8 of 8" in written["M1-09"]
    # a module the run did not mutate is named as unmeasured instead of quoting an old score
    assert "runner.py is not mutated in this run" in written["M1-09"]
    # the text names no run and no tree hash, so committing the checklist cannot make the
    # next run's numbers disagree with it
    for text in written.values():
        assert "run " not in text and "tree" not in text
    assert "2 gate gaps, 1 closed, 1 open: GG-06" in written["M1-12"]


def test_a_run_that_did_not_mutate_leaves_the_mutation_line_alone(tmp_path):
    tree = evidence.source_tree(ROOT)["tree_sha256"]
    run = make_run(tmp_path, tree)
    record = evidence.load_run(run, tree)
    record.pop("mutations")
    written = evidence.evidence(record, evidence.junit_numbers(run),
                                evidence.coverage_numbers(run), {}, [])
    assert "M1-09" not in written


# D-43: 367 in fixtures/m1_baseline_tests.json is the historical baseline inventory, not the
# total every later run must report. The checklist says what ran; the checker holds it to the
# run's own JUnit report and to the baseline ids still being present.
BASELINE = {"count": 2, "commit": "f29112d",
            "tests": ["tests/test_a.py::test_one", "tests/test_a.py::test_two"]}


def test_a_growing_suite_with_every_baseline_id_passes_the_m1_02_check():
    present = set(BASELINE["tests"]) | {"tests/test_b.py::test_new"}
    recorded = "3 tests ran, 0 failed, 0 errored, from the JUnit report of the battery run"
    code, messages = evidence.check_m1_02(
        recorded, {"tests": 3, "failures": 0, "errors": 0}, present, BASELINE, set())
    assert code == 0
    assert "this run's own total (3 tests ran" in messages[0]
    assert "1 tests added since that baseline" in messages[0]


def test_a_checklist_total_that_disagrees_with_the_junit_report_fails_the_m1_02_check():
    present = set(BASELINE["tests"]) | {"tests/test_b.py::test_new"}
    recorded = "367 tests ran, 0 failed, 0 errored, from the JUnit report of the battery run"
    code, messages = evidence.check_m1_02(
        recorded, {"tests": 3, "failures": 0, "errors": 0}, present, BASELINE, set())
    assert code == 1
    assert "checklist: 367 tests ran" in messages[0]
    assert "this run's JUnit report: 3 tests ran" in messages[0]


def test_a_lost_baseline_test_fails_the_m1_02_check():
    present = {"tests/test_a.py::test_one"}
    recorded = "1 tests ran, 0 failed, 0 errored, from the JUnit report of the battery run"
    code, messages = evidence.check_m1_02(
        recorded, {"tests": 1, "failures": 0, "errors": 0}, present, BASELINE, set())
    assert code == 1
    assert "the M1 baseline is not intact" in messages[0]


# The baseline's one declared substitution: a test that was deliberately replaced, recorded with
# the old id, the new id, the commit that made the change and a reason. The check accepts it in
# that exact shape and refuses it in every other, so an entry cannot quietly widen.
SUB_BASELINE = {
    "count": 2, "commit": "f29112d", "replaced_rule": "append-only",
    "replaced": [{"old": "tests/test_a.py::test_two",
                  "new": "tests/test_a.py::test_two_again",
                  "commit": "7afe4a3",
                  "reason": "the same property, asserted more strictly"}],
    "tests": ["tests/test_a.py::test_one", "tests/test_a.py::test_two"],
}
SUB_RECORDED = "2 tests ran, 0 failed, 0 errored, from the JUnit report of the battery run"


def _check_with(baseline, present, skipped=None, recorded=SUB_RECORDED):
    return evidence.check_m1_02(recorded, {"tests": 2, "failures": 0, "errors": 0},
                                present, baseline, skipped or set())


def test_a_declared_substitution_passes_when_its_replacement_ran():
    code, messages = _check_with(SUB_BASELINE,
                                 {"tests/test_a.py::test_one", "tests/test_a.py::test_two_again"})
    assert code == 0, messages
    assert "1 declared baseline substitution, each one present and not skipped" in messages[0]


def test_a_declared_substitution_whose_replacement_is_absent_fails():
    code, messages = _check_with(SUB_BASELINE, {"tests/test_a.py::test_one"})
    assert code == 1
    assert "the M1 baseline is not intact" in messages[0]


def test_a_declared_substitution_whose_replacement_was_skipped_fails():
    present = {"tests/test_a.py::test_one", "tests/test_a.py::test_two_again"}
    code, messages = _check_with(SUB_BASELINE, present, {"tests/test_a.py::test_two_again"})
    assert code == 1
    assert "was skipped in this run" in messages[0]


def test_a_declared_substitution_whose_old_id_is_still_present_fails():
    present = {"tests/test_a.py::test_one", "tests/test_a.py::test_two_again",
               "tests/test_a.py::test_two"}
    code, messages = _check_with(SUB_BASELINE, present)
    assert code == 1
    assert "is declared replaced and is still present" in messages[0]


@pytest.mark.parametrize("key", ["old", "new", "commit", "reason"])
def test_a_substitution_without_all_four_fields_is_refused(key):
    broken = json.loads(json.dumps(SUB_BASELINE))
    del broken["replaced"][0][key]
    with pytest.raises(evidence.RunRefused) as caught:
        _check_with(broken, {"tests/test_a.py::test_one"})
    assert key in str(caught.value)


def test_a_substitution_that_changes_the_required_count_without_moving_the_count_is_refused():
    broken = json.loads(json.dumps(SUB_BASELINE))
    broken["replaced"].append({"old": "tests/test_a.py::test_retired",
                               "new": "tests/test_a.py::test_replacement",
                               "commit": "7afe4a3", "reason": "a second substitution"})
    with pytest.raises(evidence.RunRefused) as caught:
        _check_with(broken, {"tests/test_a.py::test_one", "tests/test_a.py::test_two_again",
                             "tests/test_a.py::test_replacement"})
    assert "moves the count in the same commit" in str(caught.value)


def test_the_substitution_clause_names_the_count_and_both_ids():
    clause = evidence.substitution_text(SUB_BASELINE)
    assert clause.startswith("; 1 declared baseline substitution: ")
    for text in ("tests/test_a.py::test_two", "tests/test_a.py::test_two_again", "7afe4a3",
                 "the same property, asserted more strictly"):
        assert text in clause


def test_the_shipped_baseline_puts_its_substitution_in_the_m1_02_line(tmp_path):
    tree = evidence.source_tree(ROOT)["tree_sha256"]
    run = make_run(tmp_path, tree)
    record = evidence.load_run(run, tree)
    written = evidence.evidence(record, evidence.junit_numbers(run),
                                evidence.coverage_numbers(run), {}, [])
    line = written["M1-02"]
    assert "2 declared baseline substitutions" in line
    assert "test_every_equivalent_entry_names_a_mutant_the_module_actually_generates" in line
    assert "test_every_equivalent_entry_resolves_to_a_mutant_the_module_actually_generates" in line
    assert "7afe4a3" in line
    # The second one is the section-order test renamed when the bundle gained sections 9 and 10.
    assert "test_bundle_has_the_eight_sections_in_the_fixed_order" in line
    assert "test_bundle_has_the_plan_sections_and_the_provider_evidence_in_the_fixed_order" in line
    assert "0f075bf" in line


def test_the_skipped_set_is_read_from_the_junit_report(tmp_path):
    tree = evidence.source_tree(ROOT)["tree_sha256"]
    junit = """<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest" tests="2" failures="0" errors="0" skipped="1">
<testcase classname="tests.test_a" name="test_ran"/>
<testcase classname="tests.test_a" name="test_skipped"><skipped message="not here"/></testcase>
</testsuite></testsuites>
"""
    run = make_run(tmp_path, tree, junit_text=junit)
    assert evidence.junit_test_ids(run) == {"tests/test_a.py::test_ran",
                                            "tests/test_a.py::test_skipped"}
    assert evidence.junit_skipped_ids(run) == {"tests/test_a.py::test_skipped"}


def test_the_checklist_check_runs_at_signature_time_and_not_in_the_gate_battery(tmp_path):
    """Inside the battery it could only pass on a tree that already carried a record for itself.

    The check did not lose its teeth by moving: the signature path refuses a bundle whose tree is not
    the record's tree and a record whose gate set is not the gate set the fixture claims, and both
    refusals have their own planted bundle in tests/test_m2_stage.py.
    """
    from pipe import m2stage

    spec = importlib.util.spec_from_file_location("m1_gates", ROOT / "scripts" / "m1_gates.py")
    gates = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gates)
    ids = {row["id"] for row in gates.gates_for(tmp_path)}
    assert "M1-CHECKLIST" not in ids, (
        "the checklist check is at signature time now; back in the battery it would fail on every "
        "tree that has not already produced a record for itself")
    assert callable(m2stage.assert_record_matches), "the signature path carries the check"


# D-49: the checker resolves the committed pointer and fails closed. It never picks the newest run
# and never the only run present, and it never prints OK after failing to resolve.
VALID = "20260101T000000Z-battery-test-aaaaaaaa"


def _fake_root(tmp_path: Path, pointer: str | None, runs: dict[str, dict | None]) -> Path:
    root = tmp_path / "root"
    (root / "var" / "delta").mkdir(parents=True)
    (root / "var" / "runs").mkdir(parents=True)
    if pointer is not None:
        (root / "var" / "delta" / "checklist-run.txt").write_text(pointer, encoding="utf-8")
    for name, record in runs.items():
        directory = root / "var" / "runs" / name
        directory.mkdir()
        if record is not None:
            (directory / "run.json").write_text(json.dumps(record), encoding="utf-8")
    return root


def test_the_pointer_resolves_to_the_run_it_names(tmp_path):
    root = _fake_root(tmp_path, VALID + "\n", {VALID: {"run_id": VALID}})
    assert evidence.resolve_pointer(root) == root / "var" / "runs" / VALID


def test_a_missing_target_with_another_valid_run_present_is_refused(tmp_path):
    other = "20260102T000000Z-battery-other-bbbbbbbb"
    root = _fake_root(tmp_path, VALID + "\n", {other: {"run_id": other}})
    with pytest.raises(evidence.RunRefused) as refusal:
        evidence.resolve_pointer(root)
    assert "is not under var/runs" in str(refusal.value)
    assert other in str(refusal.value), "the refusal names the run it refuses to substitute"


def test_a_missing_target_with_no_runs_present_is_refused(tmp_path):
    root = _fake_root(tmp_path, VALID + "\n", {})
    with pytest.raises(evidence.RunRefused) as refusal:
        evidence.resolve_pointer(root)
    assert "runs present: none" in str(refusal.value)


def test_a_malformed_pointer_is_refused(tmp_path):
    root = _fake_root(tmp_path, "latest\n", {VALID: {"run_id": VALID}})
    with pytest.raises(evidence.RunRefused) as refusal:
        evidence.resolve_pointer(root)
    assert "is malformed" in str(refusal.value)


def test_a_missing_pointer_is_refused(tmp_path):
    root = _fake_root(tmp_path, None, {VALID: {"run_id": VALID}})
    with pytest.raises(evidence.RunRefused) as refusal:
        evidence.resolve_pointer(root)
    assert "there is no pointer" in str(refusal.value)


def test_a_target_without_its_evidence_is_refused(tmp_path):
    record = {"run_id": VALID, "tree_sha256": "0" * 64, "tests": {"exit_code": 0},
              "files": {"junit.xml": "0" * 64}}
    root = _fake_root(tmp_path, VALID + "\n", {VALID: record})
    run_dir = evidence.resolve_pointer(root)
    with pytest.raises(evidence.RunRefused) as refusal:
        evidence.load_run(run_dir, "0" * 64)
    assert "junit.xml" in str(refusal.value) and "gone" in str(refusal.value)


def test_baseline_commit_must_resolve_and_be_in_head_history(tmp_path, monkeypatch):
    import subprocess

    def git(*args):
        return subprocess.run(['git', *args], cwd=tmp_path, check=True, capture_output=True, text=True).stdout.strip()

    git('init', '-q')
    git('config', 'user.name', 'Fixture')
    git('config', 'user.email', 'fixture@example.invalid')
    git('commit', '--allow-empty', '-qm', 'base')
    base = git('rev-parse', 'HEAD')
    git('commit', '--allow-empty', '-qm', 'sibling')
    sibling = git('rev-parse', 'HEAD')
    git('switch', '--detach', base)
    git('commit', '--allow-empty', '-qm', 'checked out')
    monkeypatch.setattr(evidence, 'ROOT', tmp_path)
    baseline = json.loads(json.dumps(SUB_BASELINE))
    for revision, message in (('0' * 40, 'does not resolve'), (sibling, 'not provably an ancestor')):
        baseline['replaced'][0]['commit'] = revision
        with pytest.raises(evidence.RunRefused, match=message):
            evidence.baseline_substitutions(baseline)
    baseline['replaced'][0]['commit'] = base[:10]
    assert evidence.baseline_substitutions(baseline)[0]['commit'] == base[:10]


def test_m1_02_requires_explicit_skipped_evidence():
    import inspect

    assert inspect.signature(evidence.check_m1_02).parameters['skipped'].default is inspect.Parameter.empty
