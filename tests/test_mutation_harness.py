"""D-02: the mutation harness mutates where it says, and reports survivors honestly.

The unit tests drive the harness's own functions; the last test runs its self-test,
which plants one mutant that must survive and one that must be killed.
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("run_mutations", ROOT / "tests" / "mutation" / "run_mutations.py")
harness = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(harness)

DUPLICATE = '''"""Two identical comparisons on different lines."""
def first(a, b):
    return a > b

def second(a, b):
    return a > b
'''


def test_identical_lines_get_distinct_spans():
    mutants = harness.mutants_for("state.py", DUPLICATE)
    comparisons = [mutant for mutant in mutants if mutant["label"] == "comparison"]
    assert len(comparisons) == 2, comparisons
    assert comparisons[0]["start"] != comparisons[1]["start"]
    for mutant in comparisons:
        assert DUPLICATE[mutant["start"]:mutant["end"]] == mutant["old"] == "a > b"


def test_mutating_the_second_line_leaves_the_first_alone(tmp_path):
    mutants = [m for m in harness.mutants_for("state.py", DUPLICATE) if m["label"] == "comparison"]
    path = tmp_path / "state.py"
    path.write_text(DUPLICATE)
    harness.apply_mutant(path, DUPLICATE, mutants[1])
    text = path.read_text()
    assert text.count("a <= b") == 1
    assert text.count("a > b") == 1
    assert text.splitlines()[2] == "    return a > b", "the first comparison must be untouched"
    assert text.splitlines()[5] == "    return a <= b"


def test_an_integer_mutant_hits_its_own_digit_not_the_first_in_the_file(tmp_path):
    source = "def f():\n    return 4\n\n\ndef g():\n    return 4\n"
    mutants = [m for m in harness.mutants_for("state.py", source) if m["label"] == "integer"]
    assert len(mutants) == 2
    path = tmp_path / "state.py"
    path.write_text(source)
    harness.apply_mutant(path, source, mutants[1])
    assert path.read_text().splitlines()[5] == "    return 5"
    assert path.read_text().splitlines()[1] == "    return 4"


def _junit(path: Path, cases: list[tuple[str, str]]) -> Path:
    body = "".join(f'<testcase classname="{cls}" name="test_case_{index}">{inner}</testcase>'
                   for index, (cls, inner) in enumerate(cases))
    path.write_text('<?xml version="1.0"?><testsuites><testsuite>' + body + "</testsuite></testsuites>\n")
    return path


def test_a_collection_error_is_not_a_kill(tmp_path):
    junit = _junit(tmp_path / "j.xml", [("", "<error message='collection failed'/>")])
    assert harness.classify(junit) == "invalid"


def test_a_failing_test_is_a_kill(tmp_path):
    junit = _junit(tmp_path / "j.xml", [("tests.test_state_guards", "<failure message='assert'/>")])
    assert harness.classify(junit) == "killed"


def test_all_passing_is_a_survivor(tmp_path):
    junit = _junit(tmp_path / "j.xml", [("tests.test_state_guards", "")])
    assert harness.classify(junit) == "survived"


def test_a_missing_report_is_not_a_survivor(tmp_path):
    assert harness.classify(tmp_path / "nope.xml") == "invalid"


def test_the_harness_plants_a_survivor_and_a_kill():
    done = subprocess.run([sys.executable, str(ROOT / "tests" / "mutation" / "run_mutations.py"),
                           "--self-test"], cwd=ROOT, capture_output=True, text=True, timeout=900)
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
    assert "SELFTEST PASS" in done.stdout
    assert "planted survivor" in done.stdout and "survived" in done.stdout
    assert "planted kill" in done.stdout and "killed" in done.stdout


def test_a_module_sweep_judges_only_its_own_equivalent_entries():
    """D-45: an entry for another module belongs to that module's sweep.

    The first version of the justification check treated any entry outside the swept
    module as an error, so every --module state.py run exited 2 while the one documented
    equivalent mutant in EQUIVALENT names runner.py.
    """
    table = {"runner.py:constant:L233:C45": "jsonb normalises key order",
             "state.py:integer:L10:C3": "a message width nothing can observe"}
    assert harness.equivalent_problems({"state.py:integer:L10:C3"}, "state.py", sharded=False,
                                       equivalent=table) == []
    assert harness.equivalent_problems({"state.py:integer:L10:C3"}, "invalidation.py",
                                       sharded=False, equivalent=table) == []


def test_an_entry_with_no_reason_is_refused():
    table = {"state.py:integer:L10:C3": "  "}
    problems = harness.equivalent_problems({"state.py:integer:L10:C3"}, "state.py",
                                           sharded=False, equivalent=table)
    assert problems and "empty reason" in problems[0]


def test_an_entry_that_names_no_mutant_in_the_plan_is_refused():
    table = {"state.py:integer:L10:C3": "a message width nothing can observe"}
    problems = harness.equivalent_problems({"state.py:integer:L11:C3"}, "state.py",
                                           sharded=False, equivalent=table)
    assert problems and "not in this plan" in problems[0]


def test_a_shard_cannot_judge_an_entry_outside_its_own_slice():
    table = {"state.py:integer:L10:C3": "a message width nothing can observe"}
    assert harness.equivalent_problems({"state.py:integer:L99:C3"}, "state.py",
                                       sharded=True, equivalent=table) == []


def test_the_full_sweep_judges_every_entry():
    table = {"runner.py:constant:L233:C45": "jsonb normalises key order",
             "state.py:integer:L10:C3": "a message width nothing can observe"}
    problems = harness.equivalent_problems({"state.py:integer:L10:C3"}, None,
                                           sharded=False, equivalent=table)
    assert problems and "runner.py:constant:L233:C45" in problems[0]


def _record(status: str) -> dict:
    return {"name": "state.py:comparison:L1:C1", "file": "state.py", "label": "comparison",
            "start": 0, "old": "a", "new": "b", "status": status}


def test_a_truncated_run_is_not_a_result():
    """D-33, and the last piece of D-02: round 4 counted only the mutants it ran, so a run
    stopped by --limit or --max-seconds exited 0 and read as a clean sweep."""
    assert harness.report([_record("killed")], generated=30) != 0
    assert harness.report([_record("killed")], generated=1) == 0


def test_a_survivor_is_not_a_pass():
    assert harness.report([_record("killed"), _record("survived")], generated=2) != 0
    assert harness.report([_record("killed"), _record("killed")], generated=2) == 0


def test_an_equivalence_claim_survives_its_line_moving():
    """The expiry rule, in the direction that must keep working: inserting lines above the mutant
    moves its coordinate and must not cost it its claim."""
    source = (ROOT / "src" / "pipe" / "runner.py").read_text()
    moved = "# a comment\n# and another\n" + source
    resolved = harness.resolve_equivalents("runner.py", moved,
                                           harness.mutants_for("runner.py", moved))
    assert len(resolved) == 1, resolved
    name = next(iter(resolved))
    assert name != next(iter(harness.EQUIVALENT)), "the coordinate really did move"
    assert name.startswith("runner.py:constant:")


def test_an_equivalence_claim_whose_line_changed_expires_instead_of_excusing_a_mutant():
    """And in the direction that must stop: if the line is not the line the claim is about, the
    claim resolves to nothing, so the sweep refuses rather than treating the mutant as equivalent."""
    source = (ROOT / "src" / "pipe" / "runner.py").read_text()
    assert "sort_keys=True" in source, "the line the claim names"
    changed = source.replace("sort_keys=True", "sort_keys=False")
    resolved = harness.resolve_equivalents("runner.py", changed,
                                           harness.mutants_for("runner.py", changed))
    assert resolved == {}, (
        "a claim whose line changed must not resolve: that would be a quiet way to drop it")


def test_every_equivalent_entry_resolves_to_a_mutant_the_module_actually_generates():
    """D-02/D-33: an entry that resolves to nothing stops excusing anything and turns into a
    survivor, so every entry must resolve, by its coordinate or by the line it names."""
    for name in harness.EQUIVALENT:
        module = name.split(":")[0]
        source = (ROOT / "src" / "pipe" / module).read_text()
        resolved = harness.resolve_equivalents(module, source,
                                               harness.mutants_for(module, source))
        assert resolved, (f"EQUIVALENT names {name}, which {module} no longer generates and whose "
                          f"line no longer resolves; the claim has expired")
