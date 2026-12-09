#!/usr/bin/env python3
"""Run the M1 battery once, on one named tree, and keep the files the checklist reads (D-36).

A gate run is only evidence if the numbers it produces can be tied to the tree they were
produced on. This script does the whole run in one directory:

    var/runs/<run id>/
        run.json        the tree hash, the commit, the command, the tool versions, the exit
                        code, the duration, and the sha256 of every file the run produced;
                        written as status "interrupted" before anything is measured and
                        replaced with status "complete" at the end, so a killed attempt leaves
                        a record that says so rather than no record
        junit.xml       pytest's own report
        coverage.xml    coverage's XML report
        coverage.json   coverage's JSON report
        *.jsonl         the per-mutant records, when --mutations is asked for
        mutation-<module>-shard-<i>of<N>/
                        one retained run per mutation shard: shard.json (module, shard, mutant
                        ids, exit status, timings, survivors), the shard's own jsonl and log

The tree hash is the same one the bundle uses (``selfbundle.source_tree``), so a run
directory from another tree is detectable: ``m1_checklist_evidence.py`` refuses one.
Nothing here rewrites a result by hand; a number that is not in the run directory is not
written into the checklist.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pipe.selfbundle import source_tree  # noqa: E402


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tool_versions() -> dict[str, str]:
    versions = {"python": sys.version.split()[0]}
    for module, key in (("pytest", "pytest"), ("pytest_cov", "pytest-cov"), ("coverage", "coverage")):
        try:
            imported = __import__(module)
            versions[key] = getattr(imported, "__version__", "unknown")
        except ImportError:
            versions[key] = "not installed"
    return versions


def run_dir_for(label: str, tree_sha256: str) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return ROOT / "var" / "runs" / f"{stamp}-{label}-{tree_sha256[:8]}"


def _measured(command: list[str], log_path: Path,
              env: dict[str, str] | None = None) -> dict[str, Any]:
    """Run one command, keep its whole output beside the run, and record what it measured."""
    started = time.monotonic()
    # the environment is only passed when a caller needs it: an unchanged call keeps the exact
    # signature the existing tests fake, and a coverage unit asks for its own data file
    extra = {} if env is None else {"env": {**os.environ, **env}}
    finished = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False,
                              **extra)
    duration = time.monotonic() - started
    log_path.write_text(finished.stdout + finished.stderr, encoding="utf-8")
    return {
        "command": " ".join(command),
        "exit_code": finished.returncode,
        "duration_s": round(duration, 1),
        "stdout_tail": finished.stdout.strip().splitlines()[-1] if finished.stdout.strip() else "",
    }


def _split_entry(steps: list[dict[str, Any]]) -> dict[str, Any]:
    """The suite record composed from the steps measured so far, each step kept whole."""
    return {
        "command": " ; then ; ".join(step["command"] for step in steps),
        "split": True,
        "commands": steps,
        # the run is red if any command was red, and every code stays in its own step
        "exit_code": next((step["exit_code"] for step in steps if step["exit_code"]), 0),
        "duration_s": round(sum(step["duration_s"] for step in steps), 1),
        "stdout_tail": next((step["stdout_tail"] for step in steps if step["exit_code"]),
                            steps[-1]["stdout_tail"] if steps else ""),
    }


CHUNK_PLAN = Path("var") / "phase-b" / "run" / "split.json"


def _chunk_plan() -> list[tuple[str, list[str]]]:
    """The fixed chunk split, read from the plan file the ck76 measurement used.

    Fixed file lists, not a discovery of whatever tests happen to exist: the same files are
    measured in the same command on every run, so a chunk's record can be compared with the same
    chunk's record from another tree and the chunks reconcile against the suite as a whole.
    """
    source = ROOT / CHUNK_PLAN
    if not source.is_file():
        raise SystemExit(f"REFUSED: no chunk plan at {CHUNK_PLAN.as_posix()}")
    chunks = json.loads(source.read_text(encoding="utf-8")).get("chunks") or {}
    if not chunks:
        raise SystemExit(f"REFUSED: {CHUNK_PLAN.as_posix()} lists no chunks")
    return sorted((name, list(files)) for name, files in chunks.items())


def merge_junit(run_dir: Path, chunks: list[str]) -> Path:
    """The chunk reports as one junit.xml, parsed before the run is allowed to call it written.

    The writer and the claims gate both read junit.xml, so a merge that produced something
    pytest-shaped but unparseable would fail those gates for a reason that has nothing to do with
    the tests, and it would fail late. The merged file is parsed here for that reason.
    """
    suite = ET.Element("testsuite", {"name": "merged"})
    total = failures = errors = skipped = 0
    for name in chunks:
        root = ET.parse(run_dir / f"junit-{name}.xml").getroot()
        nodes = [root] if root.tag == "testsuite" else list(root)
        for node in nodes:
            total += int(node.get("tests", 0) or 0)
            failures += int(node.get("failures", 0) or 0)
            errors += int(node.get("errors", 0) or 0)
            skipped += int(node.get("skipped", 0) or 0)
            for case in node:
                suite.append(case)
    suite.set("tests", str(total))
    suite.set("failures", str(failures))
    suite.set("errors", str(errors))
    suite.set("skipped", str(skipped))
    out = run_dir / "junit.xml"
    ET.ElementTree(suite).write(out, encoding="utf-8", xml_declaration=True)
    ET.parse(out)
    return out


def run_pytest(run_dir: Path, split: bool = False,
               persist: Any = None,
               already: list[dict[str, Any]] | None = None,
               invocation: int = 0,
               chunked: bool = False) -> dict[str, Any]:
    """The suite once, or as measured units small enough that each one finishes.

    A unit is a chunk times a purpose: one command for that chunk's JUnit report, one for its
    coverage, and a final merge. Each unit persists into run.json the moment it finishes, and a
    unit already recorded whose files still hash to the record is not measured again. That is what
    lets a suite longer than one shell command be measured across several of them with nothing
    assembled by hand, and without a killed call losing the units that did finish.
    """
    steps: list[dict[str, Any]] = list(already or [])
    chunks = _chunk_plan() if chunked else []

    def done(produces: list[str]) -> bool:
        return any(step.get("produces") == produces for step in steps)

    def record(entry: dict[str, Any], produces: list[str], chunk: str) -> None:
        steps.append({**entry, "produces": produces, "chunk": chunk, "invocation": invocation,
                      "sha256": {name: sha256_file(run_dir / name) for name in produces
                                 if (run_dir / name).is_file()}})
        if persist is not None:
            persist(_split_entry(steps))

    if chunked:
        for name, files in chunks:
            produces = [f"junit-{name}.xml"]
            if done(produces):
                continue
            command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                       f"--junitxml={run_dir / produces[0]}", *files]
            record(_measured(command, run_dir / f"pytest-junit-{name}.log"), produces, name)
        for name, files in chunks:
            produces = [f"coverage-{name}.xml", f"coverage-{name}.json"]
            if done(produces):
                continue
            command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                       "--cov=pipe",
                       f"--cov-report=xml:{run_dir / produces[0]}",
                       f"--cov-report=json:{run_dir / produces[1]}", *files]
            record(_measured(command, run_dir / f"pytest-coverage-{name}.log",
                             env={"COVERAGE_FILE": str(run_dir / f".coverage-{name}")}),
                   produces, name)
        produces = ["junit.xml", "coverage.xml", "coverage.json"]
        if not done(produces):
            merge = run_dir / "pytest-merge.log"
            data_file = run_dir / ".coverage"
            command = [sys.executable, "-m", "coverage", "combine",
                       f"--data-file={data_file}",
                       *[str(run_dir / f".coverage-{name}") for name, _ in chunks]]
            entry = _measured(command, merge)
            for _tail, args in (("coverage.xml", ["xml", "-o", str(run_dir / "coverage.xml")]),
                               ("coverage.json", ["json", "-o", str(run_dir / "coverage.json")])):
                if entry["exit_code"] == 0:
                    extra = _measured([sys.executable, "-m", "coverage", *args,
                                       f"--data-file={data_file}"], merge)
                    entry = {**entry, "exit_code": extra["exit_code"],
                             "command": entry["command"] + " ; then ; " + extra["command"],
                             "duration_s": round(entry["duration_s"] + extra["duration_s"], 1)}
            merge_junit(run_dir, [name for name, _ in chunks])
            record(entry, produces, "merge")
        entry = _split_entry(steps)
        entry["chunks"] = [name for name, _ in chunks]
        entry["unit"] = "chunk"
        return entry

    junit_command = [
        sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
        f"--junitxml={run_dir / 'junit.xml'}",
    ]
    coverage_command = [
        sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
        "--cov=pipe",
        f"--cov-report=xml:{run_dir / 'coverage.xml'}",
        f"--cov-report=json:{run_dir / 'coverage.json'}",
        "--cov-report=term-missing",
    ]
    if not split:
        entry = _measured(junit_command + coverage_command[3:], run_dir / "pytest.log")
        if persist is not None:
            persist(entry)
        return entry
    plan = [(junit_command, ["junit.xml"], "pytest-junit.log"),
            (coverage_command, ["coverage.xml", "coverage.json"], "pytest-coverage.log")]
    for command, produces, log_name in plan:
        if done(produces):
            continue
        record(_measured(command, run_dir / log_name), produces, "-")
    return _split_entry(steps)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _json_lines(log_text: str, key: str) -> list[dict]:
    """Structured lines the mutation harness prints, read back as data rather than as prose."""
    found: list[dict] = []
    for line in log_text.splitlines():
        line = line.strip()
        if not line.startswith('{"' + key + '"'):
            continue
        try:
            found.append(json.loads(line)[key])
        except (ValueError, KeyError):
            continue
    return found


def _baseline_checks(log_text: str) -> list[dict]:
    """Every baseline the harness ran before it measured, with its exit code and verdict."""
    return _json_lines(log_text, "baseline")


def _baseline_ok(checks: list[dict]) -> bool:
    """The one expression that decides whether a shard's baseline held.

    Extracted so the shard record and the test that guards it read the same rule: a change here
    changes both, and the test cannot keep asserting an older copy of it.
    """
    return bool(checks) and all(check.get("exit_code") == 0 and check.get("classify") == "survived"
                                for check in checks)


def _targets(log_text: str, module: str) -> list[str]:
    """The named test files this module's mutants are judged by, matched on the module.

    A shard log can carry more than one module's line, so the module is matched rather than the
    first line taken: one module must never be recorded with another module's kill set.
    """
    for entry in _json_lines(log_text, "targets"):
        if entry.get("module") == module:
            return list(entry.get("tests") or [])
    return []


def _status_counts(records: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for record in records:
        counts[record.get("status", "unknown")] = counts.get(record.get("status", "unknown"), 0) + 1
    return counts


def _covered_and_known(log_text: str, records: list[dict[str, Any]]) -> tuple[int, int]:
    """How many mutants this run covered, and how many the module has.

    The mutation runner prints both: ``mutants generated: N`` for the module and, for a shard,
    ``shard i/N: k of W mutants``. Read from its own output rather than counted from the results
    file, because a shard that stopped early has fewer records than mutants and that difference is
    the thing the composed record has to show.
    """
    known = None
    covered = None
    for line in log_text.splitlines():
        found = re.search(r"shard \d+/\d+: (\d+) of (\d+) mutants", line)
        if found:
            covered, known = int(found.group(1)), int(found.group(2))
            continue
        found = re.search(r"mutants generated: (\d+) over", line)
        if found and known is None:
            known = int(found.group(1))
    if covered is None:
        covered = len(records)
    if known is None:
        known = covered
    return covered, known


def _mutation_plan(module: str, shards: int) -> dict[str, list[str]]:
    """The mutant ids each shard of this module should cover, from this tree's own source.

    The plan is generated by the mutation runner's own ``mutants_for``, so a reused shard is
    checked against the mutants this tree would generate rather than against a list it wrote
    itself.
    """
    import importlib.util

    path = ROOT / "tests" / "mutation" / "run_mutations.py"
    spec = importlib.util.spec_from_file_location("pipe_run_mutations", path)
    if spec is None or spec.loader is None:  # pragma: no cover - the file is in this tree
        raise RuntimeError(f"cannot load {path}")
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    source = (ROOT / "src" / "pipe" / module).read_text(encoding="utf-8")
    names = [mutant["name"] for mutant in runner.mutants_for(module, source)]
    return {f"{index}/{shards}": [name for position, name in enumerate(names)
                                  if position % shards == index - 1]
            for index in range(1, shards + 1)}


def _reusable(prior_dirs: list[Path], module: str, shard: str, tree_sha256: str,
              expected_ids: list[str]) -> tuple[Path, dict[str, Any]] | None:
    """A prior shard record this run may reuse, or None.

    Reuse is only ever a re-read of a completed measurement of the same thing: the record must be
    complete, have exited 0, name the same module and the same shard of the same count, have been
    measured on this same source tree, cover exactly the mutant ids this tree's plan puts in that
    shard, and its results file must still hash to what the record says. Anything else re-runs.
    """
    for prior in prior_dirs:
        for candidate in sorted(prior.glob(f"mutation-{module}-shard-*")):
            record_path = candidate / "shard.json"
            if not record_path.exists():
                continue
            record = json.loads(record_path.read_text(encoding="utf-8"))
            if record.get("module") != module or record.get("shard") != shard:
                continue
            if record.get("tree_sha256") != tree_sha256:
                continue
            if record.get("exit_code") != 0 or not record.get("complete"):
                continue
            if sorted(record.get("mutant_ids", [])) != sorted(expected_ids):
                continue
            results = candidate / str(record.get("results", ""))
            if not results.exists() or sha256_file(results) != record.get("results_sha256"):
                continue
            return candidate, record
    return None


def run_mutations(run_dir: Path, modules: list[str], shards: int = 1, *,
                  tree_sha256: str = "", commit: str = "",
                  resume_from: list[str] | None = None) -> dict[str, Any]:
    """Run the mutation suites on this same tree, sharded across commands if asked.

    Each shard is its own retained run: its own directory, its own command, its own exit status,
    its own per-mutant records, and its own record naming the module, the shard, the mutant ids it
    covered and the survivors it found. The module result is composed from those records by this
    function, never by hand, and it says how many mutants were covered out of how many the module
    has and that the survivor set is the union of the shard survivor sets. A shard that failed,
    stopped early or covered fewer mutants than the module has makes the composed module result
    red, so a partial battery cannot read as a green one.
    """
    out: dict[str, Any] = {}
    # A resume path is resolved before anything is done with it (D-FOLLOW-1). The record names a
    # prior run by its path relative to the repository, so the argument may be given either way;
    # resolving once here is what makes the relative form behave exactly like the absolute one.
    prior_dirs = [Path(raw).expanduser().resolve() for raw in (resume_from or [])]
    for module in modules:
        entries: list[dict[str, Any]] = []
        records: list[dict[str, Any]] = []
        plan = _mutation_plan(module, shards)
        canonical = _mutation_plan(module, 1)["1/1"]
        canonical_digest = hashlib.sha256("\n".join(sorted(canonical)).encode("utf-8")).hexdigest()
        for index in range(1, shards + 1):
            shard_dir = run_dir / f"mutation-{module}-shard-{index}of{shards}"
            # A shard is a unit like any other: one that finished is read back rather than run
            # again, and one a killed call left half-written is cleared and redone. Without this a
            # killed mutation window could never be resumed, because the directory it created
            # would block the next attempt for the rest of the run's life.
            if shard_dir.is_dir():
                recorded = shard_dir / "shard.json"
                if recorded.is_file():
                    entry = json.loads(recorded.read_text(encoding="utf-8"))
                    results = shard_dir / str(entry.get("results", ""))
                    if (entry.get("exit_code") == 0 and results.is_file()
                            and sha256_file(results) == entry.get("results_sha256")):
                        records.extend(_read_jsonl(results))
                        entries.append({**entry, "measured_in_this_run": False})
                        continue
                shutil.rmtree(shard_dir)
            shard_dir.mkdir(parents=True, exist_ok=False)
            results = shard_dir / f"{module}.jsonl"
            label = f"{index}/{shards}"
            reusable = _reusable(prior_dirs, module, label, tree_sha256, plan[label])
            if reusable is not None:
                prior_dir, prior = reusable
                shutil.copyfile(prior_dir / str(prior["results"]), results)
                shard_records = _read_jsonl(results)
                records.extend(shard_records)
                entry = {**prior,
                         "run_dir": str(shard_dir.relative_to(ROOT)),
                         "results": results.name,
                         "results_sha256": sha256_file(results),
                         "measured_in_this_run": False,
                         "reused_from": str(prior_dir.relative_to(ROOT)),
                         "command": f"reused from {prior_dir.relative_to(ROOT)} (measured there)"}
                (shard_dir / f"{module}.log").write_text(
                    f"reused shard {label} from {prior_dir.relative_to(ROOT)}: complete, same "
                    f"module, same shard, same mutant ids, same tree {tree_sha256}\n",
                    encoding="utf-8")
                (shard_dir / "shard.json").write_text(json.dumps(entry, indent=2) + "\n",
                                                      encoding="utf-8")
                entries.append(entry)
                continue
            command = [sys.executable, str(ROOT / "tests" / "mutation" / "run_mutations.py"),
                       "--module", module, "--fresh", "--results", str(results)]
            if shards > 1:
                command += ["--shard", f"{index}/{shards}"]
            started = time.monotonic()
            finished = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
            duration = time.monotonic() - started
            log_text = finished.stdout + finished.stderr
            (shard_dir / f"{module}.log").write_text(log_text, encoding="utf-8")
            shard_records = _read_jsonl(results)
            records.extend(shard_records)
            covered, known = _covered_and_known(log_text, shard_records)
            baseline_checks = _baseline_checks(log_text)
            entry = {
                "module": module,
                # the kill set is a subset of the suite, so the record says which subset and what
                # it scored unmutated; a reader should not have to infer either from silence
                "targets": _targets(log_text, module),
                "baseline_ok": _baseline_ok(baseline_checks),
                "baseline_checks": baseline_checks,
                "shard": f"{index}/{shards}",
                "run_dir": str(shard_dir.relative_to(ROOT)),
                "command": " ".join(command),
                "exit_code": finished.returncode,
                "duration_s": round(duration, 1),
                "known": known,
                "covered": covered,
                # a shard is complete when it ran every mutant the plan puts in that shard; the
                # module is complete when the shards together are the canonical set
                "complete": covered == len(plan[label]),
                "mutant_ids": [record["name"] for record in shard_records],
                "status_counts": _status_counts(shard_records),
                "survivors": sorted(record["name"] for record in shard_records
                                    if record.get("status") == "survived"),
                "results": results.name,
                "results_sha256": sha256_file(results) if results.exists() else "",
                "tree_sha256": tree_sha256,
                "measured_in_this_run": True,
                "reused_from": None,
                "tail": log_text.strip().splitlines()[-1] if log_text.strip() else "",
            }
            (shard_dir / "shard.json").write_text(json.dumps(entry, indent=2) + "\n", encoding="utf-8")
            entries.append(entry)

        shard_sets = {entry["shard"]: set(entry["mutant_ids"]) for entry in entries}
        union: set[str] = set().union(*shard_sets.values()) if shard_sets else set()
        survivors = sorted({name for entry in entries for name in entry["survivors"]})
        problems: list[str] = []
        for name in sorted(union):
            holders = [shard for shard, ids in shard_sets.items() if name in ids]
            if len(holders) > 1:
                problems.append(f"mutant {name} is covered by more than one shard: {holders}")
        missing = sorted(set(canonical) - union)
        extra = sorted(union - set(canonical))
        if missing:
            problems.append(f"mutants in the canonical set that no shard covered: {missing}")
        if extra:
            problems.append(f"mutants no longer in the canonical set: {extra}")
        if survivors:
            problems.append(f"survivors: {survivors}")
        for entry in entries:
            if entry["exit_code"] != 0:
                problems.append(f"shard {entry['shard']} exited {entry['exit_code']}")
            if not entry.get("complete"):
                problems.append(f"shard {entry['shard']} covered {entry['covered']} of "
                                f"{entry['known']}")
            if not entry.get("results_sha256"):
                problems.append(f"shard {entry['shard']} left no results file to read")
            if entry.get("tree_sha256") not in (None, tree_sha256):
                problems.append(f"shard {entry['shard']} was measured on another tree")
        known = len(canonical)
        covered = len(union)
        composed = run_dir / f"{module}.jsonl"
        composed.write_text(
            "".join(json.dumps(record, sort_keys=True) + "\n"
                    for record in sorted(records, key=lambda item: item["name"])),
            encoding="utf-8")
        red = bool(problems) or covered != known
        counts = _status_counts(records)
        reused_mutants = sum(len(entry["mutant_ids"]) for entry in entries
                             if not entry.get("measured_in_this_run"))
        out[module] = {
            "command": entries[0]["command"] if len(entries) == 1
            else f"{len(entries)} shards: " + " | ".join(entry["command"] for entry in entries),
            "exit_code": 1 if red else 0,
            "duration_s": round(sum(entry["duration_s"] for entry in entries), 1),
            "results": composed.name,
            "results_sha256": sha256_file(composed),
            "commit": commit,
            "tree_sha256": tree_sha256,
            "module_path": f"src/pipe/{module}",
            "known": known,
            "covered": covered,
            "complete": not problems and covered == known,
            "survivors": survivors,
            "canonical": {"count": len(canonical), "digest": canonical_digest,
                          "mutant_ids": canonical},
            "partition": [{"shard": entry["shard"], "count": len(entry["mutant_ids"]),
                           "mutant_ids": entry["mutant_ids"]} for entry in entries],
            "problems": problems,
            "status_counts": counts,
            "shards": entries,
            "measured_here": [entry["shard"] for entry in entries
                              if entry.get("measured_in_this_run")],
            "reused": [{"shard": entry["shard"], "from": entry["reused_from"]} for entry in entries
                       if not entry.get("measured_in_this_run")],
            "shard_count": len(entries),
            "tail": (f"{covered} mutants measured across {len(entries)} shards; "
                     f"{reused_mutants} mutants reused; {counts.get('killed', 0)} killed; "
                     f"{counts.get('survived', 0)} survived; "
                     f"{known - counts.get('killed', 0) - counts.get('survived', 0)} incomplete"),
        }
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="run the M1 battery once on one named tree")
    parser.add_argument("--label", default="battery", help="a short name for the run")
    parser.add_argument("--mutations", nargs="*", default=[],
                        help="modules to mutate on this same tree, e.g. state.py invalidation.py")
    parser.add_argument("--resume-from", action="append", default=[], metavar="RUN_DIR",
                        help="a prior battery run directory whose complete shard records may be "
                             "reused; a shard is reused only when its record is complete and names "
                             "the same module, the same shard, the same mutant ids and the same "
                             "source tree, and any mismatch re-runs it")
    parser.add_argument("--mutation-shards", type=int, default=1,
                        help="split each mutated module's mutants across this many shard runs, "
                             "each retained in its own directory with its own record (D-33); the "
                             "module result is composed from the shard records")
    parser.add_argument("--split-suite", action="store_true",
                        help="run the suite as two measured commands, one for the JUnit report and "
                             "one for coverage, recording both exit codes and durations; for a "
                             "suite whose single tests-and-coverage command outlasts the shell "
                             "limit the run is executed under")
    parser.add_argument("--resume-run", default=None, metavar="RUN_DIR",
                        help="continue a run directory this battery started and did not finish: "
                             "its record must say interrupted on this same tree, and a suite "
                             "command whose outputs are already recorded and still hash to what was "
                             "recorded is not run again")
    parser.add_argument("--chunked-suite", action="store_true",
                        help="measure the suite as chunk times purpose units, each persisted as it "
                             "finishes, so a suite longer than one command finishes across several")
    parser.add_argument("--skip-tests", action="store_true",
                        help="record a run whose tests were already run (junit and coverage must exist)")
    parser.add_argument("--reuse", default=None,
                        help="copy an existing run directory's junit/coverage into this run")
    args = parser.parse_args()

    # A resume path that cannot be a prior run directory is refused by name here, before a run
    # directory is made and before anything is measured, rather than as a traceback later.
    for raw in args.resume_from:
        path = Path(raw).expanduser().resolve()
        if not path.is_dir():
            print(f"REFUSED: --resume-from {raw} is not a directory ({path})")
            return 2
        if path != ROOT and ROOT not in path.parents:
            print(f"REFUSED: --resume-from {raw} resolves to {path}, which is outside the "
                  f"repository at {ROOT}; a prior run is named inside the repository, and the "
                  "shard records this run writes are named the same way")
            return 2

    tree = source_tree(ROOT)
    if args.reuse:
        earlier = json.loads((Path(args.reuse) / "run.json").read_text(encoding="utf-8"))
        if earlier.get("tree_sha256") != tree["tree_sha256"]:
            print(f"REFUSED: {Path(args.reuse).name} ran its tests on tree "
                  f"{earlier.get('tree_sha256')}, and this tree is {tree['tree_sha256']}; "
                  "run the tests again rather than adopting another tree's report")
            return 2
        if earlier.get("tests", {}).get("exit_code") != 0:
            print(f"REFUSED: {Path(args.reuse).name} has a red test run "
                  f"(exit {earlier['tests'].get('exit_code')}); a battery step does not carry a "
                  "red report forward")
            return 2
    # The checklist ordering rule: the lines that come from the tree are generated from the tree
    # before the suite that validates them runs. A stale line would make the suite red for a reason
    # no run can fix, and the writer refuses a red run, so this refuses before measuring instead of
    # producing a run that cannot be used. It needs no run, which is the whole point.
    precheck = subprocess.run(
        [sys.executable, "scripts/m1_checklist_evidence.py", "--check-inventory"],
        cwd=ROOT, capture_output=True, text=True, check=False)
    if precheck.returncode != 0:
        print("REFUSED: the committed checklist's tree-derived lines are not this tree's, so this "
              "run would be red for a reason the run cannot fix:")
        print((precheck.stderr or precheck.stdout).strip())
        print("Generate them from the tree first, commit, then run the battery:\n"
              f"  {sys.executable} scripts/m1_checklist_evidence.py --inventory")
        return 2
    resumed = bool(args.resume_run)
    if resumed:
        run_dir = Path(args.resume_run).expanduser().resolve()
        record_path = run_dir / "run.json"
        if not record_path.is_file():
            print(f"REFUSED: --resume-run {args.resume_run} has no run.json, so there is no run to "
                  "continue")
            return 2
        record = json.loads(record_path.read_text(encoding="utf-8"))
        if record.get("status") != "interrupted":
            print(f"REFUSED: --resume-run {args.resume_run} has status "
                  f"{record.get('status')!r}, not 'interrupted'; there is nothing to continue")
            return 2
        if record.get("tree_sha256") != tree["tree_sha256"]:
            print(f"REFUSED: --resume-run {args.resume_run} was measured on tree "
                  f"{record.get('tree_sha256')}, and this tree is {tree['tree_sha256']}; a run is "
                  "continued on the tree it was started on")
            return 2
        if record.get("commit") != tree["commit"]:
            print(f"REFUSED: --resume-run {args.resume_run} was started at commit "
                  f"{record.get('commit')}, and this tree is at {tree['commit']}; a run is "
                  "continued on the commit it was started on")
            return 2
        if not tree["working_tree_clean"]:
            print("REFUSED: this tree has uncommitted changes, so it is not the tree the run "
                  "started on whatever its hash says; commit or discard them first")
            return 2
        if (record.get("tests") or {}).get("split") and not args.split_suite:
            print(f"REFUSED: --resume-run {args.resume_run} was measuring the suite as two "
                  "commands; continue it with --split-suite")
            return 2
        # every invocation is named: when it started, what it was asked to do, and (written when it
        # ends) when it finished; the steps it measured are tagged with its index
        record.setdefault("invocations", []).append({
            "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "argv": [Path(sys.argv[0]).name, *sys.argv[1:]],
            "commands": [],
        })
        record["status"] = "interrupted"
        (run_dir / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    else:
        run_dir = run_dir_for(args.label, tree["tree_sha256"])
        run_dir.mkdir(parents=True, exist_ok=False)
        record = {
            "run_id": run_dir.name,
            "label": args.label,
            "tree_sha256": tree["tree_sha256"],
            "tree_definition": tree["definition"],
            "commit": tree["commit"],
            "commit_kind": tree["commit_kind"],
            "working_tree_clean": tree["working_tree_clean"],
            "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "tools": tool_versions(),
            "files": {},
        }
        # The record is written before anything is measured and replaced at the end (D-FOLLOW-2).
        # An attempt killed at the command limit therefore leaves a directory that says what it was
        # and that it was interrupted, instead of a directory with no record at all; the checklist
        # writer refuses such a directory by naming it interrupted, not as another tree's run.
        record["status"] = "interrupted"
        record["argv"] = [Path(sys.argv[0]).name, *sys.argv[1:]]
        record["invocations"] = [{
            "started_at": record["started_at"],
            "argv": record["argv"],
            "commands": [],
        }]
        (run_dir / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

    invocation_index = len(record.get("invocations", [])) - 1

    def persist_tests(partial: dict[str, Any]) -> None:
        """Keep what has been measured so far in the record, before the next command starts."""
        record["tests"] = partial
        steps = partial.get("commands")
        record["invocations"][invocation_index]["commands"] = (
            [step["command"] for step in steps
             if step.get("invocation") == invocation_index] if steps else [partial.get("command")])
        (run_dir / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

    if args.reuse:
        source = Path(args.reuse)
        for name in ("junit.xml", "coverage.xml", "coverage.json"):
            shutil.copyfile(source / name, run_dir / name)
        record["tests"] = {"command": f"reused from {source.name} on the same tree",
                           "exit_code": 0, "duration_s": 0.0, "stdout_tail": "reused"}
        # a later step of the same battery carries the earlier steps' mutation records forward
        earlier = json.loads((source / "run.json").read_text(encoding="utf-8")).get("mutations", {})
        carried: dict[str, Any] = {}
        for module, item in earlier.items():
            name = item["results"]
            shutil.copyfile(source / name, run_dir / name)
            carried[module] = {**item, "results_sha256": sha256_file(run_dir / name)}
        record["mutations"] = carried
    elif args.skip_tests:
        record["tests"] = {"command": "skipped", "exit_code": 0, "duration_s": 0.0,
                           "stdout_tail": "skipped"}
    else:
        already: list[dict[str, Any]] = []
        if resumed:
            for step in (record.get("tests") or {}).get("commands", []):
                produces = step.get("produces", [])
                recorded = step.get("sha256", {})
                if produces and all((run_dir / name).is_file()
                                    and sha256_file(run_dir / name) == recorded.get(name)
                                    for name in produces):
                    already.append(step)
                else:
                    print(f"note: {produces} no longer match what was recorded, so that command "
                          "runs again")
        record["tests"] = run_pytest(run_dir, split=args.split_suite, persist=persist_tests,
                                     already=already, invocation=invocation_index,
                                     chunked=bool(args.chunked_suite))

    if args.mutations:
        record.setdefault("mutations", {}).update(
            run_mutations(run_dir, args.mutations, shards=max(args.mutation_shards, 1),
                          tree_sha256=tree["tree_sha256"], commit=tree["commit"],
                          resume_from=args.resume_from))

    for name in ("junit.xml", "coverage.xml", "coverage.json"):
        path = run_dir / name
        record["files"][name] = sha256_file(path) if path.exists() else ""
    record["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    record["invocations"][-1]["finished_at"] = record["finished_at"]
    record["status"] = "complete"
    (run_dir / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

    print(f"run directory: {run_dir}")
    print(f"tree_sha256:   {tree['tree_sha256']}")
    print(f"commit:        {tree['commit']}")
    print(f"tests:         {record['tests']['stdout_tail']} (exit {record['tests']['exit_code']})")
    for name, item in record.get("mutations", {}).items():
        print(f"mutations {name}: {item['tail']} (exit {item['exit_code']})")
    red_mutations = [name for name, item in record.get("mutations", {}).items()
                     if item["exit_code"] != 0]
    if red_mutations:
        print(f"RED: mutation evidence is incomplete or failed for {', '.join(red_mutations)}")
        return 1
    return record["tests"]["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
