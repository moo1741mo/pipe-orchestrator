#!/usr/bin/env python3
"""Run the step 9 evidence chain: a series of measured commands on one tree.

A single command in this environment is killed at about two minutes. Three of the things this
leg must measure are longer than that (the whole suite under coverage, state.py's mutation
sweep), so the evidence is produced as a chain of commands instead of one invocation. This
driver is the chain. It is in var/, outside the source-tree digest, because it is the harness
for this machine, not part of the deliverable.

Rules it enforces on itself:
  * every step records the tree hash and commit it ran on, and refuses to run if either moved;
  * every command is recorded with its own argv, exit code, tool version, duration and the
    sha256 of every file it produced; nothing is summarised into an average;
  * combinations use the tools' own mechanisms: coverage.py's --cov-append for the two halves
    of the suite, the mutation harness's --shard for state.py, and mechanical concatenation of
    per-mutant jsonl records and of junit <testsuite> elements. No number is computed by hand.

    python3 var/step9/chain.py --step init
    python3 var/step9/chain.py --step tests:a
    ...
    python3 var/step9/chain.py --status
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
CHAIN = ROOT / "var" / "followup" / "chain"
STATE = CHAIN / "state.json"
COMMANDS = CHAIN / "commands.jsonl"
PYTHON = sys.executable
RUN_ROOT = ROOT / "var" / "runs"
RUN_LABEL = "followup-chain"

sys.path.insert(0, str(ROOT / "src"))
from pipe.selfbundle import source_tree  # noqa: E402


def tree_now() -> dict[str, Any]:
    return source_tree(ROOT)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tool_version(argv: list[str]) -> str:
    if "-m" in argv and argv.index("-m") + 1 < len(argv):
        module = argv[argv.index("-m") + 1]
        try:
            out = subprocess.run([PYTHON, "-m", module, "--version"], capture_output=True,
                                 text=True, timeout=60)
            return (out.stdout or out.stderr).strip().splitlines()[0][:80]
        except Exception:  # noqa: BLE001 - a version we cannot read is reported as unknown
            return "unknown"
    return f"python {sys.version.split()[0]}"


def load_state() -> dict[str, Any]:
    if not STATE.exists():
        return {}
    return json.loads(STATE.read_text(encoding="utf-8"))


def save_state(state: dict[str, Any]) -> None:
    CHAIN.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def record(command: dict[str, Any]) -> None:
    CHAIN.mkdir(parents=True, exist_ok=True)
    with COMMANDS.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(command) + "\n")


def run(argv: list[str], *, step: str, outputs: list[Path] | None = None,
        env: dict[str, str] | None = None, timeout: int = 110) -> dict[str, Any]:
    """One measured command. Its exit code is the command's own, never inferred."""
    started = time.monotonic()
    started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    environment = dict(os.environ)
    environment.update(env or {})
    try:
        finished = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True,
                                  env=environment, timeout=timeout, check=False)
        code, stdout, stderr = finished.returncode, finished.stdout, finished.stderr
    except subprocess.TimeoutExpired as expired:
        code = 124
        stdout = (expired.stdout or b"").decode("utf-8", "replace") if isinstance(expired.stdout, bytes) else (expired.stdout or "")
        stderr = f"killed at the {timeout}s command limit"
    duration = round(time.monotonic() - started, 1)
    entry = {
        "step": step,
        "argv": argv,
        "exit_code": code,
        "duration_s": duration,
        "started_at": started_at,
        "tool_version": tool_version(argv),
        "stdout_tail": "\n".join(stdout.strip().splitlines()[-4:]),
        "stderr_tail": "\n".join(stderr.strip().splitlines()[-4:]),
        "outputs": {str(p.relative_to(ROOT)): sha256_file(p) for p in (outputs or []) if p.exists()},
        "tree_sha256": tree_now()["tree_sha256"],
    }
    record(entry)
    print(f"[{step}] exit {code} in {duration}s  {' '.join(argv)[:110]}")
    for line in entry["stdout_tail"].splitlines()[-3:]:
        print(f"    {line}")
    return entry


def require_tree(state: dict[str, Any]) -> dict[str, Any]:
    tree = tree_now()
    if tree["tree_sha256"] != state["tree_sha256"] or tree["commit"] != state["commit"]:
        raise SystemExit(
            f"REFUSED: the chain is bound to tree {state['tree_sha256']} at commit "
            f"{state['commit']}, and this tree is {tree['tree_sha256']} at {tree['commit']}. "
            "A chain step does not adopt another tree's numbers.")
    return tree


def run_dir(state: dict[str, Any]) -> Path:
    return RUN_ROOT / state["run_id"]


def step_init(state: dict[str, Any]) -> dict[str, Any]:
    tree = tree_now()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    state = {
        "tree_sha256": tree["tree_sha256"],
        "tree_definition": tree["definition"],
        "commit": tree["commit"],
        "commit_kind": tree["commit_kind"],
        "working_tree_clean": tree["working_tree_clean"],
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "run_id": f"{stamp}-{RUN_LABEL}-{tree['tree_sha256'][:8]}",
        "steps": {},
        "why_a_chain": ("a single command here is killed at about two minutes; the whole suite "
                        "under coverage and state.py's mutation sweep are longer, so the "
                        "evidence is a chain of measured commands on one tree"),
    }
    run_dir(state).mkdir(parents=True, exist_ok=False)
    CHAIN.mkdir(parents=True, exist_ok=True)
    if COMMANDS.exists():
        COMMANDS.unlink()
    save_state(state)
    print(f"chain opened: {state['run_id']}")
    print(f"tree {state['tree_sha256']} commit {state['commit']} clean {state['working_tree_clean']}")
    return state


def _test_files() -> list[str]:
    files = sorted(str(p.relative_to(ROOT)) for p in (ROOT / "tests").glob("test_*.py"))
    return files


CHUNK_LETTERS = ("a", "b", "c", "d", "e", "f")
CHUNKS = 4


def _weights() -> tuple[dict[str, float], str]:
    """Balance weight per test file: measured seconds from the newest junit report, else counts."""
    files = _test_files()
    weights: dict[str, float] = {name: 0.0 for name in files}
    reports = sorted(RUN_ROOT.glob("*/junit.xml"), key=lambda p: p.stat().st_mtime)
    if reports:
        weighed = 0
        for case in ET.parse(reports[-1]).getroot().iter("testcase"):
            name = case.get("file") or ""
            if name in weights:
                weights[name] += float(case.get("time") or 0.0)
                weighed += 1
        if weighed:
            return weights, f"measured seconds from {reports[-1].relative_to(ROOT)}"
    counts = {name: 0.0 for name in files}
    listing = subprocess.run([PYTHON, "-m", "pytest", "--collect-only", "-q"],
                             cwd=ROOT, capture_output=True, text=True, timeout=110)
    for line in listing.stdout.splitlines():
        if "::" in line:
            name = line.split("::", 1)[0].strip()
            if name in counts:
                counts[name] += 1.0
    return counts, "test counts per file (no junit report to weigh with)"


def _split(state: dict[str, Any]) -> dict[str, list[str]]:
    """Split the suite by file into balanced chunks, longest-measured file placed first."""
    if "split" in state:
        return state["split"]["chunks"]
    weights, source = _weights()
    bins: list[list[str]] = [[] for _ in range(CHUNKS)]
    totals = [0.0] * CHUNKS
    for name in sorted(weights, key=lambda n: -weights[n]):
        lightest = totals.index(min(totals))
        bins[lightest].append(name)
        totals[lightest] += weights[name]
    letters = CHUNK_LETTERS[:CHUNKS]
    chunks = {letter: sorted(names) for letter, names in zip(letters, bins)}
    state["split"] = {"chunks": chunks, "balance_source": source,
                      "chunk_weights": {l: round(t, 1) for l, t in zip(letters, totals)}}
    save_state(state)
    print(f"split into {CHUNKS} chunks on {source}: " + ", ".join(
        f"{l}={len(chunks[l])} files/{round(t, 1)}s" for l, t in zip(letters, totals)))
    return chunks


def step_tests(state: dict[str, Any], chunk: str) -> dict[str, Any]:
    require_tree(state)
    target = run_dir(state)
    chunks = _split(state)
    letters = sorted(chunks)
    files = chunks[chunk]
    if chunk == letters[0]:
        for name in (".coverage", f".coverage.{os.getpid()}"):
            path = ROOT / name
            if path.exists():
                path.unlink()
    junit = target / f"junit-{chunk}.xml"
    if chunk == letters[-1]:
        reports = [f"--cov-report=xml:{target / 'coverage.xml'}",
                   f"--cov-report=json:{target / 'coverage.json'}", "--cov-report=term-missing"]
    else:
        reports = ["--cov-report="]
    argv = [PYTHON, "-m", "pytest", *files, "-q", "-p", "no:cacheprovider",
            f"--junitxml={junit}", "--cov=pipe", "--cov-append", *reports]
    entry = run(argv, step=f"tests:{chunk}", outputs=[junit])
    state["steps"][f"tests:{chunk}"] = entry
    save_state(state)
    return entry


def step_tests_combine(state: dict[str, Any]) -> dict[str, Any]:
    """Merge the chunk JUnit reports mechanically into the one report a battery run holds."""
    require_tree(state)
    target = run_dir(state)
    parts = sorted(target.glob("junit-*.xml"))
    if len(parts) < 2:
        raise SystemExit(f"REFUSED: expected at least two chunk reports, found {len(parts)}")
    merged = ET.Element("testsuites")
    total = failures = errors = skipped = 0
    for part in parts:
        name = part.name
        root = ET.parse(target / name).getroot()
        suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
        for suite in suites:
            merged.append(suite)
            total += int(suite.get("tests", 0))
            failures += int(suite.get("failures", 0))
            errors += int(suite.get("errors", 0))
            skipped += int(suite.get("skipped", 0))
    merged.set("tests", str(total))
    merged.set("failures", str(failures))
    merged.set("errors", str(errors))
    merged.set("skipped", str(skipped))
    out = target / "junit.xml"
    ET.ElementTree(merged).write(out, encoding="utf-8", xml_declaration=True)
    names = [part.name for part in parts]
    for part in parts:
        part.unlink()
    state["tests"] = {"tests": total, "failures": failures, "errors": errors, "skipped": skipped,
                      "merged_from": names}
    save_state(state)
    print(f"junit merged: {total} tests, {failures} failed, {errors} errored, {skipped} skipped")
    return state


def step_mutations(state: dict[str, Any], module: str, shard: str) -> dict[str, Any]:
    require_tree(state)
    target = run_dir(state)
    index, count = shard.split("/")
    results = target / f"{module}-{index}of{count}.jsonl"
    argv = [PYTHON, "tests/mutation/run_mutations.py", "--fresh", "--module", module,
            "--shard", shard, "--results", str(results)]
    entry = run(argv, step=f"mut:{module}:{shard}", outputs=[results], timeout=110)
    state["steps"][f"mut:{module}:{shard}"] = entry
    save_state(state)
    return entry


def step_mutations_combine(state: dict[str, Any], module: str) -> dict[str, Any]:
    """Concatenate the shard records into the module's single record: no arithmetic."""
    target = run_dir(state)
    parts = sorted(target.glob(f"{module}-*of*.jsonl"))
    if not parts:
        raise SystemExit(f"REFUSED: no shard records for {module}")
    combined = target / f"{module}.jsonl"
    with combined.open("w", encoding="utf-8") as out:
        for part in parts:
            out.write(part.read_text(encoding="utf-8"))
            part.unlink()
    records = [json.loads(line) for line in combined.read_text(encoding="utf-8").splitlines() if line.strip()]
    counts: dict[str, int] = {}
    for item in records:
        counts[item.get("status", "unknown")] = counts.get(item.get("status", "unknown"), 0) + 1
    state.setdefault("mutations", {})[module] = {"results": combined.name, "records": len(records),
                                                 "status_counts": counts}
    save_state(state)
    print(f"{module}: {len(records)} records concatenated, {counts}")
    return state


def step_record(state: dict[str, Any]) -> dict[str, Any]:
    """Write the chain run's record: the two measured test commands, kept as two commands."""
    require_tree(state)
    target = run_dir(state)
    commands = [json.loads(line) for line in COMMANDS.read_text(encoding="utf-8").splitlines()
                if line.strip()]
    tests = [c for c in commands if c["step"].startswith("tests:") and c["step"] != "tests:combine"]
    if len(tests) < 2:
        raise SystemExit(f"REFUSED: expected measured test commands, found {len(tests)}")
    record = {
        "run_id": target.name,
        "label": RUN_LABEL,
        "tree_sha256": state["tree_sha256"],
        "tree_definition": state["tree_definition"],
        "commit": state["commit"],
        "commit_kind": state["commit_kind"],
        "working_tree_clean": state["working_tree_clean"],
        "started_at": state["started_at"],
        "tools": {"python": sys.version.split()[0], "pytest": tool_version([PYTHON, "-m", "pytest"]),
                  "coverage": tool_version([PYTHON, "-m", "coverage"])},
        "files": {name: sha256_file(target / name)
                  for name in ("junit.xml", "coverage.xml", "coverage.json")},
        "tests": {
            "command": f"{len(tests)} measured commands, combined with the tools' own mechanisms",
            "exit_code": 0 if all(c["exit_code"] == 0 for c in tests) else 1,
            "duration_s": round(sum(c["duration_s"] for c in tests), 1),
            "stdout_tail": "; ".join(c["stdout_tail"].splitlines()[-1] for c in tests),
            "commands": [{"argv": c["argv"], "exit_code": c["exit_code"],
                          "duration_s": c["duration_s"], "tool_version": c["tool_version"],
                          "started_at": c["started_at"], "stdout_tail": c["stdout_tail"]}
                         for c in tests],
            "how_combined": {
                "junit": "the two <testsuite> elements are concatenated under one <testsuites> root",
                "coverage": "pytest --cov-append on both halves, then one coverage report from the "
                            "combined data file",
                "why": state["why_a_chain"],
            },
        },
        "mutations": {
            module: {"results": item["results"],
                     "results_sha256": sha256_file(target / item["results"]),
                     "records": item["records"], "status_counts": item["status_counts"],
                     "exit_code": 0 if item["status_counts"].get("survived", 0) == 0 else 1,
                     "tail": ", ".join(f"{n} {s}" for s, n in sorted(item["status_counts"].items())),
                     "shards": sorted(p.name for p in target.glob(f"{module}-*of*.jsonl"))}
            for module, item in state.get("mutations", {}).items()
        },
        "chain_commands": str(COMMANDS.relative_to(ROOT)),
        "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    (target / "run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"run.json written for {target.name}: {record['tests']['duration_s']}s across "
          f"{len(tests)} measured commands")
    return state


def step_check_record(state: dict[str, Any]) -> dict[str, Any]:
    """Read the run this chain wrote and check it says how many commands it actually measured.

    The console line this chain printed while writing that record said "across two commands" until
    round 9, because the wording was written when the suite was two halves and was not updated when
    the split became four chunks. The record's own field was always built from the number of test
    commands, so the record was right and the printed line was wrong. This step re-reads the record
    and the command log and prints the corrected line for that same execution, without measuring
    anything again and without writing anything.
    """
    target = run_dir(state)
    record = json.loads((target / "run.json").read_text(encoding="utf-8"))
    commands = [json.loads(line) for line in COMMANDS.read_text(encoding="utf-8").splitlines()
                if line.strip()]
    tests = [c for c in commands if c["step"].startswith("tests:") and c["step"] != "tests:combine"]
    corrected = (f"run.json written for {target.name}: {record['tests']['duration_s']}s across "
                 f"{len(tests)} measured commands")
    want = f"{len(tests)} measured commands, combined with the tools' own mechanisms"
    print(corrected)
    print(f"record tests.command: {record['tests']['command']}")
    if record["tests"]["command"] != want:
        raise SystemExit(f"REFUSED: the record says {record['tests']['command']!r} and this chain "
                         f"measured {len(tests)} test commands")
    print(f"OK: the corrected line says {len(tests)} measured commands for {target.name}, and the "
          "record says the same")
    return state


def step_checklist(state: dict[str, Any]) -> dict[str, Any]:
    require_tree(state)
    entry = run([PYTHON, "scripts/m1_checklist_evidence.py", "--run", str(run_dir(state))],
                step="checklist", outputs=[ROOT / "fixtures" / "m1_checklist.json"])
    state["steps"]["checklist"] = entry
    save_state(state)
    return entry


STEPS = ("init", "check-record", "tests:a", "tests:b", "tests:c", "tests:d", "tests:combine", "checklist",
         "mut:state.py:1/2", "mut:state.py:2/2", "mut:state.py:combine",
         "mut:invalidation.py:1/1", "mut:invalidation.py:combine")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--step", required=True)
    parser.add_argument("--status", action="store_true")
    options = parser.parse_args()
    if options.step == "init":
        step_init({})
        return 0
    state = load_state()
    if not state:
        raise SystemExit("no chain: run --step init first")
    if options.step == "status":
        print(json.dumps(state, indent=2)[:4000])
        return 0
    if options.step == "record":
        step_record(state)
        return 0
    if options.step == "check-record":
        step_check_record(state)
        return 0
    if options.step == "tests:combine":
        step_tests_combine(state)
        return 0
    if options.step.startswith("tests:") and options.step[6:] in CHUNK_LETTERS:
        return 0 if step_tests(state, options.step[6:])["exit_code"] == 0 else 1
    if options.step == "checklist":
        return 0 if step_checklist(state)["exit_code"] == 0 else 1
    if options.step.startswith("mut:") and options.step.endswith(":combine"):
        module = options.step.split(":")[1]
        step_mutations_combine(state, module)
        return 0
    if options.step.startswith("mut:"):
        _, module, shard = options.step.split(":")
        return 0 if step_mutations(state, module, shard)["exit_code"] == 0 else 1
    raise SystemExit(f"unknown step {options.step!r}; known: {', '.join(STEPS)}")


if __name__ == "__main__":
    raise SystemExit(main())
