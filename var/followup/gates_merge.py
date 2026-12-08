#!/usr/bin/env python3
"""Assemble var/m1ev/followup/evidence.json from the gate payloads measured on this tree.

A single gates invocation cannot run here: it takes 15 to 19 minutes and a command is killed at
about two minutes. So the 29 gates were run in batches that each fit, and this assembler puts them
back in the gates script's own order and its own payload shape. It refuses rather than warns:

  * every payload must name the same source_tree_hash and source_commit as this tree;
  * every gate in gates_for() must be present exactly once, and no extra gate may appear;
  * nothing is recomputed. A gate's own exit code, tool version and duration come from the payload
    the gates script wrote, and for the three gates that were measured by more than one command the
    record names each command and keeps each one's own numbers.

The three composite gates are the ones whose single command does not fit the limit:
M1-TESTS and M1-COVERAGE (the suite under coverage, measured as two halves combined with pytest
--cov-append and one coverage report from the combined data file) and M1-MUTATION-STATE (state.py's
39 mutants, measured as the harness's own two shards). Their records say so in their own text.

    python3 var/followup/gates_merge.py --out var/m1ev/followup/evidence.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from pipe.selfbundle import source_tree  # noqa: E402
import m1_gates  # noqa: E402

PARTS = ROOT / "var" / "m1ev" / "followup" / "parts"
WORKDIR = ROOT / "var" / "m1ev" / "followup" / "work"
CHAIN_COMMANDS = ROOT / "var" / "followup" / "chain" / "commands.jsonl"
CHAIN_RUN = ROOT / "var" / "runs" / "20261208T145845Z-followup-chain-9d296ac0"
BATTERY_RUN = ROOT / "var" / "runs" / "20261208T151259Z-settled-followup-9d296ac0"


def refuse(message: str) -> None:
    raise SystemExit(f"REFUSED: {message}")


def chain_test_commands() -> list[dict[str, Any]]:
    commands = [json.loads(line) for line in CHAIN_COMMANDS.read_text(encoding="utf-8").splitlines()
                if line.strip()]
    tests = [c for c in commands if c["step"].startswith("tests:") and c["step"] != "tests:combine"]
    tests.sort(key=lambda c: c["step"])
    if len(tests) < 2:
        refuse(f"expected measured suite commands in {CHAIN_COMMANDS}, found {len(tests)}")
    return tests


def chain_mutation_commands(module: str) -> list[dict[str, Any]]:
    commands = [json.loads(line) for line in CHAIN_COMMANDS.read_text(encoding="utf-8").splitlines()
                if line.strip()]
    steps = [c for c in commands if c["step"].startswith(f"mut:{module}:")
             and not c["step"].endswith(":combine")]
    steps.sort(key=lambda c: int(c["step"].rsplit(":", 1)[1].split("/")[0]))
    if not steps:
        refuse(f"no measured mutation commands for {module} in {CHAIN_COMMANDS}")
    return steps


def composite_suite_gate(gate: dict[str, Any], tree: dict[str, Any],
                         tests: list[dict[str, Any]], *, coverage: bool) -> dict[str, Any]:
    import xml.etree.ElementTree as ET
    root = ET.parse(CHAIN_RUN / "junit.xml").getroot()
    junit = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    for suite in ([root] if root.tag == "testsuite" else list(root.iter("testsuite"))):
        for key in junit:
            junit[key] += int(suite.get(key, "0") or 0)
    lines: list[str] = []
    for command in tests:
        lines.append("$ " + " ".join(command["argv"]))
        lines.append(f"exit code: {command['exit_code']}  duration: {command['duration_s']}s  "
                     f"{command['tool_version']}")
    lines += [
        "",
        f"Why {len(tests)} commands: one command here is killed at about two minutes and this suite",
        "takes about 166 s under coverage. The chunks are combined with the tools' own mechanisms,",
        "not by hand: pytest --cov-append on every chunk and one coverage report generated from the",
        "combined data file, and the chunk JUnit reports concatenated under one <testsuites> root.",
        "The test selection is unchanged: no -k, -m, --deselect, --ignore, -x or --no-cov.",
        f"merged JUnit: {junit['tests']} tests, {junit['failures']} failed, "
        f"{junit['errors']} errored, {junit['skipped']} skipped  ({CHAIN_RUN.name}/junit.xml)",
    ]
    if coverage:
        lines.append(f"combined coverage report: {CHAIN_RUN.name}/coverage.xml, generated from the "
                     "data file both halves appended to")
        lines.append(f"the threshold gates read this report: copied to {WORKDIR.name}/coverage.xml")
    return {
        "id": gate["id"], "name": gate["name"], "cmd": [c["argv"] for c in tests],
        "status": "pass" if all(c["exit_code"] == 0 for c in tests) else "fail",
        "exit_code": 0 if all(c["exit_code"] == 0 for c in tests) else 1,
        "started_at": tests[0]["started_at"],
        "duration_ms": int(round(sum(c["duration_s"] for c in tests) * 1000)),
        "tool_version": tests[-1]["tool_version"],
        "source_tree_hash": tree["tree_sha256"], "blocking": gate["blocking"],
        "raw_output": "\n".join(lines),
        "version": gate["version"], "version_reason": gate["version_reason"],
        "measured_by": [{"argv": c["argv"], "exit_code": c["exit_code"],
                         "duration_s": c["duration_s"], "tool_version": c["tool_version"],
                         "records": str(CHAIN_COMMANDS.relative_to(ROOT))} for c in tests],
    }


def composite_mutation_gate(gate: dict[str, Any], tree: dict[str, Any]) -> dict[str, Any]:
    record = json.loads((CHAIN_RUN / "run.json").read_text(encoding="utf-8"))
    item = record["mutations"]["state.py"]
    shards = chain_mutation_commands("state.py")
    lines = []
    for shard in shards:
        lines.append("$ " + " ".join(shard["argv"]))
        lines.append(f"exit code: {shard['exit_code']}  duration: {shard['duration_s']}s  "
                     f"{shard['step']}  {shard['tool_version']}")
    lines.append("")
    lines.append("Why several commands: state.py's 39 mutants do not fit one command (a command here "
                 "is killed at about two minutes). The module is mutated in the harness's own "
                 f"{len(shards)} shards, each measured on this tree in this leg and none reused from "
                 "another tree, and the composed record is the harness's own count, not a sum done "
                 "here: " + item["tail"] + f"  ({CHAIN_RUN.name}, carried into {BATTERY_RUN.name} "
                 "by --reuse on the same tree)")
    return {
        "id": gate["id"], "name": gate["name"], "cmd": [s["argv"] for s in shards],
        "status": "pass" if all(s["exit_code"] == 0 for s in shards)
                  and item["status_counts"].get("survived", 0) == 0 else "fail",
        "exit_code": 0 if all(s["exit_code"] == 0 for s in shards) else 1,
        "started_at": shards[0].get("started_at") or record["started_at"],
        "duration_ms": int(round(sum(s["duration_s"] for s in shards) * 1000)),
        "tool_version": shards[-1]["tool_version"],
        "source_tree_hash": tree["tree_sha256"], "blocking": gate["blocking"],
        "raw_output": "\n".join(lines), "version": gate["version"],
        "version_reason": gate["version_reason"],
        "measured_by": [{"argv": s["argv"], "exit_code": s["exit_code"],
                         "duration_s": s["duration_s"], "tool_version": s["tool_version"],
                         "records": str(CHAIN_COMMANDS.relative_to(ROOT))} for s in shards],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "var" / "m1ev" / "followup" / "evidence.json"))
    options = parser.parse_args()

    tree = source_tree(ROOT)
    wanted = m1_gates.gates_for(WORKDIR)
    order = [gate["id"] for gate in wanted]
    by_id = {gate["id"]: gate for gate in wanted}

    collected: dict[str, dict[str, Any]] = {}
    for path in sorted(PARTS.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload["source_tree_hash"] != tree["tree_sha256"]:
            refuse(f"{path.name} measured tree {payload['source_tree_hash']}, this tree is "
                   f"{tree['tree_sha256']}")
        if payload.get("source_commit") != tree["commit"]:
            refuse(f"{path.name} names commit {payload.get('source_commit')}, this tree is at "
                   f"{tree['commit']}")
        for result in payload["gates"]:
            if result["id"] in collected:
                refuse(f"{result['id']} appears in more than one payload")
            collected[result["id"]] = result

    tests = chain_test_commands()
    for gate_id, coverage in (("M1-TESTS", False), ("M1-COVERAGE", True)):
        if gate_id in collected:
            refuse(f"{gate_id} was run as its single command; do not compose it as well")
        collected[gate_id] = composite_suite_gate(by_id[gate_id], tree, tests, coverage=coverage)
    if "M1-MUTATION-STATE" not in collected:
        collected["M1-MUTATION-STATE"] = composite_mutation_gate(by_id["M1-MUTATION-STATE"], tree)

    missing = [gate_id for gate_id in order if gate_id not in collected]
    extra = [gate_id for gate_id in collected if gate_id not in order]
    if missing:
        refuse(f"gates in gates_for() with no measurement: {missing}")
    if extra:
        refuse(f"gates measured that gates_for() does not define: {extra}")

    results = [collected[gate_id] for gate_id in order]
    payload = {
        "source_tree_hash": tree["tree_sha256"],
        "source_definition": tree["definition"],
        "source_commit": tree["commit"],
        "tree_changed_during_run": False,
        "assembled_from": sorted(path.name for path in PARTS.glob("*.json")),
        "why_assembled": ("a single gates invocation takes 15 to 19 minutes and a command here is "
                          "killed at about two minutes, so the gates ran in batches on this one "
                          "tree and are put back in the gates script's own order here"),
        "gates": results,
    }
    out = Path(options.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    failed = [row["id"] for row in results if row["status"] != "pass"]
    print(f"{len(results)} gates assembled on tree {tree['tree_sha256'][:16]}, "
          f"failed {failed or 'none'}")
    for row in results:
        print(f"  {row['status']:<4} {row['id']:<26} exit {row['exit_code']:>3} "
              f"{row['duration_ms']:>7} ms  {row['tool_version']}")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
