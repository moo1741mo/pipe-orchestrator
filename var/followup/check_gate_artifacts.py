#!/usr/bin/env python3
"""Bind the staged gate artifacts to the measured run before any gate reads them.

Two gates read files the gates script does not write in the same invocation: M1-CLAIMS reads
parts/tests.xml and the two coverage gates read parts/coverage.xml. Until round 12 those files were
placed by hand and the placement was described in prose. A description is not a check, so this file
turns the description into one: it reads the chain record for the run that measured this tree, takes
the hashes that record wrote for the JUnit report and the coverage report, and refuses unless the
staged bytes are those bytes.

What it refuses, all by name and all before a gate runs:

  * a staged file that is missing;
  * a staged file whose bytes are not the ones the run recorded, which covers both corruption and a
    perfectly valid artifact taken from a different run;
  * a chain record that names a different source tree than the tree on disk, so an artifact cannot be
    borrowed from another tree even when its own hash is intact;
  * a chain record that records no hash for the artifact at all.

The binding is to the chain record named on the command line, not to a hash found in some nearby file:
the only hash it will accept is the one inside that run's own run.json, written by the run itself.

    python3 var/followup/check_gate_artifacts.py --chain-run var/runs/<run> --parts var/m1ev/followup/parts
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# staged name in the parts directory -> the name the chain record hashes for it
STAGED = {
    "tests.xml": "junit.xml",
    "coverage.xml": "coverage.xml",
}


def refuse(message: str) -> None:
    """One exit code for every refusal, so a caller cannot mistake a refusal for a crash."""
    print(f"REFUSED: {message}", file=sys.stderr)
    raise SystemExit(2)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def source_tree_hash(root: Path) -> str:
    sys.path.insert(0, str(root / "src"))
    from pipe.selfbundle import source_tree  # noqa: E402

    return source_tree(root)["tree_sha256"]


def check(chain_run: Path, parts: Path, root: Path = ROOT) -> int:
    record_path = chain_run / "run.json"
    if not record_path.is_file():
        refuse(f"{chain_run} has no run.json, so nothing ties a staged artifact to a measured run")
    record = json.loads(record_path.read_text(encoding="utf-8"))
    on_disk = source_tree_hash(root)
    if record.get("tree_sha256") != on_disk:
        refuse(f"{chain_run.name} measured tree {record.get('tree_sha256')} and this tree is "
               f"{on_disk}; an artifact from another tree is not this tree's measurement")
    recorded = record.get("files") or {}
    problems: list[str] = []
    lines: list[str] = []
    for staged, produced in STAGED.items():
        want = recorded.get(produced)
        path = parts / staged
        if want is None:
            problems.append(f"{record_path.name} records no hash for {produced}, so {staged} cannot "
                            "be bound to this run")
            continue
        if not path.is_file():
            problems.append(f"{path} is missing; the gate that reads it would pass an unmeasured "
                            "artifact or fail for the wrong reason")
            continue
        got = sha256_file(path)
        if got != want:
            problems.append(f"{path.name} hashes to {got} and {chain_run.name} recorded {want} for "
                            f"{produced}")
            continue
        lines.append(f"{path.name} {got} matches {chain_run.name} {produced} on tree "
                     f"{on_disk[:16]}")
    if problems:
        for problem in problems:
            print(f"REFUSED: {problem}", file=sys.stderr)
        return 2
    for line in lines:
        print(f"OK: {line}")
    print(f"OK: staged artifacts are the bytes {chain_run.name} measured on this tree at commit "
          f"{record.get('commit')}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--chain-run", required=True,
                        help="the chain run directory whose run.json measured this tree")
    parser.add_argument("--parts", default=str(ROOT / "var" / "m1ev" / "followup" / "parts"))
    options = parser.parse_args()
    return check(Path(options.chain_run).resolve(), Path(options.parts).resolve())


if __name__ == "__main__":
    raise SystemExit(main())
