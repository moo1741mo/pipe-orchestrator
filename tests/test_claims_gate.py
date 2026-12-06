"""D-18: no claim without a test that exists and passed in this bundle.

Round 3's change log cited three tests that did not exist. The gate is
``scripts/verify_claims.py``; these tests drive it with a fabricated change log and a
fabricated JUnit report, so the failure modes are proven without waiting for a real
run to go wrong.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import quoteattr

ROOT = Path(__file__).resolve().parents[1]
# the reviewer's own example path: a protected file nested inside a pack
NESTED = ("tests/test_protected.py::test_the_plans_own_nested_layout_is_covered"
          "[packs/frontend-react/pack.yaml]")
SCRIPT = ROOT / "scripts" / "verify_claims.py"


def junit(path: Path, cases: list[tuple[str, str, str]]) -> Path:
    """cases: (classname, name, passed|failed|skipped).

    Attribute values are quoted with ``quoteattr``: a parametrised id may contain a
    quote or a newline (``test.describe.skip("x")`` is a real parameter), and a report
    that cannot be parsed is a report no gate can read.
    """
    body = []
    for classname, name, outcome in cases:
        inner = {"passed": "", "failed": "<failure message='assert'>x</failure>",
                 "skipped": "<skipped/>"}[outcome]
        body.append(f"<testcase classname={quoteattr(classname)} name={quoteattr(name)} "
                    f"time=\"0.1\">{inner}</testcase>")
    path.write_text('<?xml version="1.0"?><testsuites><testsuite name="pytest">'
                    + "".join(body) + "</testsuite></testsuites>\n")
    return path


def changelog(path: Path, defects: list[dict]) -> Path:
    path.write_text(json.dumps({"defects": defects}) + "\n")
    return path


def run(change: Path, junit_path: Path | None, *extra: str) -> subprocess.CompletedProcess:
    args = [sys.executable, str(SCRIPT), "--changelog", str(change)]
    if junit_path is not None:
        args += ["--junit", str(junit_path)]
    return subprocess.run([*args, *extra], capture_output=True, text=True, cwd=ROOT)


def test_a_bogus_verification_id_fails_the_gate(tmp_path):
    change = changelog(tmp_path / "c.json", [{
        "id": "D-99", "status": "fixed", "change": "wrote it",
        "verification": ["tests/test_protected.py::test_the_resume_matrix_survives_every_kill_point"]}])
    done = run(change, None)
    assert done.returncode == 1
    assert "is not collected by pytest in this tree" in done.stdout


def test_real_verification_ids_pass_the_gate(tmp_path):
    case = ("tests.test_protected", "test_the_plans_own_nested_layout_is_covered[packs/frontend-react/pack.yaml]")
    change = changelog(tmp_path / "c.json", [{
        "id": "D-19", "status": "fixed", "change": "any-depth matching",
        "verification": ["tests/test_protected.py::"
                         "test_the_plans_own_nested_layout_is_covered[packs/frontend-react/pack.yaml]"]}])
    done = run(change, junit(tmp_path / "j.xml", [(*case, "passed")]))
    assert done.returncode == 0, done.stdout
    assert "PASS: every cited verification id" in done.stdout


def test_a_cited_test_that_did_not_run_in_this_bundle_fails(tmp_path):
    change = changelog(tmp_path / "c.json", [{
        "id": "D-19", "status": "fixed", "change": "x",
        "verification": [NESTED]}])
    done = run(change, junit(tmp_path / "j.xml", [("tests.test_protected", "test_something_else", "passed")]))
    assert done.returncode == 1
    assert "did not run in this bundle's test run" in done.stdout


def test_a_skipped_test_is_not_a_pass(tmp_path):
    change = changelog(tmp_path / "c.json", [{
        "id": "D-19", "status": "fixed", "change": "x",
        "verification": [NESTED]}])
    skipped = ("tests.test_protected",
               "test_the_plans_own_nested_layout_is_covered[packs/frontend-react/pack.yaml]",
               "skipped")
    done = run(change, junit(tmp_path / "j.xml", [skipped]))
    assert done.returncode == 1
    assert "skipped in this bundle's test run" in done.stdout


def test_a_fixed_defect_with_no_verification_id_fails(tmp_path):
    change = changelog(tmp_path / "c.json", [{"id": "D-20", "status": "fixed", "change": "did it",
                                              "verification": []}])
    done = run(change, None)
    assert done.returncode == 1
    assert "claimed fixed with no verification id" in done.stdout


def test_a_defect_left_open_needs_a_reason(tmp_path):
    change = changelog(tmp_path / "c.json", [{"id": "M0.2", "status": "open", "reason": ""}])
    done = run(change, None)
    assert done.returncode == 1
    assert "needs a written reason" in done.stdout

    change = changelog(tmp_path / "c.json", [{"id": "M0.2", "status": "open",
                                              "reason": "no live provider page was reachable"}])
    done = run(change, None)
    assert done.returncode == 0, done.stdout


def test_the_shipped_changelog_cites_tests_that_exist(tmp_path):
    """The change log in this tree names only tests pytest collects here.

    Whether those tests passed is the gate's business at bundle time: the gate is run
    with the JUnit report of the real suite run, and ``scripts/m1_gates.py`` fails the
    M1-CLAIMS gate when a cited test did not pass. Running the whole suite inside a
    test would recurse, so this test proves the ids resolve.
    """
    collect = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q"],
                             cwd=ROOT, capture_output=True, text=True, timeout=600)
    ids = [line.strip() for line in collect.stdout.splitlines()
           if "::" in line and not line.startswith("=")]
    assert len(ids) > 100, collect.stdout[-2000:]
    cases = []
    for node in ids:
        module, _, name = node.partition("::")
        cases.append((module.removesuffix(".py").replace("/", "."), name, "passed"))
    done = run(ROOT / "fixtures" / "m1_changelog.json", junit(tmp_path / "j.xml", cases))
    assert done.returncode == 0, done.stdout[-4000:]
