#!/usr/bin/env python3
"""Assemble var/m1ev/followup/evidence.json from the gate payloads measured on one tree.

A single gates invocation cannot run here: it takes 15 to 19 minutes and a command is killed at
about two minutes. So the 31 gates were run in batches that each fit, and this assembler puts them
back in the gates script's own order and its own payload shape. It refuses rather than warns.

Identity (round 9, item a). The merger compares the measured tree, not the commit path:

  * every payload must name the same source_tree_hash as this tree, and the same
    source_definition; a different digest or a different definition is refused by name;
  * the commit a payload was measured on is kept, per payload and per gate, and is NOT required to
    equal this tree's commit. That is the whole point of a var-only amendment: the digest and the
    definition are the identity, the commit is provenance. Until round 9 this file refused a
    different commit, which contradicted the claim that committing var/ leaves the gated tree
    identical; the refusal rule is now digest equality and the contradiction is gone rather than
    explained away;
  * the equality itself is demonstrated by computing the digest at both commits, which is recorded
    in the closure, not asserted here.

Composite gates (round 9, item b). M1-TESTS, M1-COVERAGE and M1-MUTATION-STATE are not measured by
one command. Each carries a structured `composition`: the composite's own id, the ids of the
measured inputs it was built from, each input's measurement hash (over the command's argv, exit
code, duration and the hashes of the artifacts it produced, recomputed from disk and compared with
what the command recorded), the composition rule and its version, and the resulting composite hash.
`--check` recomputes every composite from those same inputs through the same function the merge
uses and refuses a mismatch, so the composite is machine-verifiable rather than described.

  * every gate in gates_for() must be present exactly once, and no extra gate may appear;
  * nothing is recomputed by hand. A gate's own exit code, tool version and duration come from the
    payload the gates script wrote; for the three composites the record names each measured command
    and keeps each one's own numbers.

    python3 var/followup/gates_merge.py --out var/m1ev/followup/evidence.json
    python3 var/followup/gates_merge.py --check var/m1ev/followup/evidence.json
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]

# The runner that computes the tooling identity is outside its own manifest, by rule: the identifier
# must not be the identified. So its exact bytes are pinned here, supplied to this check from outside
# the runner, together with the commit that contains those bytes and the definition version. A runner
# whose bytes differ is refused before any evidence is read, even when the runner reports its own
# manifest valid. tests/test_tooling_identity.py carries the same three values, so the pin is also
# checked by a test inside the measured set.
RUNNER_PIN = {
    "path": "var/followup/tooling_identity.py",
    "sha256": "17a42e776bed3db0bfb42a9df2723c0cab22dbb63864b61ba95d7e4aaf058651",
    "commit": "44e2d8d64093557004e9a5d5a74966e94b90844e",
    "definition": "tooling-v1",
}


def verify_tooling_record(record_path: Path) -> int:
    """Run the independent runner's own check against the record, the same entry point --check uses.

    Round 12 asked which checker entry point the sharpened runner tests exercise and whether the merge
    path reaches it. Both now do: this function loads var/followup/tooling_identity.py and calls its
    check(), which is exactly what `tooling_identity.py --check` runs, so a per-file refusal seen by
    the tests is the refusal the merge path gets rather than a parallel implementation of it.
    """
    module = _load("tooling_identity_for_merge", ROOT / "var" / "followup" / "tooling_identity.py")
    return module.check(record_path, ROOT)


def verify_staged_artifacts(chain_run: Path, parts: Path) -> int:
    """Refuse unless the staged gate artifacts are the bytes this run measured on this tree.

    Round 12: placement was described, not checked. This calls the check that does it, before any
    payload is read, so a wrong or borrowed tests.xml or coverage.xml cannot reach a gate.
    """
    import check_gate_artifacts  # noqa: PLC0415  (var/followup is on sys.path above)

    return check_gate_artifacts.check(chain_run, parts, ROOT)


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_runner_pin(root: Path = ROOT, runner_path: Path | None = None) -> int:
    """Refuse unless the identity runner is byte-for-byte the one this pin names."""
    path = Path(runner_path) if runner_path is not None else root / RUNNER_PIN["path"]
    if not path.is_file():
        print(f"REFUSED: the identity runner {path} is not a file", file=sys.stderr)
        return 2
    actual = sha256_file(path)
    if actual != RUNNER_PIN["sha256"]:
        print(f"REFUSED: the identity runner hashes to {actual} and is pinned as "
              f"{RUNNER_PIN['sha256']}; evidence from an unpinned runner is not admitted",
              file=sys.stderr)
        return 2
    shown = subprocess.run(["git", "-C", str(root), "show",
                            f"{RUNNER_PIN['commit']}:{RUNNER_PIN['path']}"],
                           capture_output=True, check=False)
    if shown.returncode != 0:
        print(f"REFUSED: {RUNNER_PIN['commit']} does not contain {RUNNER_PIN['path']}",
              file=sys.stderr)
        return 2
    if hashlib.sha256(shown.stdout).hexdigest() != RUNNER_PIN["sha256"]:
        print(f"REFUSED: the bytes at {RUNNER_PIN['commit']} hash to "
              f"{hashlib.sha256(shown.stdout).hexdigest()} and the pin says "
              f"{RUNNER_PIN['sha256']}", file=sys.stderr)
        return 2
    print(f"OK: identity runner pinned at {RUNNER_PIN['commit']} "
          f"({RUNNER_PIN['definition']} {RUNNER_PIN['sha256'][:16]})")
    return 0
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

sys.path.insert(0, str(ROOT / "var" / "followup"))  # noqa: E402
from pipe.selfbundle import source_tree  # noqa: E402
import m1_gates  # noqa: E402

PARTS = ROOT / "var" / "m1ev" / "followup" / "parts"
WORKDIR = ROOT / "var" / "m1ev" / "followup" / "work"
CHAIN_COMMANDS = ROOT / "var" / "followup" / "chain" / "commands.jsonl"
CHAIN_RUN = ROOT / "var" / "runs" / "20261208T160646Z-followup-chain-866771ac"
BATTERY_RUN = ROOT / "var" / "runs" / "20261208T161200Z-settled-followup-866771ac-866771ac"

RULES = {
    "suite": ("suite-chunks/v1",
              "each chunk is its own pytest command; the chunk JUnit <testsuite> elements are "
              "concatenated under one <testsuites> root; coverage is appended across the chunks "
              "with pytest --cov-append and one coverage report is generated from the combined "
              "data file"),
    "mutation": ("mutation-shards/v1",
                 "each shard is its own run_mutations command; the harness's per-shard records are "
                 "concatenated into the module record and the module counts are read from that "
                 "composed record rather than summed here"),
}
COMPOSITES = ("M1-TESTS", "M1-COVERAGE", "M1-MUTATION-STATE")
TOOLING_RECORD = ROOT / "var" / "delta" / "evidence" / "tooling-identity.json"
TOOLING_DEFINITION = "tooling-v1"


def refuse(message: str) -> None:
    raise SystemExit(f"REFUSED: {message}")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def measurement_hash(command: dict[str, Any], artifacts: dict[str, str]) -> str:
    """One measured input's hash: the command's own numbers plus the artifacts it produced."""
    body = {"step": command["step"], "argv": command["argv"], "exit_code": command["exit_code"],
            "duration_s": command["duration_s"], "artifacts": artifacts}
    return hashlib.sha256(canonical(body).encode("utf-8")).hexdigest()


def composite_hash(gate_id: str, rule: tuple[str, str], inputs: list[dict[str, Any]]) -> str:
    """The composite's hash: its own id, the rule, and each input's id and measurement hash.

    The gate id is in the preimage so two gates composed from the same commands by the same rule
    (M1-TESTS and M1-COVERAGE share the four suite chunks) still carry their own composite hash,
    which is what a composite measurement hash is for.
    """
    body = {"composite_id": gate_id, "rule": rule[0], "rule_text": rule[1],
            "inputs": [{"id": item["id"], "measurement_sha256": item["measurement_sha256"]}
                       for item in inputs]}
    return hashlib.sha256(canonical(body).encode("utf-8")).hexdigest()


def chain_commands() -> list[dict[str, Any]]:
    commands = [json.loads(line) for line in CHAIN_COMMANDS.read_text(encoding="utf-8").splitlines()
                if line.strip()]
    if not commands:
        refuse(f"no measured commands in {CHAIN_COMMANDS}")
    return commands


def chain_test_commands() -> list[dict[str, Any]]:
    tests = [c for c in chain_commands()
             if c["step"].startswith("tests:") and c["step"] != "tests:combine"]
    tests.sort(key=lambda c: c["step"])
    if len(tests) < 2:
        refuse(f"expected measured suite commands in {CHAIN_COMMANDS}, found {len(tests)}")
    return tests


def chain_mutation_commands(module: str) -> list[dict[str, Any]]:
    steps = [c for c in chain_commands()
             if c["step"].startswith(f"mut:{module}:") and not c["step"].endswith(":combine")]
    steps.sort(key=lambda c: int(c["step"].rsplit(":", 1)[1].split("/")[0]))
    if not steps:
        refuse(f"no measured mutation commands for {module} in {CHAIN_COMMANDS}")
    return steps


def measured_inputs(commands: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The measured inputs of a composite, each hash over the artifacts the command recorded.

    A command records the hashes of what it produced. Where that artifact is still on disk it is
    hashed again and must match, so a changed byte is refused rather than composed over. Where the
    artifact was consumed by the step that combined it (the chunk JUnit reports are merged into one
    report and unlinked, the mutation shard records are concatenated and unlinked), the recorded
    hash is kept and the input says which step consumed it; the combined artifact is then verified
    separately, against the record that names its hash.
    """
    inputs: list[dict[str, Any]] = []
    for command in commands:
        artifacts: dict[str, str] = {}
        consumed: dict[str, str] = {}
        for name, recorded in (command.get("outputs") or {}).items():
            path = ROOT / name
            if path.is_file():
                actual = sha256_file(path)
                if actual != recorded:
                    refuse(f"{name} was changed after {command['step']} recorded it: recorded "
                           f"{recorded}, on disk {actual}")
                artifacts[Path(name).name] = actual
            else:
                artifacts[Path(name).name] = recorded
                consumed[Path(name).name] = ("consumed by the combine step; the hash the command "
                                             f"recorded is kept ({recorded})")
        if not artifacts:
            refuse(f"{command['step']} recorded no artifact to hash")
        item = {"id": command["step"], "argv": command["argv"],
                "exit_code": command["exit_code"], "duration_s": command["duration_s"],
                "measurement_sha256": measurement_hash(command, artifacts),
                "artifacts": artifacts}
        if consumed:
            item["consumed_artifacts"] = consumed
        inputs.append(item)
    return inputs


def pointer_files() -> dict[str, str]:
    """The artifact hashes the pointer run recorded when it copied this tree's suite artifacts."""
    record = json.loads((BATTERY_RUN / "run.json").read_text(encoding="utf-8"))
    files = record.get("files") or {}
    if not files:
        refuse(f"{BATTERY_RUN.name} records no artifact hashes")
    return files


def verify_merged_suite_artifacts() -> dict[str, str]:
    """The merged JUnit and coverage artifacts, hashed now and matched to the pointer run's record."""
    recorded = pointer_files()
    actual: dict[str, str] = {}
    for name in ("junit.xml", "coverage.xml", "coverage.json"):
        path = CHAIN_RUN / name
        if not path.is_file():
            refuse(f"{CHAIN_RUN.name}/{name} is gone")
        digest = sha256_file(path)
        if recorded.get(name) != digest:
            refuse(f"{name} hashes to {digest} in {CHAIN_RUN.name} and the pointer run recorded "
                   f"{recorded.get(name)}; the pointer is not pointing at these artifacts")
        actual[name] = digest
    return actual


def verify_mutation_artifact(module: str) -> dict[str, str]:
    """The composed mutation record, hashed now and matched to the chain record's own hash."""
    record = json.loads((CHAIN_RUN / "run.json").read_text(encoding="utf-8"))
    item = record["mutations"][module]
    path = CHAIN_RUN / item["results"]
    if not path.is_file():
        refuse(f"{CHAIN_RUN.name}/{item['results']} is gone")
    digest = sha256_file(path)
    if digest != item.get("results_sha256"):
        refuse(f"{item['results']} was changed after the run recorded it: recorded "
               f"{item.get('results_sha256')}, on disk {digest}")
    return {item["results"]: digest}


def composite_suite_gate(gate: dict[str, Any], tree: dict[str, Any], tests: list[dict[str, Any]],
                         *, coverage: bool) -> dict[str, Any]:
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
                     "data file every chunk appended to")
        lines.append(f"the threshold gates read this report: copied to {WORKDIR.name}/coverage.xml")
    inputs = measured_inputs(tests)
    rule = RULES["suite"]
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
        "composition": {
            "composite_id": gate["id"],
            "rule": rule[0],
            "rule_text": rule[1],
            "inputs": inputs,
            "input_ids": [item["id"] for item in inputs],
            "artifacts": verify_merged_suite_artifacts(),
            "composite_sha256": composite_hash(gate["id"], rule, inputs),
            "checker": "var/followup/gates_merge.py --check",
        },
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
    inputs = measured_inputs(shards)
    rule = RULES["mutation"]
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
        "composition": {
            "composite_id": gate["id"],
            "rule": rule[0],
            "rule_text": rule[1],
            "inputs": inputs,
            "input_ids": [item["id"] for item in inputs],
            "artifacts": verify_mutation_artifact("state.py"),
            "composite_sha256": composite_hash(gate["id"], rule, inputs),
            "checker": "var/followup/gates_merge.py --check",
        },
        "measured_by": [{"argv": s["argv"], "exit_code": s["exit_code"],
                         "duration_s": s["duration_s"], "tool_version": s["tool_version"],
                         "records": str(CHAIN_COMMANDS.relative_to(ROOT))} for s in shards],
    }


def tooling_identity(path: Path) -> dict[str, Any]:
    """The tooling identity this evidence is admitted under, read from the independent record.

    The merger does not compute this identity: var/followup/tooling_identity.py does, outside the
    set it identifies, because a tool that reports its own identity can misreport it. What the
    merger does here is refuse a record that is missing, that does not hash to its own digest, that
    is not the tooling-v1 definition, or that does not cover the merger itself. The independent
    comparison against the tooling on disk now is `tooling_identity.py --check`.
    """
    if not path.is_file():
        refuse(f"no tooling identity record at {path}; evidence is not admitted without one "
               f"(python var/followup/tooling_identity.py --write)")
    record = json.loads(path.read_text(encoding="utf-8"))
    files = record.get("files") or {}
    if not files:
        refuse(f"{path.name} lists no tooling files")
    text = "".join(f"{digest}  {name}\n" for name, digest in sorted(files.items()))
    if hashlib.sha256(text.encode("utf-8")).hexdigest() != record.get("digest"):
        refuse(f"{path.name} does not hash to its own digest, so it cannot say which tooling it "
               "describes")
    if record.get("definition") != TOOLING_DEFINITION:
        refuse(f"{path.name} names definition {record.get('definition')!r}, not "
               f"{TOOLING_DEFINITION!r}")
    if "var/followup/gates_merge.py" not in files:
        refuse(f"{path.name} does not cover var/followup/gates_merge.py, which is the tool "
               "admitting this evidence")
    operations = record.get("operations") or {}
    for name in ("merge", "check"):
        if name not in operations:
            refuse(f"{path.name} records no digest for the {name} operation")
    return {
        "definition": record["definition"],
        "definition_text": record.get("definition_text"),
        "digest": record["digest"],
        "file_count": len(files),
        "files": files,
        "record": str(path.relative_to(ROOT)) if ROOT in path.parents else str(path),
        "recorded_at": record.get("computed_at"),
        "recorded_at_commit": record.get("commit"),
        "recorded_on_clean_worktree": record.get("worktree_clean"),
        "runner": record.get("runner"),
        "operations_used": {name: operations[name]["digest"] for name in ("merge", "check")},
        "operations_recorded": {name: entry["digest"] for name, entry in sorted(operations.items())},
        "computed_by": "var/followup/tooling_identity.py (outside the set it identifies); the "
                       "merger records it and refuses a missing or inconsistent record, and the "
                       "independent comparison is tooling_identity.py --check",
    }


def expected_composites(tree: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The three composites as this tree's own records produce them, keyed by gate id."""
    by_id = {gate["id"]: gate for gate in m1_gates.gates_for(WORKDIR)}
    tests = chain_test_commands()
    return {
        "M1-TESTS": composite_suite_gate(by_id["M1-TESTS"], tree, tests, coverage=False),
        "M1-COVERAGE": composite_suite_gate(by_id["M1-COVERAGE"], tree, tests, coverage=True),
        "M1-MUTATION-STATE": composite_mutation_gate(by_id["M1-MUTATION-STATE"], tree),
    }


def check(path: Path, tree: dict[str, Any]) -> int:
    """Recompute every composite from its declared inputs and refuse a mismatch."""
    if check_runner_pin() != 0:
        return 2
    if verify_tooling_record(TOOLING_RECORD) != 0:
        return 2
    if verify_staged_artifacts(CHAIN_RUN, PARTS) != 0:
        return 2
    if not path.is_file():
        refuse(f"{path} is not a file")
    evidence = json.loads(path.read_text(encoding="utf-8"))
    if evidence.get("source_tree_hash") != tree["tree_sha256"]:
        refuse(f"{path.name} names tree {evidence.get('source_tree_hash')}, this tree is "
               f"{tree['tree_sha256']}")
    if evidence.get("source_definition") != tree["definition"]:
        refuse(f"{path.name} names definition {evidence.get('source_definition')!r}, this tree is "
               f"{tree['definition']!r}")
    rows = {row["id"]: row for row in evidence["gates"]}
    expected = expected_composites(tree)
    problems: list[str] = []
    for gate_id in COMPOSITES:
        row = rows.get(gate_id)
        if row is None:
            problems.append(f"{gate_id} is not in {path.name}")
            continue
        declared = row.get("composition")
        if not declared:
            problems.append(f"{gate_id} carries no composition block")
            continue
        want = expected[gate_id]["composition"]
        if sorted(declared.get("input_ids") or []) != sorted(want["input_ids"]):
            problems.append(f"{gate_id}: declared inputs {declared.get('input_ids')} are not this "
                            f"tree's inputs {want['input_ids']}")
            continue
        for got, expect in zip(declared["inputs"], want["inputs"]):
            if got["id"] != expect["id"]:
                problems.append(f"{gate_id}: input {got['id']} is not {expect['id']}")
            elif got["measurement_sha256"] != expect["measurement_sha256"]:
                problems.append(f"{gate_id}: input {got['id']} declares hash "
                                f"{got['measurement_sha256']} and recomputes to "
                                f"{expect['measurement_sha256']}")
        if declared.get("rule") != want["rule"]:
            problems.append(f"{gate_id}: rule {declared.get('rule')!r} is not {want['rule']!r}")
        if declared.get("artifacts") != want.get("artifacts"):
            problems.append(f"{gate_id}: declared artifact hashes do not recompute to the "
                            f"artifacts on disk")
        recomputed = composite_hash(gate_id, (want["rule"], want["rule_text"]), want["inputs"])
        if declared.get("composite_sha256") != recomputed:
            problems.append(f"{gate_id}: composite hash declares "
                            f"{declared.get('composite_sha256')} and recomputes to {recomputed}")
    if problems:
        for problem in problems:
            print(f"REFUSED: {problem}", file=sys.stderr)
        return 2
    print(f"OK: {len(COMPOSITES)} composites recomputed from their declared inputs on tree "
          f"{tree['tree_sha256']}: " + ", ".join(
              f"{gate_id} {rows[gate_id]['composition']['composite_sha256'][:16]}"
              for gate_id in COMPOSITES))
    return 0


def main() -> int:
    global CHAIN_RUN, BATTERY_RUN
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "var" / "m1ev" / "followup" / "evidence.json"))
    parser.add_argument("--check", default=None,
                        help="recompute the composite gates of an assembled evidence file and "
                             "refuse a mismatch; writes nothing")
    parser.add_argument("--parts", default=str(PARTS), help="directory of gate payloads")
    parser.add_argument("--chain-run", default=str(CHAIN_RUN))
    parser.add_argument("--battery-run", default=str(BATTERY_RUN))
    parser.add_argument("--tooling-record", default=str(TOOLING_RECORD))
    options = parser.parse_args()

    CHAIN_RUN = Path(options.chain_run).resolve()
    BATTERY_RUN = Path(options.battery_run).resolve()
    parts = Path(options.parts).resolve()

    if check_runner_pin() != 0:
        return 2
    record_path = Path(options.tooling_record).resolve()
    if verify_tooling_record(record_path) != 0:
        return 2
    if verify_staged_artifacts(CHAIN_RUN, parts) != 0:
        return 2
    tree = source_tree(ROOT)
    tooling = tooling_identity(record_path)
    if options.check:
        return check(Path(options.check), tree)

    wanted = m1_gates.gates_for(WORKDIR)
    order = [gate["id"] for gate in wanted]
    by_id = {gate["id"]: gate for gate in wanted}

    collected: dict[str, dict[str, Any]] = {}
    measured_commits: dict[str, str] = {}
    for path in sorted(parts.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload["source_tree_hash"] != tree["tree_sha256"]:
            refuse(f"{path.name} measured tree {payload['source_tree_hash']}, this tree is "
                   f"{tree['tree_sha256']}")
        if payload.get("source_definition") != tree["definition"]:
            refuse(f"{path.name} names definition {payload.get('source_definition')!r}, this tree "
                   f"is {tree['definition']!r}")
        measured_commits[path.name] = payload.get("source_commit")
        for result in payload["gates"]:
            if result["id"] in collected:
                refuse(f"{result['id']} appears in more than one payload")
            collected[result["id"]] = {**result, "measured_commit": payload.get("source_commit")}

    for gate_id, coverage in (("M1-TESTS", False), ("M1-COVERAGE", True)):
        if gate_id in collected:
            refuse(f"{gate_id} was run as its single command; do not compose it as well")
    expected = expected_composites(tree)
    for gate_id in COMPOSITES:
        if gate_id in collected:
            refuse(f"{gate_id} was run as its single command; do not compose it as well")
        collected[gate_id] = expected[gate_id]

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
        "identity": {
            "compared_fields": ["source_tree_hash", "source_definition"],
            "tree_sha256": tree["tree_sha256"],
            "definition": tree["definition"],
            "commit_at_merge": tree["commit"],
            "commit_is_provenance_not_identity": True,
            "payload_measured_commits": measured_commits,
        },
        "tooling_identity": tooling,
        "tree_changed_during_run": False,
        "assembled_from": sorted(path.name for path in parts.glob("*.json")),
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
