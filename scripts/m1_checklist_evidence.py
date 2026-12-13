#!/usr/bin/env python3
"""Write the M1 checklist's evidence from one battery run, and refuse anything else (D-36).

The numbers in fixtures/m1_checklist.json used to come from whatever was lying around: a
collection count, an older coverage file, mutation records from an earlier tree. That is
how M1-02 came to say 105 tests when 244 ran, and M1-03 to name migrations 0001 and 0002.
This script reads exactly one run directory written by scripts/m1_battery_run.py and
refuses it unless

  * the run's tree hash is this tree's tree hash (a run from another tree is refused),
  * every file the run recorded still hashes to what the run recorded (a file swapped in
    after the run is refused),
  * the test run exited 0 and its JUnit report has no failures or errors.

Then it measures: the test count from the JUnit report, the coverage of state.py and
invalidation.py from the coverage XML, the mutation counts from the per-mutant records in
the same directory, and the gate-gap counts from fixtures/catalog.json. Anything it cannot
measure from that run is left with a reason, never filled in from memory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pipe.migration_inventory import InventoryError, read_inventory  # noqa: E402
from pipe.selfbundle import source_tree  # noqa: E402


class RunRefused(Exception):
    """The run directory is not this tree's run, so its numbers are not this tree's numbers."""


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


POINTER = Path("var") / "delta" / "checklist-run.txt"
RUN_ID = re.compile(r"^\d{8}T\d{6}Z-[A-Za-z0-9._-]+$")


def expected_pointer(root: Path) -> str:
    """The migration range this tree holds, read twice, and refused if the readings disagree.

    The ordering correction rests on this value being a function of the migrations directory and
    of nothing else, so it is computed here from the inventory module's stated rules and again
    from the plainest possible listing of the .up.sql files. Two readings of the same directory
    that disagree mean neither can be trusted as the input the checklist was generated from, so
    the disagreement is a refusal rather than a choice between them.
    """
    found = read_inventory(root)
    directory = root / "migrations"
    listed = sorted(int(name.split("_")[0]) for name in os.listdir(directory)
                    if name.endswith(".up.sql"))
    if not listed:
        raise RunRefused(f"{directory} holds no .up.sql file, so there is no range to name")
    plain = f"migrations {listed[0]:04d} to {listed[-1]:04d}"
    if plain != found["pointer"]:
        raise RunRefused(
            f"two readings of {directory} disagree: the inventory rules say "
            f"{found['pointer']!r} and a plain listing of the .up.sql files says {plain!r}; "
            "one of them is wrong and the checklist is not written from either")
    return found["pointer"]


def expected_tree_lines(root: Path, gaps: list[dict[str, Any]]) -> dict[str, str]:
    """The checklist lines that come from this tree and from no run.

    M1-03 is the migration range; M1-12 is the gate-gap count from fixtures/catalog.json. Both are
    pure functions of files in the tree, so both are generated before anything runs and neither is
    ever quoted from a run. That is what makes the ordering work: the line the checklist test
    validates is written before the test runs, so a new migration cannot make the suite red for a
    reason the suite cannot fix.
    """
    pointer = expected_pointer(root)
    closed = sum(1 for gap in gaps if gap.get("status") == "closed")
    open_gaps = [gap["id"] for gap in gaps if gap.get("status") != "closed"]
    return {
        "M1-03": f"{pointer} apply up, down and up again",
        "M1-12": (f"{len(gaps)} gate gaps, {closed} closed, {len(open_gaps)} open: "
                  f"{', '.join(open_gaps)}"),
    }


def stale_lines(committed: dict[str, str], expected: dict[str, str]) -> dict[str, tuple[str, str]]:
    """Every tree-derived line the committed checklist gets wrong, with both values."""
    return {key: (committed.get(key, ""), text) for key, text in expected.items()
            if committed.get(key, "") != text}


def resolve_pointer(root: Path) -> Path:
    """The run the committed pointer names, or a refusal that says which way it failed (D-49).

    Fail closed. The checker never picks the newest run, and never the only run present: a pointer
    that is missing, malformed, or names a directory with no readable run.json is a refusal, and a
    different run being available is not a substitute for the one the checklist names. Printing OK
    after failing to resolve is the failure this function exists to prevent.
    """
    path = root / POINTER
    if not path.is_file():
        raise RunRefused(f"there is no pointer at {POINTER.as_posix()}, so the checklist names no "
                         "run and nothing can be checked against it")
    text = path.read_text(encoding="utf-8").strip()
    if not RUN_ID.match(text) or "\n" in text:
        raise RunRefused(f"the pointer at {POINTER.as_posix()} is malformed: {text!r} is not a run id")
    run_dir = root / "var" / "runs" / text
    if not run_dir.is_dir():
        others = sorted(path.name for path in (root / "var" / "runs").glob("*") if path.is_dir())
        raise RunRefused(
            f"the pointer names {text}, which is not under var/runs; runs present: "
            f"{', '.join(others) if others else 'none'}. A different run is not the run the "
            "checklist names")
    if not (run_dir / "run.json").is_file():
        raise RunRefused(f"the pointer names {text}, but that directory has no run.json to read")
    return run_dir


def load_run(run_dir: Path, tree_sha256: str, definition: str = "v1-legacy") -> dict[str, Any]:
    """The run's own record, checked against this tree and against the files it produced."""
    record_path = run_dir / "run.json"
    if not record_path.is_file():
        raise RunRefused(f"{run_dir} has no run.json, so nothing ties it to a tree")
    record = json.loads(record_path.read_text(encoding="utf-8"))
    # An attempt killed before it finished leaves a record that says it was interrupted
    # (D-FOLLOW-2). It is named as what it is, before any comparison to this tree, so it can never
    # read as a run that failed or as a run from another tree.
    if record.get("status") == "interrupted":
        raise RunRefused(
            f"the run at {run_dir.name} was interrupted before it finished: its record says "
            f"status 'interrupted' and it started at {record.get('started_at')}. It measured "
            "nothing to completion, so none of its numbers are quoted")
    if record.get("tree_sha256") != tree_sha256:
        raise RunRefused(
            f"the run at {run_dir.name} was produced on tree {record.get('tree_sha256')}, "
            f"and this tree is {tree_sha256}; its numbers are another tree's numbers")
    # A run recorded before the definition was versioned measured the tree the only way there
    # was, which is v1-legacy. Either way the definition has to match: two definitions cover
    # different files, so their digests are not comparable and neither are their numbers.
    recorded_definition = record.get("tree_definition", "v1-legacy")
    if recorded_definition != definition:
        raise RunRefused(
            f"the run at {run_dir.name} measured the tree under digest definition "
            f"{recorded_definition!r}, and this tree is measured under {definition!r}; the two "
            "cover different files, so its numbers are not this tree's numbers")
    for name, expected in record.get("files", {}).items():
        path = run_dir / name
        if not path.is_file():
            raise RunRefused(f"{run_dir.name} records {name} but the file is gone")
        actual = sha256_file(path)
        if actual != expected:
            raise RunRefused(
                f"{name} in {run_dir.name} hashes to {actual}, and the run recorded {expected}; "
                "the file was changed or swapped after the run")
    tests = record.get("tests", {})
    if tests.get("exit_code") != 0:
        raise RunRefused(f"the run's test command exited {tests.get('exit_code')}, not 0")
    return record


def junit_numbers(run_dir: Path) -> dict[str, int]:
    """pytest's own totals: the tests it ran, and how many did not pass."""
    root = ET.parse(run_dir / "junit.xml").getroot()
    suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
    if not suites:
        raise RunRefused("the JUnit report has no testsuite element")
    totals = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    for suite in suites:
        for key in totals:
            totals[key] += int(suite.get(key, "0") or 0)
    if totals["tests"] == 0:
        raise RunRefused("the JUnit report says no tests ran")
    if totals["failures"] or totals["errors"]:
        raise RunRefused(
            f"the run has {totals['failures']} failures and {totals['errors']} errors; "
            "the checklist does not quote a red run")
    return totals


def coverage_numbers(run_dir: Path) -> dict[str, float]:
    """Line coverage per file, from coverage's own XML report."""
    root = ET.parse(run_dir / "coverage.xml").getroot()
    wanted = {"src/pipe/state.py": "state.py", "src/pipe/invalidation.py": "invalidation.py"}
    found: dict[str, float] = {}
    for cls in root.iter("class"):
        name = cls.get("filename", "")
        if name in wanted:
            line_rate = float(cls.get("line-rate", "0"))
            found[wanted[name]] = round(line_rate * 100, 1)
    missing = sorted(set(wanted.values()) - set(found))
    if missing:
        raise RunRefused(f"the coverage XML has no line rate for {', '.join(missing)}")
    return found


def mutation_numbers(run_dir: Path, record: dict[str, Any]) -> dict[str, dict[str, int]]:
    """Per-mutant counts for every module the run mutated, from that run's own records."""
    out: dict[str, dict[str, int]] = {}
    for module, item in record.get("mutations", {}).items():
        path = run_dir / item["results"]
        if not path.is_file():
            raise RunRefused(f"the run records mutation results for {module} but {path.name} is gone")
        if sha256_file(path) != item.get("results_sha256"):
            raise RunRefused(f"{path.name} was changed after the run")
        rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        counts: dict[str, int] = {"total": len(rows)}
        for row in rows:
            counts[row["status"]] = counts.get(row["status"], 0) + 1
        out[module] = counts
    return out


def junit_test_ids(run_dir: Path) -> set[str]:
    """Every test id the run's JUnit report holds, in the same form the baseline records."""
    root = ET.parse(run_dir / "junit.xml").getroot()
    return {f"{case.get('classname').replace('.', '/')}.py::{case.get('name')}"
            for case in root.iter("testcase")}


def junit_skipped_ids(run_dir: Path) -> set[str]:
    """The test ids the run's JUnit report marks skipped.

    junit_test_ids reads every testcase whatever its status, so a skipped test counts as present
    there. A substitution whose replacement was skipped is not a replacement that ran, which is
    why the check needs this set as well.
    """
    root = ET.parse(run_dir / "junit.xml").getroot()
    return {f"{case.get('classname').replace('.', '/')}.py::{case.get('name')}"
            for case in root.iter("testcase") if case.find("skipped") is not None}


def baseline_substitutions(baseline: dict[str, Any]) -> list[dict[str, str]]:
    """The declared substitutions in the baseline, each one checked for all four fields.

    A substitution records a test that was deliberately replaced. It names the old id, the new
    id, the commit that made the change and a reason; an entry that cannot name all four is
    refused here rather than read as an absence. Each entry must resolve to an ancestor of HEAD.
    The map is append-only, as ``replaced_rule``
    in the baseline says: an entry is never edited or removed, and the only way to change it is
    a new baseline revision whose diff is committed with it.
    """
    entries = baseline.get("replaced", [])
    if not isinstance(entries, list):
        raise RunRefused("the baseline's 'replaced' entry is not a list of substitutions")
    out: list[dict[str, str]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise RunRefused(f"a baseline substitution is {type(entry).__name__}, not an object")
        absent = [key for key in ("old", "new", "commit", "reason")
                  if not str(entry.get(key, "")).strip()]
        if absent:
            raise RunRefused(
                f"a baseline substitution is missing {', '.join(absent)} ({entry!r}); every entry "
                "names the old id, the new id, the commit that made the change and a reason")
        claim = {key: str(entry[key]).strip() for key in ("old", "new", "commit", "reason")}
        revision = claim["commit"]
        if re.fullmatch(r"[0-9a-fA-F]{7,40}", revision) is None:
            raise RunRefused(f"baseline substitution commit {revision!r} is not a git commit id")
        resolved = subprocess.run(["git", "rev-parse", "--verify", f"{revision}^{{commit}}"],
                                  cwd=ROOT, capture_output=True, text=True, check=False)
        if resolved.returncode:
            raise RunRefused(f"baseline substitution commit {revision!r} does not resolve in this repository")
        ancestry = subprocess.run(["git", "merge-base", "--is-ancestor", resolved.stdout.strip(), "HEAD"],
                                  cwd=ROOT, capture_output=True, text=True, check=False)
        if ancestry.returncode:
            raise RunRefused(f"baseline substitution commit {revision!r} is not provably an ancestor of HEAD")
        out.append(claim)
    for key in ("old", "new"):
        seen: set[str] = set()
        for entry in out:
            if entry[key] in seen:
                raise RunRefused(
                    f"the baseline declares {entry[key]} twice as the {key} id of a substitution")
            seen.add(entry[key])
    return out


def substitution_text(baseline: dict[str, Any]) -> str:
    """The clause the checklist writes when the baseline declares substitutions.

    Every bundle that carries the checklist carries the exception in the open: the count, both
    ids, the commit and the reason.
    """
    entries = baseline_substitutions(baseline)
    if not entries:
        return ""
    parts = [f"{entry['old']} replaced by {entry['new']} at {entry['commit']}: {entry['reason']}"
             for entry in entries]
    noun = "substitution" if len(entries) == 1 else "substitutions"
    return f"; {len(entries)} declared baseline {noun}: " + "; ".join(parts)


def check_m1_02(recorded: str, tests: dict[str, int], present: set[str],
                baseline: dict[str, Any], skipped: set[str]
                ) -> tuple[int, list[str]]:
    """M1-02 against the run's own JUnit report, not against the baseline's total (D-43).

    fixtures/m1_baseline_tests.json records the test ids the M1 baseline ran at commit
    f29112d. That inventory is what a later run must not silently lose; it is not a target
    total. The checklist reports the tests this run actually ran, and this compares that
    number, the failure count and the error count with the JUnit report, then checks that
    every baseline id is still present. A growing suite passes; a lost baseline test does not.

    A declared substitution is the one exception, and it is narrow: the old id must be gone, the
    new id must be present and must not have been skipped, and the entry must carry all four
    fields. What that trades, plainly: M1-02 verifies presence and surfaces every declared
    substitution, and the machine no longer proves the replacement is equivalent. A reader does,
    from the reason the entry carries.
    """
    problems: list[str] = []
    replaced = baseline_substitutions(baseline)
    old_ids = {entry["old"] for entry in replaced}
    new_ids = {entry["new"] for entry in replaced}
    required = (set(baseline["tests"]) - old_ids) | new_ids
    if len(required) != baseline["count"]:
        raise RunRefused(
            f"the baseline's substitutions leave {len(required)} ids a run must show, and its "
            f"count says {baseline['count']}; a substitution that changes that number moves the "
            "count in the same commit")
    missing = sorted(required - present)
    if missing:
        problems.append(
            f"MISMATCH M1-02\n  the M1 baseline is not intact: {len(missing)} of "
            f"{baseline['count']} M1 test ids are missing from the run, e.g. {missing[:3]}")
    for entry in replaced:
        if entry["new"] in skipped:
            problems.append(
                f"MISMATCH M1-02\n  the declared substitution {entry['new']} was skipped in this "
                f"run; a skipped test does not stand in for {entry['old']}")
        if entry["old"] in present:
            problems.append(
                f"MISMATCH M1-02\n  {entry['old']} is declared replaced and is still present; a "
                "replacement is not an alias, and an entry that does nothing will later be used "
                "to do something")
    expected = (f"{tests['tests']} tests ran, {tests['failures']} failed, "
                f"{tests['errors']} errored")
    if not recorded.startswith(expected):
        problems.append(
            f"MISMATCH M1-02\n  checklist: {recorded}\n  this run's JUnit report: {expected}")
    if problems:
        return 1, problems
    added = len(present - required)
    clause = ""
    if replaced:
        noun = "substitution" if len(replaced) == 1 else "substitutions"
        clause = (f"; {len(replaced)} declared baseline {noun}, each one present and not skipped")
    return 0, [
        f"M1-02: the checklist reports this run's own total ({expected}); all "
        f"{baseline['count']} baseline test ids (commit {baseline['commit']}) are present in "
        f"the run, which also holds {added} tests added since that baseline{clause}"]


def _baseline_file() -> dict[str, Any]:
    """fixtures/m1_baseline_tests.json as this tree has it, or an empty record."""
    path = ROOT / "fixtures" / "m1_baseline_tests.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def evidence(record: dict[str, Any], tests: dict[str, int], cov: dict[str, float],
             mut: dict[str, dict[str, int]], gaps: list[dict[str, Any]]) -> dict[str, str]:
    tree = expected_tree_lines(ROOT, gaps)
    written = {
        "M1-02": (f"{tests['tests']} tests ran, {tests['failures']} failed, {tests['errors']} errored, "
                  "from the JUnit report of the battery run"
                  f"{substitution_text(_baseline_file())}"),
        "M1-03": tree["M1-03"],
        "M1-08": (f"state.py {cov['state.py']:.0f}% and invalidation.py "
                  f"{cov['invalidation.py']:.0f}% line coverage, measured by the battery run"),
        "M1-12": tree["M1-12"],
    }
    if "state.py" in mut and "invalidation.py" in mut:
        state, inval = mut["state.py"], mut["invalidation.py"]
        not_mutated = [name for name in ("state.py", "invalidation.py", "runner.py")
                       if name not in mut]
        tail = ("" if not not_mutated else
                f"; {', '.join(not_mutated)} is not mutated in this run, so its score is not "
                "quoted here")
        written["M1-09"] = (
            f"state.py {state.get('killed', 0)} of {state['total']} mutants killed, "
            f"invalidation.py {inval.get('killed', 0)} of {inval['total']}, from the battery "
            f"run's per-mutant records{tail}")
    return written



def runner_blob() -> str:
    """The blob hash of the runner the pipeline runs, which is what a sweep is a sweep of."""
    finished = subprocess.run(["git", "hash-object", "src/pipe/runner.py"], cwd=ROOT,
                              capture_output=True, text=True, check=False)
    return finished.stdout.strip()


def runner_sweep(tree_sha256: str) -> dict[str, Any] | None:
    """The runner.py sweep, if one was recorded for this exact tree (M1-09).

    The battery run mutates state.py and invalidation.py because those sweeps are quick.
    runner.py is swept separately, in shards, and its summary carries the tree hash it ran
    on: a summary from another tree is refused here rather than quoted as if it were this
    tree's measurement.
    """
    path = ROOT / "var" / "delta" / "evidence" / "runner-sweep-summary.json"
    if not path.exists():
        return None
    summary = json.loads(path.read_text(encoding="utf-8"))
    if summary.get("tree_sha256") == tree_sha256:
        return summary
    # The tree hash moves whenever anything in the tree changes, including this checklist,
    # so a sweep of runner.py is matched on the runner's own blob: same bytes, same sweep.
    if summary.get("runner_blob") and summary["runner_blob"] == runner_blob():
        return summary
    return None


def apply_evidence(checklist: list[dict[str, Any]], written: dict[str, str],
                   unmeasured: dict[str, str],
                   done: set[str] | None = None) -> list[dict[str, Any]]:
    for item in checklist:
        if item["id"] in written:
            item["evidence"] = written[item["id"]]
            item["reason"] = ""
            if done and item["id"] in done:
                item["status"] = "done"
        elif item["id"] in unmeasured:
            item["reason"] = unmeasured[item["id"]]
    return checklist


def main() -> int:
    parser = argparse.ArgumentParser(description="write the M1 checklist evidence from one run")
    parser.add_argument(
        "--run",
        default=None,
        help="a run directory under var/runs; the default is the run that "
             "var/delta/checklist-run.txt names, and a missing, malformed or "
             "unresolvable pointer is a refusal, never a fallback to another run",
    )
    parser.add_argument("--dry-run", action="store_true", help="print the evidence without writing it")
    parser.add_argument("--check", action="store_true",
                        help="compare the committed checklist against this run and write nothing")
    parser.add_argument("--inventory", action="store_true",
                        help="write the checklist lines that come from this tree (the migration "
                             "range and the gate gaps) from the inventory alone, reading no run; "
                             "this is the step that runs before the suite that validates it")
    parser.add_argument("--check-inventory", action="store_true",
                        help="validate the committed checklist's tree-derived lines against this "
                             "tree's inventory and write nothing; reads no run, so it can run "
                             "before the suite and before any battery exists")
    args = parser.parse_args()

    checklist_path = ROOT / "fixtures" / "m1_checklist.json"
    if args.inventory or args.check_inventory:
        gaps = json.loads((ROOT / "fixtures" / "catalog.json").read_text(
            encoding="utf-8"))["gate_gaps"]
        try:
            expected = expected_tree_lines(ROOT, gaps)
        except (RunRefused, InventoryError) as refusal:
            print(f"REFUSED: {refusal}", file=sys.stderr)
            return 2
        if args.inventory:
            checklist = json.loads(checklist_path.read_text(encoding="utf-8"))
            checklist_path.write_text(
                json.dumps(apply_evidence(checklist, expected, {}), indent=2) + "\n",
                encoding="utf-8")
            for key, text in expected.items():
                print(f"{key}: {text}")
            print(f"wrote the tree-derived lines of "
                  f"{checklist_path.relative_to(ROOT)} from this tree's inventory; no run was "
                  "read and none was needed")
            return 0
        committed = {item["id"]: item.get("evidence", "") for item in
                     json.loads(checklist_path.read_text(encoding="utf-8"))}
        stale = stale_lines(committed, expected)
        for key, (have, measured) in stale.items():
            print(f"MISMATCH {key}\n  checklist: {have}\n  this tree: {measured}", file=sys.stderr)
        if stale:
            print(f"FAIL: {len(stale)} tree-derived checklist line(s) disagree with this tree; "
                  "run scripts/m1_checklist_evidence.py --inventory", file=sys.stderr)
            return 1
        print("OK: the committed checklist's tree-derived lines match this tree "
              f"({expected['M1-03']}; {expected['M1-12']})")
        return 0

    tree = source_tree(ROOT)
    tree_sha256 = tree["tree_sha256"]
    try:
        run_dir = Path(args.run) if args.run else resolve_pointer(ROOT)
        record = load_run(run_dir, tree_sha256, tree["definition"])
        tests = junit_numbers(run_dir)
        cov = coverage_numbers(run_dir)
        mut = mutation_numbers(run_dir, record)
    except RunRefused as refusal:
        print(f"REFUSED: {refusal}", file=sys.stderr)
        return 2

    catalog = json.loads((ROOT / "fixtures" / "catalog.json").read_text(encoding="utf-8"))
    try:
        written = evidence(record, tests, cov, mut, catalog["gate_gaps"])
    except InventoryError as refusal:
        print(f"REFUSED: {refusal}", file=sys.stderr)
        return 2
    done: set[str] = set()
    sweep = runner_sweep(tree_sha256)
    if sweep is not None and "M1-09" in written:
        written["M1-09"] = written["M1-09"].split("; runner.py is not mutated")[0]
        written["M1-09"] += (
            f"; runner.py {sweep['killed']} of {sweep['total']} mutants killed in {sweep['shards']} "
            f"shards, matched on runner.py's own blob ({sweep['runner_blob'][:12]}), "
            f"{sweep['equivalent']} documented equivalent, "
            f"{sweep['survivors']} survivors")
        done.add("M1-09")
    unmeasured = {}
    if "M1-09" not in written:
        unmeasured["M1-09"] = (
            "this run did not mutate state.py and invalidation.py; run "
            "scripts/m1_battery_run.py with --mutations state.py invalidation.py")

    checklist_path = ROOT / "fixtures" / "m1_checklist.json"
    checklist = json.loads(checklist_path.read_text(encoding="utf-8"))
    if args.check:
        committed = {item["id"]: item.get("evidence", "") for item in checklist}
        # D-43: the baseline inventory is not a target total. The checklist says what actually
        # ran; this checks that statement against the run's own JUnit report and checks that no
        # baseline test id was silently lost. It never requires the total to equal the baseline
        # count, which is why a growing suite passes.
        baseline = _baseline_file()
        present = junit_test_ids(run_dir)
        skipped = junit_skipped_ids(run_dir)
        try:
            code, messages = check_m1_02(committed.get("M1-02", ""), tests, present, baseline,
                                         skipped)
        except RunRefused as refusal:
            print(f"REFUSED: {refusal}", file=sys.stderr)
            return 2
        for message in messages:
            print(message, file=sys.stderr if code else sys.stdout)
        if code:
            return 1
        written.pop("M1-02", None)
        wrong = {key: (committed.get(key, ""), text) for key, text in written.items()
                 if committed.get(key, "") != text}
        for key, (have, measured) in wrong.items():
            print(f"MISMATCH {key}\n  checklist: {have}\n  this run:  {measured}", file=sys.stderr)
        if wrong:
            print(f"FAIL: {len(wrong)} checklist line(s) disagree with run {record['run_id']}",
                  file=sys.stderr)
            return 1
        print(f"OK: the committed checklist says what run {record['run_id']} measured "
              f"(digest definition {tree['definition']})")
        return 0

    checklist = apply_evidence(checklist, written, unmeasured, done)
    for key, text in written.items():
        print(f"{key}: {text}")
    for key, text in unmeasured.items():
        print(f"{key}: (not measured) {text}")
    if args.dry_run:
        return 0
    checklist_path.write_text(json.dumps(checklist, indent=2) + "\n", encoding="utf-8")
    # the run the checklist was written from, kept beside the run and outside the tree, so a
    # later reader (and the test that checks this) knows which run to compare against without
    # the checklist having to name a run it cannot contain
    (ROOT / "var" / "delta" / "checklist-run.txt").write_text(run_dir.name + "\n", encoding="utf-8")
    print(f"wrote {checklist_path.relative_to(ROOT)} from run {record['run_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
