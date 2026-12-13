#!/usr/bin/env python3
"""Run the M1 gate battery and write the evidence the bundle renders.

Every gate is a real command run in this tree, now (M1 review D-20). Nothing is read
back from a previous run's cache: the mutation gate runs the harness, the threshold
gates run a checker over the coverage report this run produced, and the migration and
schema gates touch a real database. Each result carries its exit code, start time,
tool version and the hash of the source tree it ran against, so a stale result cannot
be presented as a fresh one.

    python3 scripts/m1_gates.py --out var/m1ev/evidence.json

Exit code is 0 only when every gate passed and the tree did not change during the run.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pipe import selfbundle  # noqa: E402

PYTHON = sys.executable

# D-33: runner.py has 37 mutants and one mutant's kill suite takes about 9 seconds. The
# module is mutated in fixed shards so every shard fits one command's time limit.
RUNNER_SHARDS = 8


def _gate(gate_id: str, name: str, cmd: list[str], version: int, reason: str = "",
          blocking: bool = True) -> dict[str, Any]:
    return {"id": gate_id, "name": name, "cmd": cmd, "version": version,
            "version_reason": reason, "blocking": blocking}


def gates_for(workdir: Path) -> list[dict[str, Any]]:
    """The battery, in run order: later gates read what earlier ones wrote."""
    tests_xml = workdir / "tests.xml"
    coverage_xml = workdir / "coverage.xml"
    return [
        _gate("M1-INVENTORY", "the checklist's tree-derived lines match this tree's inventory",
              [PYTHON, "scripts/m1_checklist_evidence.py", "--check-inventory"], 1,
              "new in the checklist ordering leg: the migration range and the gate-gap count are "
              "read from the tree and validated against a second, independent reading of the same "
              "directory. It reads no run, so it is the one gate that can run before the suite and "
              "before any battery exists, which is what makes generation precede validation"),
        _gate("M1-TESTS", "the whole suite under the project's configured command",
              [PYTHON, "-m", "pytest", f"--junitxml={tests_xml}"], 3,
              "v3 (round 4): writes a JUnit report so M1-CLAIMS can prove each cited test "
              "exists and passed in this run"),
        _gate("M1-TYPECHECK", "mypy strict over src", [PYTHON, "-m", "mypy", "src"], 1),
        _gate("M1-LINT", "ruff over src, tests and scripts",
              [PYTHON, "-m", "ruff", "check", "src", "tests", "scripts"], 1),
        _gate("M1-COVERAGE", "line coverage per module, with an XML report for the threshold gates",
              [PYTHON, "-m", "pytest", "--cov=pipe", "--cov-report=term",
               f"--cov-report=xml:{coverage_xml}"], 2,
              "v2 (round 4): also writes coverage.xml, which the threshold gates read"),
        _gate("M1-COVERAGE-STATE", "state.py line coverage at 90% or more",
              [PYTHON, "scripts/check_threshold.py", "--coverage-xml", str(coverage_xml),
               "--module", "state.py", "--min", "90"], 2,
              "v2 (round 4): a real command with a real exit code, not a 0 ms pseudo-gate"),
        _gate("M1-COVERAGE-INVALIDATION", "invalidation.py line coverage at 90% or more",
              [PYTHON, "scripts/check_threshold.py", "--coverage-xml", str(coverage_xml),
               "--module", "invalidation.py", "--min", "90"], 2,
              "v2 (round 4): a real command with a real exit code"),
        _gate("M1-MUTATION-STATE", "automated mutation score over state.py",
              [PYTHON, "tests/mutation/run_mutations.py", "--fresh", "--module", "state.py",
               "--results", str(workdir / "mutations-state.jsonl")], 2,
              "v2 (round 4): mutates at AST positions, runs the tests itself, records survivors "
              "honestly; no --report over a cache from an earlier run. One module per gate, "
              "because a whole-tree run does not fit one command's time limit"),
        _gate("M1-MUTATION-INVALIDATION", "automated mutation score over invalidation.py",
              [PYTHON, "tests/mutation/run_mutations.py", "--fresh", "--module", "invalidation.py",
               "--results", str(workdir / "mutations-invalidation.jsonl")], 2,
              "v2 (round 4): same harness, second module. runner.py is NOT mutated in this "
              "battery: it has 37 mutants and one mutant's kill suite takes about 9 seconds, "
              "so a complete run is about six minutes and cannot finish inside this "
              "environment's per-command limit. The harness supports it with --module "
              "runner.py; the round-4 summary records the gap rather than a weaker claim"),
        *[
            _gate(f"M1-MUTATION-RUNNER-S{shard}",
                  f"automated mutation score over runner.py, shard {shard} of {RUNNER_SHARDS}",
                  [PYTHON, "tests/mutation/run_mutations.py", "--fresh", "--module", "runner.py",
                   "--shard", f"{shard}/{RUNNER_SHARDS}",
                   "--results", str(workdir / f"mutations-runner-s{shard}.jsonl")], 1,
                  "new in the hand-fixed delta: D-33. runner.py's 37 mutants do not fit one "
                  "command's time limit, so the module is mutated in fixed shards that together "
                  "cover every mutant; a shard that does not run all of its mutants exits non-zero")
            for shard in range(1, RUNNER_SHARDS + 1)
        ],
        _gate("M1-MUTATION-INVENTORY", "automated mutation score over migration_inventory.py",
              [PYTHON, "tests/mutation/run_mutations.py", "--fresh", "--module",
               "migration_inventory.py",
               "--results", str(workdir / "mutations-migration_inventory.jsonl")], 1,
              "new in the checklist ordering leg: the inventory's rules (a stray file, a duplicate "
              "round, two names for one round, a missing round, a round with one direction, the "
              "order taken from the integer prefix) are what make the generated pointer "
              "trustworthy, so they are mutated like any other module and every mutant must die"),
        _gate("M1-MUTATION-SELFTEST", "the mutation harness reports a planted survivor as a survivor",
              [PYTHON, "tests/mutation/run_mutations.py", "--self-test"], 1,
              "new in round 4: gate gap 'harness self-test with a planted survivor'"),
        _gate("M1-THRESHOLDS", "the threshold checker fails below its threshold (89 vs 90)",
              [PYTHON, "-m", "pytest", "tests/test_thresholds.py", "-v"], 1,
              "new in round 4: gate gap 'threshold gates that fail below the threshold'"),
        _gate("M1-INVARIANTS", "the section 2.7 invariants, trigger by trigger",
              [PYTHON, "-m", "pytest", "tests/test_db_and_invariants.py", "-v"], 2,
              "v2 (round 4): adds the stage_id trigger (D-23), gate_def immutability (D-21), "
              "TRUNCATE on the history tables and down-file tamper (D-24)"),
        _gate("M1-MIGRATIONS", "migrations apply down and up again",
              [PYTHON, "scripts/migrations_roundtrip.py"], 2,
              "v2 (round 4): a real script with a real exit code, not a 0 ms pseudo-gate"),
        _gate("M1-SCHEMA-EQUALITY", "pg_dump --schema-only is identical after down and up",
              [PYTHON, "scripts/schema_roundtrip.py"], 1,
              "new in round 4: gate gap 'schema equality after down and up'"),
        _gate("M1-PROTECTED-PATHS", "every G.2 class at root, nested, ./ and a/../",
              [PYTHON, "-m", "pytest", "tests/test_protected.py", "-v"], 2,
              "v2 (round 4): any-depth matching, normalisation, escapes and the missing patterns"),
        _gate("M1-BUNDLE-GOLDEN", "independent 4.2 conformance over the golden bundles",
              [PYTHON, "-m", "pytest", "tests/test_conformance.py", "-v"], 1),
        _gate("M1-RESUME", "SIGKILL at attempt, artifacts and gates, plus a random-time kill",
              [PYTHON, "-m", "pytest", "tests/test_kill_matrix.py", "-v"], 3,
              "v3 (round 4): a real SIGKILL of a child process at three named points and a "
              "random-time loop, with attempt, version, idempotency-key and gate-result counts"),
        _gate("M1-CLAIMS", "every verification id cited in the change log exists and passed here",
              [PYTHON, "scripts/verify_claims.py", "--changelog", "fixtures/m1_changelog.json",
               "--junit", str(tests_xml)], 1,
              "new in round 4: D-18, no claim without a test that exists and passed in this bundle"),
        _gate("M1-GATE-SET", "rendered gates match the catalog and the previous bundle",
              [PYTHON, "scripts/gate_set_diff.py"], 1,
              "new in round 4: gate gap 'gate-set diff against the previous approved bundle'"),
        _gate("M1-SECRETS", "no credential-shaped string in the tracked tree, the bundles or the "
              "evidence",
              [PYTHON, "scripts/secret_scan.py"], 1,
              "new with the provider activation: a key was carried by hand while the credential "
              "path was being set up, so the check that no artifact can carry one is a gate in "
              "this battery rather than a promise in a document"),
        _gate("M1-SELFBUNDLE", "the self-bundle module that renders this bundle",
              [PYTHON, "-m", "pytest", "tests/test_selfbundle.py", "-v"], 1),
        _gate("M1-ROUNDS", "round, reviewer and verdict derived from review rows",
              [PYTHON, "-m", "pytest", "tests/test_rounds.py", "-v"], 1,
              "new in round 4: D-22, three recorded rounds and an honest attribution"),
    ]


TOOL_CACHE: dict[str, str] = {}


def tool_version_for(cmd: list[str]) -> str:
    """Ask the tool that will run for its version, once per run."""
    if len(cmd) >= 3 and cmd[1] == "-m":
        key = cmd[2]
        probe = [cmd[0], "-m", cmd[2], "--version"]
    elif len(cmd) >= 2 and cmd[1].endswith(".py"):
        key = Path(cmd[1]).name
        probe = [cmd[0], "-c", "import sys; print('python', sys.version.split()[0])"]
    else:
        key = Path(cmd[0]).name
        probe = [cmd[0], "--version"]
    if key in TOOL_CACHE:
        return TOOL_CACHE[key]
    try:
        done = subprocess.run(probe, cwd=ROOT, capture_output=True, text=True, timeout=60)
        text = (done.stdout or done.stderr).strip().splitlines()
        value = text[0] if text else f"{key} (version unavailable)"
    except Exception as error:  # a probe failure is recorded, not hidden
        value = f"{key} (version probe failed: {error})"
    TOOL_CACHE[key] = value
    return value


def run_gate(gate: dict[str, Any], workdir: Path, tree_hash: str,
             extra_env: dict[str, str]) -> dict[str, Any]:
    started_at = datetime.now(timezone.utc)
    started = time.monotonic()
    env = dict(os.environ)
    env.update(extra_env)
    env["PYTHONPATH"] = str(ROOT / "src")
    proc = subprocess.run(gate["cmd"], cwd=ROOT, capture_output=True, text=True, env=env, timeout=1800)
    duration_ms = int((time.monotonic() - started) * 1000)
    output = f"$ {' '.join(gate['cmd'])}\nexit code: {proc.returncode}\n{proc.stdout}{proc.stderr}"
    return {
        "id": gate["id"], "name": gate["name"], "command": " ".join(gate["cmd"]),
        "status": "pass" if proc.returncode == 0 else "fail",
        "exit_code": proc.returncode, "started_at": started_at.isoformat(),
        "duration_ms": duration_ms, "tool_version": tool_version_for(gate["cmd"]),
        "source_tree_hash": tree_hash, "blocking": gate["blocking"],
        "raw_output": output, "version": gate["version"], "version_reason": gate["version_reason"],
    }


def _cluster_answers(uri: str) -> bool:
    """Whether a cluster actually answers at this URI."""
    import psycopg

    try:
        with psycopg.connect(uri, connect_timeout=3) as conn:
            conn.execute("select 1")
        return True
    except Exception:
        return False


def provision_cluster(workdir: Path) -> str:
    """The DSN the gates run against, proved live before any gate uses it.

    A cluster directory left by an earlier run can still exist after its postmaster is
    gone: pgserver hands back a URI for the directory and nothing answers on it, so every
    database test fails at setup. That reads as 443 broken tests instead of one broken
    provision, and it is the same defect class as a gate that reports green from a cache.
    So the directory is proved live before it is used. An answering cluster is reused; a
    dead one is moved aside with its bytes kept (nothing is deleted) and a fresh cluster
    is started beside it; a fresh cluster that does not answer stops the run here rather
    than handing a dead DSN to the suite.
    """
    import pgserver

    directory = workdir / "pg"
    if directory.exists():
        uri = ""
        try:
            uri = pgserver.get_server(str(directory)).get_uri()
        except Exception:
            uri = ""
        if uri and _cluster_answers(uri):
            return uri
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        aside = workdir / f"pg.stale-{stamp}"
        directory.rename(aside)
        print(f"pg: a cluster directory here does not answer; moved it to {aside.name} "
              f"(kept, not deleted) and starting a fresh one", flush=True)
        # A fresh path, not the vacated one: pgserver memoises a server per data directory,
        # so asking it again for the same path hands back the dead one it just failed on.
        directory = workdir / f"pg-{stamp}"
    uri = pgserver.get_server(str(directory)).get_uri()
    if not _cluster_answers(uri):
        raise SystemExit(
            f"pg: the cluster started at {directory} does not answer; refusing to run the "
            f"gates against a dead DSN")
    return uri


def start_checkout_status(root: Path, tree: dict[str, Any]) -> dict[str, Any]:
    """Separate actual untracked paths from modified tracked files and covered source files."""
    from pathlib import PurePosixPath

    result = subprocess.run(["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"],
                            cwd=root, capture_output=True, check=True)
    entries = iter(result.stdout.decode("utf-8", "surrogateescape").split("\0"))
    untracked, tracked = [], []
    for item in entries:
        if not item:
            continue
        status, path = item[:2], item[3:]
        if status == "??":
            untracked.append(path)
        else:
            tracked.append(path)
            if "R" in status or "C" in status:
                tracked.append(next(entries))
    covered = {name for name, _ in tree["files"]}
    roots = sorted({PurePosixPath(path).parts[0] for path in untracked if path not in covered})
    return {"untracked_paths": sorted(untracked), "modified_tracked_paths": sorted(tracked),
            "untracked_outside_digest_roots": roots,
            "untracked_covered_paths": sorted(set(untracked) & covered)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "var" / "m1ev" / "evidence.json"))
    parser.add_argument("--workdir", default=None, help="where gate artifacts (junit, coverage) go")
    parser.add_argument("--only", default=None, help="comma-separated gate ids, for a quick loop")
    options = parser.parse_args()

    workdir = Path(options.workdir) if options.workdir else Path(options.out).parent
    workdir.mkdir(parents=True, exist_ok=True)
    dsn = os.environ.get("PIPE_DSN")
    if dsn:
        if not _cluster_answers(dsn):
            raise SystemExit(
                "pg: PIPE_DSN is set and does not answer; refusing to run the gates against "
                "a dead DSN")
    else:
        # The cluster is not an artifact of the gates: it is a live database whose files come and
        # go while it runs, so it is started outside the tree, exactly as tests/conftest.py starts
        # its throwaway cluster. Inside the tree the secret scan walks it, because var/m1ev/pg is
        # not a path its store list names, and a tree walk then sees files that appear and vanish
        # between two walks of the same tree.
        dsn = provision_cluster(Path(tempfile.mkdtemp(prefix="pipe-gates-pg-")))
    extra_env = {"PIPE_DSN": dsn, "PIPE_TEST_DSN": dsn,
                 "PIPE_STORE": str(workdir / "store"), "PIPE_VAR": str(workdir / "var")}

    tree = selfbundle.source_tree(ROOT)
    tree_hash = tree["tree_sha256"]
    checkout = start_checkout_status(ROOT, tree)
    wanted = set(options.only.split(",")) if options.only else None
    results: list[dict[str, Any]] = []
    for gate in gates_for(workdir):
        if wanted is not None and gate["id"] not in wanted:
            continue
        result = run_gate(gate, workdir, tree_hash, extra_env)
        results.append(result)
        print(f"{result['status']:<4} {result['id']:<26} exit {result['exit_code']:>3} "
              f"{result['duration_ms']:>7} ms  {result['tool_version']}", flush=True)

    after = selfbundle.source_tree(ROOT)["tree_sha256"]
    # The digest is of the tree as it stood when the gates ran. When the working tree is not clean -
    # a battery run carries the evidence files it is writing - that digest belongs to the tree with
    # those files present, not to source_commit's own tree, and a reader who checks the pair against
    # git finds no such commit. The state is recorded beside the digest for that reason, and the
    # bundle prints it rather than leaving the reader to work it out.
    payload = {"source_tree_hash": tree_hash, "source_definition": tree["definition"],
               "source_commit": tree["commit"], "source_commit_kind": tree.get("commit_kind"),
               "source_working_tree_clean": tree.get("working_tree_clean"),
               "source_checkout_status": checkout,
               "tree_changed_during_run": after != tree_hash, "gates": results}
    out = Path(options.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    failed = [row["id"] for row in results if row["status"] != "pass"]
    print(f"gates {len(results)}, failed {failed or 'none'}, tree stable: {after == tree_hash}")
    return 0 if not failed and after == tree_hash else 1


if __name__ == "__main__":
    raise SystemExit(main())
