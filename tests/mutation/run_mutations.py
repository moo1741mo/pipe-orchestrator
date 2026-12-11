#!/usr/bin/env python3
"""Automated mutation testing over the state machine, invalidation and the runner.

What changed in round 4 (M1 review D-02), and why each change matters:

* Mutants are applied at the AST node's own byte span. Round 3 replaced the first
  matching text in the file, so five pairs of identical lines meant the second line of
  each pair was never mutated and integer mutants hit whichever digit came first.
  Here the span comes from ``lineno/col_offset/end_lineno/end_col_offset`` and the
  applied text is read back from the mutated file before the tests run.
* A mutant is killed only when a test actually failed. Round 3 counted any non-zero
  pytest exit, which made a syntax error or a collection failure look like a kill.
  The harness reads the JUnit report: a real failing test is a kill, a collection
  error is reported as ``invalid`` and is not a kill.
* Nothing is hard-coded: totals, survivors, timeouts and the score are counted from
  the records. Round 3 printed "timed out: 0; not run: 0" as a literal string.
* ``--self-test`` plants one mutant that must survive (a docstring change) and one
  that must be killed (a comparison the tests cover), and fails if the harness gets
  either wrong.

    python3 tests/mutation/run_mutations.py --fresh
    python3 tests/mutation/run_mutations.py --self-test

Exit code is 0 only when every generated mutant was killed.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

TARGETS = {
    # The ordering correction's own module: the rules that make the migration inventory
    # authoritative. Every mutant here is a rule the tests must notice, so the kill suite is the
    # module's own test file plus the writer's, which is where the generated pointer is checked.
    "migration_inventory.py": ("tests/test_migration_inventory.py",
                               "tests/test_checklist_evidence.py"),
    "state.py": ("tests/test_state_guards.py", "tests/test_rounds.py",
                 "tests/test_takeover.py"),
    "invalidation.py": ("tests/test_state_guards.py",),
    # runner.py is exercised by the paper run too, but the whole paper suite is slower than
    # the per-mutant budget, so the kill tests here are the suites that drive runner's own
    # paths: the state/artifact suites, the routing suite, the invariants (which run the
    # author path end to end), and the M2 step-6 suites that exercise the packed prompt, the
    # reduction, the classification boundary and the persisted retry count. What is left out
    # is the paper run itself; the reduction is recorded in the gate's version reason and in
    # the step-6 sweep summary.
    # D-46: the step 7 capacity suites are in this list because they are the tests that pin
    # _capacity_park's payload and the resume edge's re-check. Without them the runner sweep
    # was blind to both: "parked": True could be flipped and "park is not None" could be
    # inverted without a single test noticing, which is how those two mutants survived.
    "runner.py": ("tests/test_state_and_artifacts.py", "tests/test_rounds.py",
                 "tests/test_m2_step5_routing.py", "tests/test_db_and_invariants.py",
                 "tests/test_m2_step6_prompt_budget.py", "tests/test_m2_step6_reduced_run.py",
                 "tests/test_m2_step6_chaos_through_the_paths.py",
                 "tests/test_m2_step6_classification_boundary.py",
                 "tests/test_m2_step6_retry_persistence.py",
                 "tests/test_m2_step7_capacity.py"),
}

# Mutants that cannot be killed because they do not change behaviour, with the reason.
# They are reported as equivalent, not as survivors: an equivalent mutant is a fact about
# the code, and counting it as a gap would be dishonest in the other direction.
# D-35: every entry needs a reason, and the entry must exist in the plan. The single
# round-4 entry (a hash slice length in an error message) is gone: it changed observable
# text, so it was a survivor the tests simply did not pin, and
# tests/test_state_guards.py::test_the_approval_refusal_quotes_twelve_characters_of_the_bundle_hash
# now pins it.
EQUIVALENT: dict[str, str] = {
    # D-33. The defect change log is inserted into a jsonb column, and jsonb does not keep key
    # order: it parses the document and stores it in its own normal form, so sorting the keys
    # before the insert changes no stored value and nothing a read can tell apart.
    #
    # The key is where the sweep measured this mutant, re-pointed by hand once when a function was
    # inserted above it. The claim itself is the context line in EQUIVALENT_CONTEXT, which is what
    # resolves it now: the same mutant, the same verdict, and a line that moves keeps its claim
    # instead of needing another hand re-point.
    "runner.py:constant:L379:C99":
        "the entry is inserted into a jsonb column, which normalises key order, "
        "so sort_keys=True and sort_keys=False store the same value",
}


# The source line each claim is about. A claim is keyed by line and column, and any insertion above
# it moves the key, so the claim is resolved by this line instead: a line that moves keeps its
# claim, and a line that changes or disappears expires loudly rather than quietly excusing whatever
# now sits at that coordinate. The key is where the sweep measured it.
EQUIVALENT_CONTEXT: dict[str, str] = {
    "runner.py:constant:L379:C99": 'if key != "id"}, sort_keys=True',
}


def resolve_equivalents(module: str, source: str, mutants: list[dict]) -> dict[str, str]:
    """The equivalence claim each mutant in this plan carries, keyed by the name it has now (D-33).

    An entry whose recorded coordinate still names a mutant in the plan resolves to itself. One
    whose coordinate has moved resolves by the source line it names, and only when exactly one
    mutant in the plan sits on that line. One whose line is gone or ambiguous does not resolve at
    all, and the sweep refuses to score rather than treating the mutant as a survivor or as
    equivalent.
    """
    lines = source.splitlines()
    names = {mutant["name"] for mutant in mutants}
    resolved: dict[str, str] = {}
    for name, reason in EQUIVALENT.items():
        if not name.startswith(f"{module}:"):
            continue
        if name in names:
            resolved[name] = reason
            continue
        context = EQUIVALENT_CONTEXT.get(name, "")
        if not context:
            continue
        label = name.split(":")[1]
        matches = []
        for mutant in mutants:
            line_no = source[:mutant["start"]].count("\n")
            if (mutant["label"] == label and 0 <= line_no < len(lines)
                    and context in lines[line_no]):
                matches.append(mutant["name"])
        if len(matches) == 1:
            resolved[matches[0]] = reason
    return resolved


COMPARE_SWAPS = {
    ast.Gt: ast.LtE, ast.GtE: ast.Lt, ast.Lt: ast.GtE, ast.LtE: ast.Gt,
    ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.In: ast.NotIn, ast.NotIn: ast.In,
    ast.Is: ast.IsNot, ast.IsNot: ast.Is,
}
OP_TEXT = {ast.Gt: ">", ast.GtE: ">=", ast.Lt: "<", ast.LtE: "<=", ast.Eq: "==",
           ast.NotEq: "!=", ast.In: "in", ast.NotIn: "not in", ast.Is: "is", ast.IsNot: "is not"}


def line_offsets(source: str) -> list[int]:
    offsets = [0]
    for line in source.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    return offsets


def span(source: str, node: ast.AST) -> tuple[int, int]:
    offsets = line_offsets(source)
    start = offsets[node.lineno - 1] + node.col_offset
    end = offsets[node.end_lineno - 1] + node.end_col_offset  # type: ignore[attr-defined]
    return start, end


def _mutant(file: str, source: str, node: ast.AST, replacement: str, label: str) -> dict:
    start, end = span(source, node)
    old = source[start:end]
    return {"name": f"{file}:{label}:L{node.lineno}:C{node.col_offset}",  # type: ignore[attr-defined]
            "file": file, "label": label, "start": start, "end": end,
            "old": old, "new": replacement}


def mutants_for(file: str, source: str) -> list[dict]:
    """Every comparison, boolean operator, negation, boolean and integer constant."""
    tree = ast.parse(source)
    out: list[dict] = []
    seen: set[tuple[int, int, str]] = set()
    for node in ast.walk(tree):
        candidates: list[tuple[ast.AST, str, str]] = []
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            swap = COMPARE_SWAPS.get(type(node.ops[0]))
            if swap is not None:
                left = ast.get_source_segment(source, node.left) or ""
                right = ast.get_source_segment(source, node.comparators[0]) or ""
                candidates.append((node, f"{left} {OP_TEXT[swap]} {right}", "comparison"))
        elif isinstance(node, ast.BoolOp):
            word = "or" if isinstance(node.op, ast.And) else "and"
            parts = [ast.get_source_segment(source, value) or "" for value in node.values]
            candidates.append((node, f" {word} ".join(parts), "boolean"))
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            candidates.append((node, ast.get_source_segment(source, node.operand) or "True", "negation"))
        elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
            candidates.append((node, "False" if node.value else "True", "constant"))
        elif isinstance(node, ast.Constant) and isinstance(node.value, int):
            candidates.append((node, str(node.value + 1), "integer"))
        for target, replacement, label in candidates:
            key = (getattr(target, "lineno", 0), getattr(target, "col_offset", 0), label)
            if key in seen:
                continue
            mutant = _mutant(file, source, target, replacement, label)
            if mutant["old"] == mutant["new"] or not mutant["old"]:
                continue
            seen.add(key)
            out.append(mutant)
    return out


def apply_mutant(path: Path, source: str, mutant: dict) -> str:
    """Write the mutant at its span and read it back; raise if the write is not exact."""
    mutated = source[: mutant["start"]] + mutant["new"] + source[mutant["end"]:]
    if mutated == source:
        raise RuntimeError(f"{mutant['name']}: mutation did not change the file")
    if mutated[mutant["start"]: mutant["start"] + len(mutant["new"])] != mutant["new"]:
        raise RuntimeError(f"{mutant['name']}: mutation is not at the recorded span")
    ast.parse(mutated)  # a mutant that does not parse is a harness bug, not a survivor
    path.write_text(mutated)
    if path.read_text() != mutated:
        raise RuntimeError(f"{mutant['name']}: the mutated file did not read back")
    return mutated


def failing_test_ids(junit: Path) -> list[str]:
    """The tests that actually failed, so a kill names its judge instead of only its verdict."""
    if not junit.exists():
        return []
    try:
        root = ET.parse(junit).getroot()
    except ET.ParseError:
        return []
    ids: list[str] = []
    for case in root.iter("testcase"):
        if case.find("failure") is None and case.find("error") is None:
            continue
        classname = (case.get("classname") or "").strip()
        if not classname:
            continue
        ids.append(f"{classname}::{case.get('name') or ''}")
    return sorted(ids)


def classify(junit: Path) -> str:
    """killed | survived | invalid, from the JUnit report of one mutant run."""
    if not junit.exists():
        return "invalid"
    root = ET.parse(junit).getroot()
    failures = 0
    collection_errors = 0
    for case in root.iter("testcase"):
        bad = case.find("failure") is not None or case.find("error") is not None
        if not bad:
            continue
        if (case.get("classname") or "").strip() == "":
            collection_errors += 1
        else:
            failures += 1
    if failures:
        return "killed"
    if collection_errors:
        return "invalid"
    return "survived"


def run_tests(env: dict[str, str], tests: tuple[str, ...], junit: Path) -> int:
    if junit.exists():
        junit.unlink()
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider",
         "-o", "pythonpath=", f"--junitxml={junit}", *tests],
        cwd=ROOT, capture_output=True, text=True, env=env, timeout=600)
    return proc.returncode


def run_mutant(package: Path, mutant: dict, env: dict[str, str], workdir: Path) -> dict:
    target = package / "pipe" / mutant["file"]
    original = target.read_text()
    record = {key: mutant[key] for key in ("name", "file", "label", "start", "end", "old", "new")}
    try:
        apply_mutant(target, original, mutant)
        junit = workdir / "mutant.xml"
        code = run_tests(env, TARGETS[mutant["file"]], junit)
        status = classify(junit)
        if code != 0 and status == "survived":
            # a non-zero exit with no failing test is a harness-level failure, not a kill
            status = "invalid"
        if status == "killed":
            # the same junit classify() just read, so the judge cannot drift from the verdict
            record["killed_by"] = failing_test_ids(junit)
            if not record["killed_by"]:
                # a kill with no judge is not a result: it becomes invalid rather than an empty list
                raise RuntimeError(f"{mutant['name']}: killed, but its junit named no failing test")
    except subprocess.TimeoutExpired:
        status = "timed_out"
    except Exception as error:
        record["error"] = str(error)
        status = "invalid"
    finally:
        target.write_text(original)
    record["status"] = status
    return record


def tree_binding(root: Path) -> tuple[str, str]:
    """The tree digest and commit this run is bound to, defined the way the battery defines them.

    The digest is sha256 over ``git ls-tree -r --full-tree <commit>``, the same definition
    ``scripts/inspect_call_paths.py`` and the battery records use, so a record line and the
    battery it belongs to name the same tree by the same number. A file inside the tree never
    carries a run id or a tree hash; this is the record beside the bytes, and the binding travels
    with each line so a line copied out of the file still says which tree it came from.
    """
    commit = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                            capture_output=True, text=True, check=True).stdout.strip()
    listing = subprocess.run(["git", "-C", str(root), "ls-tree", "-r", "--full-tree", commit],
                             capture_output=True, text=True, check=True).stdout
    return hashlib.sha256(listing.encode()).hexdigest(), commit


def summary(records: list[dict]) -> tuple[int, dict[str, int]]:
    counts: dict[str, int] = {}
    for record in records:
        counts[record["status"]] = counts.get(record["status"], 0) + 1
    return len(records), counts


def report(records: list[dict], *, generated: int | None = None, shard: str = "all") -> int:
    total, counts = summary(records)
    if generated is not None and total != generated:
        # D-33: a truncated run is not a result. Round 4 counted only the mutants it ran,
        # so --limit or --max-seconds ended with exit 0 and a perfect score.
        print(f"INCOMPLETE: {total} of {generated} mutants ran (shard {shard}); a partial run is "
              "not a score")
        return 1
    killed = counts.get("killed", 0)
    # An equivalent mutant cannot be killed: the change does not alter behaviour, and the
    # reason for each one is written down in EQUIVALENT. Counting them in the denominator
    # would put a ceiling below 100% that no test could ever lift, so they are reported
    # separately and left out of the score.
    equivalent = counts.get("equivalent", 0)
    live = total - equivalent
    score = 100.0 * killed / live if live else 0.0
    print(f"mutants generated {total}; statuses {json.dumps(counts, sort_keys=True)}; "
          f"{equivalent} equivalent excluded; score {score:.1f}% of {live} live mutants")
    by_label: dict[str, list[int]] = {}
    by_file: dict[str, list[int]] = {}
    for record in records:
        for table, key in ((by_label, record["label"]), (by_file, record["file"])):
            entry = table.setdefault(key, [0, 0])
            entry[0] += 1
            if record["status"] == "killed":
                entry[1] += 1
    for label in sorted(by_label):
        total_l, dead = by_label[label]
        print(f"  class {label:<11} {dead}/{total_l} killed")
    for name in sorted(by_file):
        total_f, dead = by_file[name]
        print(f"  module {name:<18} {dead}/{total_f} killed")
    print("per-mutant results:")
    for record in sorted(records, key=lambda row: row["name"]):
        print(f"  {record['status']:<9} {record['name']:<42} offset {record['start']:>6} "
              f"{record['old'][:36]!r} -> {record['new'][:36]!r}")
    bad = {key: value for key, value in counts.items() if key not in ("killed", "equivalent")}
    return 0 if not bad else 1


def equivalent_problems(names: set[str], module: str | None, sharded: bool,
                        equivalent: dict[str, str] | None = None) -> list[str]:
    """What is wrong with the EQUIVALENT entries this sweep is responsible for (D-35, D-45).

    An entry lifts a mutant out of the score, so every entry must carry a written reason and
    must name a mutant this run actually generated. A sweep of one module is responsible for
    that module's entries only: an entry for another module belongs to that module's sweep,
    and refusing every ``--module`` run because of it made the D-45 check unusable the moment
    one module carried an entry. A shard cannot see the rest of its module's plan, so it
    cannot judge an entry that is not in its own slice.
    """
    table = EQUIVALENT if equivalent is None else equivalent
    mine = {name: reason for name, reason in table.items()
            if module is None or name.startswith(f"{module}:")}
    problems: list[str] = []
    empty = sorted(name for name, reason in mine.items() if not reason.strip())
    if empty:
        problems.append(f"empty reason for {empty}")
    if not sharded:
        unknown = sorted(name for name in mine if name not in names)
        if unknown:
            problems.append(f"not in this plan {unknown}")
    return problems


def child_env(package: Path, workdir: Path) -> dict[str, str]:
    """The mutated package on PYTHONPATH, the real fixtures, throwaway state dirs.

    The copied package sits outside the repository, so every path it derives from
    ``__file__`` would point at the copy: the fixtures, the artifact store and the
    bundle directory are pointed back at the real tree (read-only) or at the workdir
    (writable), so a mutant run never writes into the tree it is testing.
    """
    env = dict(os.environ)
    env["PYTHONPATH"] = str(package)
    env["PIPE_VAR"] = str(workdir / "var")
    env["PIPE_STORE"] = str(workdir / "store")
    env["PIPE_BUNDLES"] = str(workdir / "bundles")
    return env


def baseline(package: Path, env: dict[str, str], workdir: Path) -> list[str]:
    """The unmutated copy must pass first, or a mutant's 'kill' means nothing."""
    broken: list[str] = []
    for tests in sorted(set(TARGETS.values())):
        junit = workdir / "baseline.xml"
        code = run_tests(env, tests, junit)
        verdict = classify(junit)
        # one line per check, printed inside the loop because baseline.xml is reused and
        # overwritten: a reader of the shard record must see the baseline, not infer it from a
        # refusal that did not appear
        print(json.dumps({"baseline": {"tests": list(tests), "exit_code": code,
                                       "classify": verdict}}), flush=True)
        if code != 0 or verdict != "survived":
            broken.append(", ".join(tests))
    return broken


def start_postgres(workdir: Path) -> str:
    existing = os.environ.get("PIPE_TEST_DSN")
    if existing:
        return existing
    import pgserver

    return str(pgserver.get_server(str(workdir / "pg")).get_uri())


def self_test(workdir: Path, package: Path, env: dict[str, str]) -> int:
    """A planted survivor must survive, and a real mutant must be killed."""
    source = (package / "pipe" / "state.py").read_text()
    tree = ast.parse(source)
    first = tree.body[0]
    if not (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)):
        print("SELFTEST FAIL: state.py has no module docstring to plant a survivor in")
        return 1
    survivor = _mutant("state.py", source, first.value,
                       repr("Mutated module docstring: behaviour unchanged."), "planted-survivor")
    killed_candidates = [m for m in mutants_for("state.py", source) if m["label"] == "comparison"]
    if not killed_candidates:
        print("SELFTEST FAIL: no comparison mutant to check the kill path with")
        return 1
    killer = dict(killed_candidates[0])
    killer["name"] = killer["name"].replace("comparison", "planted-kill", 1)
    killer["label"] = "planted-kill"
    survivor_record = run_mutant(package, survivor, env, workdir)
    killer_record = run_mutant(package, killer, env, workdir)
    print(f"planted survivor ({survivor['name']}): {survivor_record['status']}")
    print(f"planted kill     ({killer['name']}): {killer_record['status']}")
    ok = survivor_record["status"] == "survived" and killer_record["status"] == "killed"
    print("SELFTEST PASS: the harness reports a survivor as a survivor and a kill as a kill"
          if ok else "SELFTEST FAIL: the harness misclassified a planted mutant")
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", default=None, help="write the per-mutant records here")
    parser.add_argument("--fresh", action="store_true", help="ignore any earlier results file")
    parser.add_argument("--max-seconds", type=int, default=0, help="stop after this long (0 = no limit)")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--limit", type=int, default=0, help="only the first N mutants (a quick loop)")
    parser.add_argument("--module", default=None,
                        help="mutate one module only (state.py, invalidation.py, runner.py); "
                             "the gate runs one module per gate so each fits a single command")
    parser.add_argument("--shard", default=None, metavar="I/N",
                        help="run only shard I of N (1-based). A shard is a fixed slice of the "
                             "module's mutants, so the shards together are the whole set and each "
                             "one fits a single command (D-33)")
    options = parser.parse_args()

    workdir = Path(tempfile.mkdtemp(prefix="pipe-mutants-"))
    package = workdir / "src"
    shutil.copytree(ROOT / "src", package, ignore=shutil.ignore_patterns("__pycache__"))
    # The package derives its root from __file__, so the copy needs the migrations and
    # fixtures beside it or it would migrate nothing and seed nothing.
    shutil.copytree(ROOT / "migrations", workdir / "migrations")
    shutil.copytree(ROOT / "fixtures", workdir / "fixtures")
    # The terms rows a seed writes are bound to the record they cite: the commit that carries it and
    # the sha256 of its bytes. So the copy needs the records, and a commit, or the seed cannot bind a
    # row and every test that seeds fails on a tree that is not a checkout.
    shutil.copytree(ROOT / "docs", workdir / "docs")
    for args in (("init", "-q"), ("add", "-A"),
                 ("-c", "user.email=mutation-harness@example.invalid",
                  "-c", "user.name=mutation harness", "commit", "-q", "-m", "the copied tree")):
        subprocess.run(["git", "-C", str(workdir), *args], check=True, capture_output=True)
    dsn = start_postgres(workdir)
    env = child_env(package, workdir)
    env["PIPE_TEST_DSN"] = dsn

    broken = baseline(package, env, workdir)
    if broken:
        print(f"HARNESS BROKEN: the unmutated copy fails {broken}; no mutant result is meaningful")
        shutil.rmtree(workdir, ignore_errors=True)
        return 2

    if options.self_test:
        try:
            return self_test(workdir, package, env)
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    records: list[dict] = []
    plan: list[dict] = []
    sources: dict[str, str] = {}
    targets = [options.module] if options.module else list(TARGETS)
    if options.module and options.module not in TARGETS:
        print(f"unknown module {options.module!r}; choose from {sorted(TARGETS)}")
        return 2
    for file in targets:
        source = (package / "pipe" / file).read_text()
        sources[file] = source
        plan.extend(mutants_for(file, source))
    print(f"mutants generated: {len(plan)} over {len(targets)} modules ({', '.join(targets)})")
    for name in targets:
        # the kill set is a named list of test files, so it goes in the record as one
        print(json.dumps({"targets": {"module": name, "tests": list(TARGETS[name])}}), flush=True)
    shard_label = "all"
    if options.shard:
        try:
            index_text, total_text = options.shard.split("/")
            index, total = int(index_text), int(total_text)
        except ValueError:
            print(f"--shard wants I/N, for example 2/8; got {options.shard!r}")
            return 2
        if not (1 <= index <= total):
            print(f"--shard {options.shard}: I must be between 1 and N")
            return 2
        whole = len(plan)
        plan = [mutant for position, mutant in enumerate(plan) if position % total == index - 1]
        shard_label = f"{index}/{total}"
        print(f"shard {index}/{total}: {len(plan)} of {whole} mutants")
    # An equivalence claim is about code, not about a coordinate, so it is resolved by the line it
    # names before anything is scored: a line that moved keeps its claim, and a line that changed or
    # vanished refuses the sweep instead of quietly excusing a mutant.
    claims: dict[str, str] = {}
    for file in targets:
        claims.update(resolve_equivalents(file, sources[file],
                                          [m for m in plan if m["file"] == file]))
    expired = [] if options.shard else sorted(
        name for name in EQUIVALENT
        if (options.module is None or name.startswith(f"{options.module}:"))
        and name not in claims)
    if expired:
        print("EQUIVALENT is not justified: " + ", ".join(expired) +
              " no longer resolve: the line they name has changed or gone")
        return 2
    names = set(claims)
    problems = equivalent_problems(names, options.module, sharded=bool(options.shard),
                                   equivalent=claims)
    if problems:
        print("EQUIVALENT is not justified: " + "; ".join(problems))
        return 2
    started = time.monotonic()
    tree_sha256, commit = tree_binding(ROOT)
    results_path = Path(options.results) if options.results else None
    if results_path is not None:
        results_path.parent.mkdir(parents=True, exist_ok=True)
        if options.fresh or not results_path.exists():
            results_path.write_text("")

    def write(record: dict) -> None:
        # written per mutant, not once at the end: a sweep that is cut short by a wall clock must
        # still leave the mutants it finished, each line carrying the tree it came from
        record["tree_sha256"] = tree_sha256
        record["commit"] = commit
        if results_path is not None:
            with results_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record) + "\n")

    for mutant in plan:
        if options.limit and len(records) >= options.limit:
            break
        if options.max_seconds and time.monotonic() - started > options.max_seconds:
            print(f"stopping after {options.max_seconds}s; the run is incomplete")
            break
        if mutant["name"] in claims:
            record = {"name": mutant["name"], "status": "equivalent",
                      "reason": claims[mutant["name"]], "duration_ms": 0,
                      "label": mutant["label"], "file": mutant["file"],
                      "start": mutant["start"], "old": mutant["old"], "new": mutant["new"]}
            print(f"{record['status']:<9} {record['name']}", flush=True)
            records.append(record)
            write(record)
            continue
        record = run_mutant(package, mutant, env, workdir)
        records.append(record)
        write(record)
        print(f"{record['status']:<9} {record['name']}", flush=True)
    print(f"elapsed {time.monotonic() - started:.0f}s")
    status = report(records, generated=len(plan), shard=shard_label)
    shutil.rmtree(workdir, ignore_errors=True)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
