#!/usr/bin/env python3
"""The identity of the evidence tooling, computed by a runner that is not part of it.

Round 10's finding: v2-workflows covers src/, tests/, scripts/ and fixtures/, so the merger at
var/followup/gates_merge.py and the chain at var/followup/chain.py sit outside it. Two equal
v2-workflows digests prove the measured source tree was identical across two commits; they do not
prove that the tool deciding whether evidence is admitted stayed identical. This file is the separate
identity for that tooling.

Rules, all of them mechanical, because round 11 asked for rules rather than ideas:

  * the identified set is by job, not directory: every Python file under scripts/ and tests/,
    src/pipe/selfbundle.py (which computes the source digest itself), and every Python file under
    var/followup/ except this runner;
  * this runner is out of its own manifest by rule (the identifier must not be the identified) and its
    exact bytes are pinned elsewhere: var/followup/gates_merge.py carries RUNNER_PIN and
    tests/test_tooling_identity.py carries the same pin, so a changed runner is refused by a check it
    cannot rewrite;
  * every operation is a named entry point plus the transitive import closure of that entry point
    inside this repository. Sources, imported helpers and schemas that the closure reaches are in the
    subset; anything the closure reaches that is not in the manifest is an unclassified deciding
    dependency and is refused; a third-party import that is not in PINNED_EXTERNALS is refused; a
    manifest file that no operation reaches must be classified with a reason or it is refused;
  * the external inputs an operation reads and does not own are listed with their hashes, so what is
    deliberately outside the identity is pinned rather than ignored.

tooling-v1: one line per file, "<sha256>  <path>", sorted by path, newline-joined with one trailing
newline; the digest is the sha256 of that text. It is a separate definition from v2-workflows and
neither redefines the other.

    python3 var/followup/tooling_identity.py --write
    python3 var/followup/tooling_identity.py --check FILE
    python3 var/followup/tooling_identity.py --self-test
    python3 var/followup/tooling_identity.py --externals
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RECORD = ROOT / "var" / "delta" / "evidence" / "tooling-identity.json"
TOOLING_DEFINITION = "tooling-v1"
# What the tooling measures rather than is: those files are pinned by v2-workflows and, per operation,
# by hash as that operation's source inputs.
SOURCE_SCOPES = ("src/", "fixtures/")
RUNNER = "var/followup/tooling_identity.py"

# Third-party imports the closure may reach. A name that is not here and does not resolve to a file
# in this repository is an unclassified dependency, and the identity refuses rather than guesses.
PINNED_EXTERNALS: dict[str, str] = {
    "psycopg": "3.3.9",
    "pgserver": "0.1.4",
    "pytest": "9.2.0",
    "yaml": "5.4.1",
}

# Manifest files no operation reaches, each with the reason it is still tooling. Anything else that
# no operation reaches is refused.
CLASSIFIED_OUTSIDE: dict[str, str] = {
    "scripts/gen_prd_schema.py": (
        "M4 schema generator: writes schemas/prd.schema.json with the stack enum derived from the pack "
        "registry, and a test runs it to prove regeneration is byte-identical; no evidence operation "
        "reaches it, and it is in the manifest so a change alters the tooling identity"),
    "scripts/gen_feasibility_view.py": (
        "M4 derived view: writes the requirements stage's feasibility.json from the PRD's own "
        "feasibility section so the two cannot disagree silently; no evidence operation reaches it, "
        "and it is in the manifest so a change alters the tooling identity"),
    "scripts/contrast_matrix.py": (
        "M4 contrast computation: computes the ratio for every token pair the component set uses, and the "
        "committed matrix is its output rather than a table typed by hand; no evidence operation reaches "
        "it, and it is in the manifest so a change alters the tooling identity"),
    "scripts/prepush_check.py": (
        "Local pre-push check: runs the fast gates job's steps in order on this box, so a push is tested "
        "against the same commands CI runs; no evidence operation reaches it, and it is in the manifest "
        "so a change alters the tooling identity"),
    "scripts/build_design_css.py": (
        "M4 design stylesheet generator: writes design/app.css from the tokens so no colour literal is "
        "authored by hand, and the manifest check reads the result; no evidence operation reaches it, "
        "and it is in the manifest so a change alters the tooling identity"),
    "scripts/check_design_manifest.py": (
        "M4 design manifest check: proves every declared component state is rendered and every token "
        "pair has a user, run by the design tests rather than by an evidence operation, and in the "
        "manifest so a change alters the tooling identity"),
    "scripts/make_m4_design_plants.py": (
        "M4 design plant generator: derives each planted mockup from the committed screen by one "
        "declared mutation; no evidence operation reaches it, and it is in the manifest so a change "
        "alters the tooling identity"),
    "scripts/make_m4_plants.py": (
        "M4 plant generator: derives each seeded-defect plant from the clean control by one declared "
        "mutation, so the one-section diff is produced rather than asserted; no evidence operation "
        "reaches it, and it is in the manifest so a change alters the tooling identity"),
    "scripts/m4_capture_gate.py": (
        "M4 evidence capture: runs a producer through the reviewed gate sandbox and records its argv, "
        "exit code and exact stdout for the evidence pack; no evidence operation reaches it, and it "
        "is in the manifest so a change alters the tooling identity"),
    "scripts/m3_evidence.py": ("independent unsigned M3 artifact indexer; no measured gate operation reaches it"),
    "scripts/m3_pack_contract.py": (
        "stand-alone toy-pack certification; no evidence operation reaches it, but it remains "
        "in the manifest so changes alter the tooling identity"),
    "scripts/m1_runner_sweep_summary.py": "the runner-sweep summary producer: it composes the eight shard records the mutation harness wrote into the one summary the checklist writer quotes, so no evidence operation runs it; it is in the manifest so a change to it is caught like any other tooling change",
    "scripts/browser_worker.py": "the browser worker's development driver: it drives a signed-in chat session through the cloud-browser CLI to make one real model call where no API key exists; no evidence operation runs it, it is not an adapter and not production, and it is in the manifest so a change to it is still caught",
    "scripts/run_bakeoff.py": "the bake-off driver: it makes live provider calls through the production execution path and writes bakeoff_result; no evidence operation runs it, and it is in the manifest so a change to it is caught by the tooling digest",
    "scripts/build_egress_allowlist.py": "the egress allowlist generator: it reads the registry and writes fixtures/egress_allowlist.json, which the transport reads before a confidential call; no evidence operation runs it, and it is in the manifest so a change to it is caught by the tooling digest",
    "scripts/m2_row_state.py": "the M2 row-state dump and loader: it dumps the narrow set of tables the eight row builders read beside the battery's evidence and loads them only when the manifest's tree hash is the tree being written; no evidence operation runs it, and it is in the manifest so a change to it is caught by the tooling digest",
    "scripts/m2_capture.py": "the M2-CANARY capture assembler: it turns the canary job's traces into the capture the row cites, through the shipped classifier in src/pipe/canary.py, and names the run and commit it came from; no evidence operation runs it, and it is in the manifest so a change to it is caught by the tooling digest",
    "scripts/inspect_call_paths.py": "the step 10 call-path inspection: a reviewer's instrument that no evidence operation runs, so no operation reaches it; it is in the manifest so a change to its searches is caught like any other tooling change",
    "var/followup/fix_plant_script.py": "one-off plant or patch helper used to prove a test bites; it sits on no evidence path, and it is in the manifest so a change to it is still caught",
    "var/followup/fix_tests.py": "one-off plant or patch helper used to prove a test bites; it sits on no evidence path, and it is in the manifest so a change to it is still caught",
    "var/followup/patch_resume.py": "one-off plant or patch helper used to prove a test bites; it sits on no evidence path, and it is in the manifest so a change to it is still caught",
    "var/followup/patch_resume2.py": "one-off plant or patch helper used to prove a test bites; it sits on no evidence path, and it is in the manifest so a change to it is still caught",
    "var/followup/patch_resume_tests.py": "one-off plant or patch helper used to prove a test bites; it sits on no evidence path, and it is in the manifest so a change to it is still caught",
    "var/followup/patch_resume_tests2.py": "one-off plant or patch helper used to prove a test bites; it sits on no evidence path, and it is in the manifest so a change to it is still caught",
    "var/followup/plants_all.py": "one-off plant or patch helper used to prove a test bites; it sits on no evidence path, and it is in the manifest so a change to it is still caught",
    "var/followup/restore_and_fix.py": "one-off plant or patch helper used to prove a test bites; it sits on no evidence path, and it is in the manifest so a change to it is still caught",
    "var/followup/resume_plants.py": "one-off plant or patch helper used to prove a test bites; it sits on no evidence path, and it is in the manifest so a change to it is still caught",
    "var/followup/split_plants.py": "one-off plant or patch helper used to prove a test bites; it sits on no evidence path, and it is in the manifest so a change to it is still caught",
    "var/followup/old_gates_merge.py": "the frozen pre-amendment merger, kept to show what the amendment changed; it decides nothing now and sits on no evidence path",
    "scripts/ci_local.py": "not on any evidence path: an authoring, analysis or one-off proof script; still in the manifest, so a change to it is caught by the tooling digest",
    "scripts/delta_proof.py": "not on any evidence path: an authoring, analysis or one-off proof script; still in the manifest, so a change to it is caught by the tooling digest",
    "scripts/extract_catalog.py": "not on any evidence path: an authoring, analysis or one-off proof script; still in the manifest, so a change to it is caught by the tooling digest",
    "scripts/m1_bundle.py": "not on any evidence path: an authoring, analysis or one-off proof script; still in the manifest, so a change to it is caught by the tooling digest",
    "scripts/m1_checklist_evidence.py": "not on any evidence path: an authoring, analysis or one-off proof script; still in the manifest, so a change to it is caught by the tooling digest",
    "scripts/m1_delta_bundle.py": "not on any evidence path: an authoring, analysis or one-off proof script; still in the manifest, so a change to it is caught by the tooling digest",
    "scripts/m1_record_takeover.py": "not on any evidence path: an authoring, analysis or one-off proof script; still in the manifest, so a change to it is caught by the tooling digest",
    "scripts/m1_review_history.py": "not on any evidence path: an authoring, analysis or one-off proof script; still in the manifest, so a change to it is caught by the tooling digest",
    "scripts/make_stub_fixtures.py": "not on any evidence path: an authoring, analysis or one-off proof script; still in the manifest, so a change to it is caught by the tooling digest",
    "scripts/step1_activation_proof.py": "not on any evidence path: an authoring, analysis or one-off proof script; still in the manifest, so a change to it is caught by the tooling digest",
    "scripts/update_catalog_m1.py": "not on any evidence path: an authoring, analysis or one-off proof script; still in the manifest, so a change to it is caught by the tooling digest",
    "scripts/update_goldens.py": "not on any evidence path: an authoring, analysis or one-off proof script; still in the manifest, so a change to it is caught by the tooling digest",
    "scripts/workflow_lint.py": "not on any evidence path: an authoring, analysis or one-off proof script; still in the manifest, so a change to it is caught by the tooling digest",
    "scripts/write_m0_docs.py": "not on any evidence path: an authoring, analysis or one-off proof script; still in the manifest, so a change to it is caught by the tooling digest",
    "scripts/m4_probes/clean_pairs.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and committed "
        "as the record of how that number was produced; no evidence operation reaches it, and it is in "
        "the manifest so a change to a probe alters the tooling identity"),
    "scripts/m4_probes/count_design_captures.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and committed "
        "as the record of how that number was produced; no evidence operation reaches it, and it is in "
        "the manifest so a change to a probe alters the tooling identity"),
    "scripts/m4_probes/count_props.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and committed "
        "as the record of how that number was produced; no evidence operation reaches it, and it is in "
        "the manifest so a change to a probe alters the tooling identity"),
    "scripts/m4_probes/declare_rendered2.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and committed "
        "as the record of how that number was produced; no evidence operation reaches it, and it is in "
        "the manifest so a change to a probe alters the tooling identity"),
    "scripts/m4_probes/discriminate2.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and committed "
        "as the record of how that number was produced; no evidence operation reaches it, and it is in "
        "the manifest so a change to a probe alters the tooling identity"),
    "scripts/m4_probes/finish_limits.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and committed "
        "as the record of how that number was produced; no evidence operation reaches it, and it is in "
        "the manifest so a change to a probe alters the tooling identity"),
    "scripts/m4_probes/fix_colours2.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and committed "
        "as the record of how that number was produced; no evidence operation reaches it, and it is in "
        "the manifest so a change to a probe alters the tooling identity"),
    "scripts/m4_probes/fix_focus_var.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and committed "
        "as the record of how that number was produced; no evidence operation reaches it, and it is in "
        "the manifest so a change to a probe alters the tooling identity"),
    "scripts/m4_probes/focus_record2.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and committed "
        "as the record of how that number was produced; no evidence operation reaches it, and it is in "
        "the manifest so a change to a probe alters the tooling identity"),
    "scripts/m4_probes/focus_rule.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and committed "
        "as the record of how that number was produced; no evidence operation reaches it, and it is in "
        "the manifest so a change to a probe alters the tooling identity"),
    "scripts/m4_probes/keep_rules.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and committed "
        "as the record of how that number was produced; no evidence operation reaches it, and it is in "
        "the manifest so a change to a probe alters the tooling identity"),
    "scripts/m4_probes/limits_matrix.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and committed "
        "as the record of how that number was produced; no evidence operation reaches it, and it is in "
        "the manifest so a change to a probe alters the tooling identity"),
    "scripts/m4_probes/literal_names3.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and committed "
        "as the record of how that number was produced; no evidence operation reaches it, and it is in "
        "the manifest so a change to a probe alters the tooling identity"),
    "scripts/m4_probes/narrow_plant.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and committed "
        "as the record of how that number was produced; no evidence operation reaches it, and it is in "
        "the manifest so a change to a probe alters the tooling identity"),
    "scripts/m4_probes/patch_g204.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and committed "
        "as the record of how that number was produced; no evidence operation reaches it, and it is in "
        "the manifest so a change to a probe alters the tooling identity"),
    "scripts/m4_probes/shm_meminfo.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and committed "
        "as the record of how that number was produced; no evidence operation reaches it, and it is in "
        "the manifest so a change to a probe alters the tooling identity"),
    "scripts/m4_probes/shm_record.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and committed "
        "as the record of how that number was produced; no evidence operation reaches it, and it is in "
        "the manifest so a change to a probe alters the tooling identity"),
    "scripts/m4_probes/smoke_plan.py": (
        "M4 measurement probe: run by hand once to take a measurement the definition needs, and committed "
        "as the record of how that number was produced; no evidence operation reaches it, and it is in "
        "the manifest so a change to a probe alters the tooling identity"),
}

CHAIN_RUN = "var/runs/20261208T145845Z-followup-chain-9d296ac0"
BATTERY_RUN = "var/runs/20261208T151259Z-settled-followup-9d296ac0"

OPERATIONS: dict[str, dict[str, Any]] = {
    "payload-assembly": {
        "entry_points": ["scripts/m1_gates.py"],
        "boundary": ("one gates invocation: it chooses the gate, runs the command and writes the "
                     "payload the merger later reads"),
        "reads": ["var/m1ev/followup/work/coverage.xml", "var/m1ev/followup/work/coverage.json"],
    },
    "merge": {
        "entry_points": ["var/followup/gates_merge.py"],
        "boundary": "one merge invocation: it reads the payloads and writes evidence.json",
        "reads": ["var/m1ev/followup/parts/*.json", "var/followup/chain/commands.jsonl",
                  f"{CHAIN_RUN}/run.json", f"{CHAIN_RUN}/junit.xml", f"{CHAIN_RUN}/coverage.xml",
                  f"{CHAIN_RUN}/coverage.json", f"{CHAIN_RUN}/state.py.jsonl",
                  f"{BATTERY_RUN}/run.json", "var/delta/evidence/tooling-identity.json"],
    },
    "check": {
        "entry_points": ["var/followup/gates_merge.py"],
        "boundary": "one --check invocation: it recomputes the composites and writes nothing",
        "reads": ["var/m1ev/followup/evidence.json", "var/followup/chain/commands.jsonl",
                  f"{CHAIN_RUN}/junit.xml", f"{CHAIN_RUN}/coverage.xml",
                  f"{CHAIN_RUN}/coverage.json", f"{CHAIN_RUN}/state.py.jsonl",
                  f"{BATTERY_RUN}/run.json"],
    },
    "chain-record": {
        "entry_points": ["var/followup/chain.py"],
        "boundary": ("one chain step: it runs one measured command and writes the execution facts "
                     "for it into commands.jsonl and run.json"),
        "reads": ["var/followup/chain/state.json", "var/followup/chain/commands.jsonl",
                  "fixtures/m1_checklist.json"],
        "collection_roots": ["tests"],
    },
    "battery-measurement": {
        "entry_points": ["scripts/m1_battery_run.py"],
        "boundary": ("one battery invocation: it decides which tests run, how results are collected "
                     "and how the artifacts are represented"),
        "reads": ["var/delta/checklist-run.txt", "fixtures/m1_checklist.json"],
        "collection_roots": ["tests"],
    },
}


def refuse(message: str) -> None:
    raise SystemExit(f"REFUSED: {message}")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def tooling_paths(root: Path = ROOT) -> list[str]:
    """Every file that can change a number, a pass/fail or an admission decision."""
    paths: set[str] = set()
    for name in ("scripts", "tests", "var/followup"):
        base = root / name
        if base.is_dir():
            for child in sorted(base.rglob("*.py")):
                paths.add(str(child.relative_to(root)))
    paths.add("src/pipe/selfbundle.py")
    paths.discard(RUNNER)
    return sorted(paths)


def manifest(root: Path = ROOT) -> tuple[dict[str, str], str]:
    files = {path: sha256_file(root / path) for path in tooling_paths(root)}
    text = "".join(f"{digest}  {path}\n" for path, digest in sorted(files.items()))
    return files, text


def digest_of(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def subset_digest(files: dict[str, str], paths: list[str]) -> str:
    text = "".join(f"{files[path]}  {path}\n" for path in sorted(paths) if path in files)
    return digest_of(text)


def module_path(name: str, root: Path) -> str | None:
    """The repository file an import name resolves to, or None."""
    rel = name.replace(".", "/")
    top = name.split(".")[0]
    for candidate in (f"src/{rel}.py", f"src/{rel}/__init__.py", f"{rel}.py",
                      f"{rel}/__init__.py", f"scripts/{top}.py", f"tests/{rel}.py",
                      f"tests/{top}.py", f"var/followup/{top}.py"):
        if (root / candidate).is_file():
            return candidate
    return None


def imported_names(path: Path) -> list[str]:
    """Every module name a file imports, at module level or inside a function."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError as broken:
        refuse(f"{path.name} does not parse, so its imports cannot be classified: {broken}")
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.append(node.module)
            names.extend(f"{node.module}.{alias.name}" for alias in node.names)
    return names


def closure(entry: str, root: Path = ROOT) -> tuple[set[str], dict[str, str], list[str]]:
    """(repo files reached, external names reached, unclassified repo dependencies)."""
    reached: set[str] = set()
    external: dict[str, str] = {}
    unclassified: list[str] = []
    queue = [entry]
    while queue:
        current = queue.pop()
        if current in reached:
            continue
        reached.add(current)
        path = root / current
        if not path.is_file():
            continue
        for name in imported_names(path):
            resolved = module_path(name, root)
            if resolved is not None:
                if resolved not in reached:
                    queue.append(resolved)
                continue
            if "." in name and module_path(name.rsplit(".", 1)[0], root) is not None:
                continue  # module.function, not module.module
            top = name.split(".")[0]
            if top in sys.stdlib_module_names:
                continue
            if top in PINNED_EXTERNALS:
                external[top] = PINNED_EXTERNALS[top]
                continue
            if top in ("__future__",):
                continue
            unclassified.append(f"{current} imports {name!r}, which is neither in the manifest nor "
                                "a pinned external")
    return reached, external, unclassified


def gate_command_paths(root: Path = ROOT) -> list[str]:
    sys.path.insert(0, str(root / "src"))
    sys.path.insert(0, str(root / "scripts"))
    import m1_gates  # noqa: E402

    workdir = root / "var" / "m1ev" / "followup" / "work"
    used: set[str] = set()
    for gate in m1_gates.gates_for(workdir):
        for argument in gate["cmd"]:
            if not isinstance(argument, str):
                continue
            target = argument.split("::", 1)[0]
            if target.endswith(".py") and (root / target).is_file():
                used.add(target)
    return sorted(used)


def external_inputs(patterns: list[str], root: Path = ROOT) -> list[dict[str, Any]]:
    """The inputs an operation reads and does not own, each pinned by hash."""
    pinned: list[dict[str, Any]] = []
    for pattern in patterns:
        matches = sorted(root.glob(pattern)) if any(ch in pattern for ch in "*?[") else [root / pattern]
        for match in matches:
            if not match.is_file():
                continue
            pinned.append({"path": str(match.relative_to(root)),
                           "sha256": sha256_file(match),
                           "bytes": match.stat().st_size})
    return pinned


def operations(root: Path = ROOT, files: dict[str, str] | None = None) -> dict[str, Any]:
    """Each operation's subset, generated from its entry points and import closure."""
    files = files if files is not None else manifest(root)[0]
    out: dict[str, Any] = {}
    unclassified: list[str] = []
    reached_any: set[str] = set()
    for name, spec in sorted(OPERATIONS.items()):
        entries = list(spec["entry_points"])
        if name == "payload-assembly":
            entries = sorted(set(entries) | set(gate_command_paths(root)))
        for root_dir in spec.get("collection_roots", []):
            entries.extend(sorted(str(path.relative_to(root))
                                  for path in (root / root_dir).rglob("*.py")))
        reached: set[str] = set()
        externals: dict[str, str] = {}
        for entry in entries:
            got, ext, bad = closure(entry, root)
            reached |= got
            externals.update(ext)
            unclassified.extend(bad)
        outside = sorted(path for path in reached if path not in files and path != RUNNER)
        source_inputs = [path for path in outside if path.startswith(SOURCE_SCOPES)]
        for path in outside:
            if path in source_inputs:
                continue
            unclassified.append(f"{path} is reached by {name} and is in neither the manifest nor the "
                                "measured source tree")
        reached_any |= reached
        paths = sorted(path for path in reached if path in files)
        out[name] = {
            "entry_points": entries,
            "boundary": spec["boundary"],
            "inclusion_rule": ("the entry point plus the transitive import closure inside this "
                               "repository, resolved from the file's own AST; a declared collection "
                               "root (what pytest collects when this operation runs) is included "
                               "whole; third-party imports must be in PINNED_EXTERNALS or the "
                               "identity refuses"),
            "collection_roots": spec.get("collection_roots", []),
            "paths": paths,
            "file_count": len(paths),
            "digest": subset_digest(files, paths),
            "externals": externals,
            "external_inputs": external_inputs(spec["reads"], root),
            "source_inputs": [{"path": path, "sha256": files.get(path) or sha256_file(root / path)}
                              for path in source_inputs],
            "reads": spec["reads"],
        }
    unreached = sorted(path for path in files if path not in reached_any)
    for path in unreached:
        if path in CLASSIFIED_OUTSIDE:
            continue
        unclassified.append(f"{path} is tooling by rule and no operation reaches it, and it is not "
                            "classified outside")
    return {"operations": out, "unclassified": sorted(set(unclassified)),
            "classified_outside": {path: CLASSIFIED_OUTSIDE[path] for path in unreached
                                   if path in CLASSIFIED_OUTSIDE},
            "union_equals_manifest": sorted(reached_any & set(files)) == sorted(files),
            "union_plus_classified_equals_manifest":
                sorted((reached_any & set(files)) | {p for p in files if p in CLASSIFIED_OUTSIDE})
                == sorted(files)}


def identity(root: Path = ROOT) -> dict[str, Any]:
    files, text = manifest(root)
    ops = operations(root, files)
    if ops["unclassified"]:
        for problem in ops["unclassified"]:
            print(f"REFUSED: {problem}", file=sys.stderr)
        raise SystemExit("REFUSED: the tooling identity cannot be computed while a dependency or a "
                         "deciding file is unclassified")
    head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True,
                          text=True, check=False).stdout.strip()
    status = subprocess.run(["git", "-C", str(root), "status", "--porcelain"], capture_output=True,
                            text=True, check=False).stdout.strip()
    runner_path = root / RUNNER
    return {
        "definition": TOOLING_DEFINITION,
        "definition_text": ("one line per file, '<sha256>  <path>', sorted by path, newline-joined "
                            "with one trailing newline; sha256 of that text"),
        "digest": digest_of(text),
        "file_count": len(files),
        "files": files,
        "manifest": text,
        "operations": ops["operations"],
        "classified_outside": ops["classified_outside"],
        "union_equals_manifest": ops["union_equals_manifest"],
        "union_plus_classified_equals_manifest": ops["union_plus_classified_equals_manifest"],
        "runner": RUNNER,
        "runner_sha256": sha256_file(runner_path) if runner_path.is_file() else "",
        "runner_excluded_because": ("the identifier must not be the identified: this runner hashes "
                                    "and compares, it makes no admission decision, and its exact "
                                    "bytes are pinned in var/followup/gates_merge.py (RUNNER_PIN) "
                                    "and in tests/test_tooling_identity.py, so a changed runner is "
                                    "refused by a check it cannot rewrite"),
        "commit": head,
        "worktree_clean": not status,
        "computed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "root": str(root),
    }


def declared(record: dict[str, Any]) -> dict[str, Any]:
    if "tooling_identity" in record:
        return record["tooling_identity"]
    return record


def check(path: Path, root: Path = ROOT) -> int:
    """Recompute the tooling identity now and refuse anything but the declared one."""
    if not path.is_file():
        refuse(f"{path} is not a file")
    document = json.loads(path.read_text(encoding="utf-8"))
    said = declared(document)
    now = identity(root)
    problems: list[str] = []
    if said.get("definition") != TOOLING_DEFINITION:
        problems.append(f"declared definition {said.get('definition')!r} is not "
                        f"{TOOLING_DEFINITION!r}")
    if said.get("digest") != now["digest"]:
        problems.append(f"declared tooling digest {said.get('digest')} and this tooling computes "
                        f"{now['digest']}")
    said_files = said.get("files") or {}
    if not said_files:
        print(f"note: {path.name} declares the tooling identity without a per-file manifest, so "
              "only its digest, definition and operations are compared", file=sys.stderr)
    for name in sorted(set(said_files) | (set(now["files"]) if said_files else set())):
        if name not in said_files:
            problems.append(f"{name} is tooling now and was not in the declared manifest")
        elif name not in now["files"]:
            problems.append(f"{name} was in the declared manifest and is not tooling now")
        elif said_files[name] != now["files"][name]:
            problems.append(f"{name} hashes to {now['files'][name]} now and was declared as "
                            f"{said_files[name]}")
    for operation, entry in sorted((said.get("operations") or {}).items()):
        mine = now["operations"].get(operation)
        if mine is None:
            problems.append(f"declared operation {operation} is not an operation now")
            continue
        if entry.get("digest") != mine["digest"]:
            problems.append(f"operation {operation}: declared {entry.get('digest')} and recomputes "
                            f"to {mine['digest']}")
        if sorted(entry.get("paths") or []) != mine["paths"]:
            problems.append(f"operation {operation}: declared paths differ from the closure now")
    if problems:
        for problem in problems[:20]:
            print(f"REFUSED: {problem}", file=sys.stderr)
        return 2
    print(f"OK: tooling {TOOLING_DEFINITION} {now['digest']} over {now['file_count']} files matches "
          f"{path.name}; operations " + ", ".join(
              f"{name} {entry['digest'][:16]}" for name, entry in sorted(now["operations"].items())))
    return 0


def self_test(root: Path = ROOT) -> int:
    """A quick check. The real cases live in tests/test_tooling_identity.py, inside the measured set."""
    failures = 0

    def case(name: str, ok: bool, detail: str = "") -> None:
        nonlocal failures
        if not ok:
            failures += 1
        print(f"{'PASS' if ok else 'FAIL'} {name}" + (f"  {detail}" if detail else ""))

    first = identity(root)
    case("deterministic digest", first["digest"] == identity(root)["digest"], first["digest"])
    case("runner outside its own manifest", RUNNER not in first["files"], f"{first['file_count']} files")
    case("every operation has a subset and a digest",
         all(entry["paths"] and entry["digest"] for entry in first["operations"].values()),
         ", ".join(sorted(first["operations"])))
    print(f"{'FAILED' if failures else 'OK'}: {failures} case(s) failed")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", default=None)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--print", action="store_true")
    parser.add_argument("--externals", action="store_true",
                        help="print the third-party imports the closure reaches, with versions")
    options = parser.parse_args()

    if options.externals:
        found: dict[str, str] = {}
        bad: list[str] = []
        for name, spec in sorted(OPERATIONS.items()):
            entries = list(spec["entry_points"])
            if name == "payload-assembly":
                entries = sorted(set(entries) | set(gate_command_paths()))
            for entry in entries:
                _, ext, problem = closure(entry)
                found.update(ext)
                bad.extend(problem)
        import importlib.metadata as md
        for top in sorted({line.split(" imports '")[1].split("'")[0].split(".")[0] for line in bad}):
            try:
                found[top] = md.version(top)
            except md.PackageNotFoundError:
                found[top] = "unknown"
        print(json.dumps(found, indent=2, sort_keys=True))
        return 0
    if options.self_test:
        return self_test()
    if options.check:
        return check(Path(options.check))
    record = identity()
    if options.print:
        print(json.dumps({k: v for k, v in record.items() if k != "manifest"}, indent=2))
        return 0
    if options.write:
        RECORD.parent.mkdir(parents=True, exist_ok=True)
        RECORD.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        print(f"wrote {RECORD.relative_to(ROOT)}: {TOOLING_DEFINITION} {record['digest']} over "
              f"{record['file_count']} files")
        for name, entry in sorted(record["operations"].items()):
            print(f"  {name:<20} {entry['digest'][:16]}  {entry['file_count']} files  "
                  f"{len(entry['external_inputs'])} pinned inputs")
        return 0
    parser.error("one of --write, --check, --self-test, --print or --externals is required")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
