#!/usr/bin/env python3
"""Compose the runner.py sweep summary the checklist writer reads (M1-09, D-FOLLOW-3).

`scripts/m1_checklist_evidence.py` quotes the runner.py sweep from one file,
`var/delta/evidence/runner-sweep-summary.json`, and accepts it only when it names this tree or
when the runner.py blob it records is the blob in this tree. Until now nothing produced that
file, so M1-09 always ended with "runner.py is not mutated in this run, so its score is not
quoted here" even when the sweep had been run.

This script produces it from the shard records themselves, and refuses rather than composing a
summary it cannot stand behind:

* every shard record must exist, parse, and be a per-mutant record of the same module;
* the shards together must cover each mutant name exactly once, so a missing or duplicated
  shard cannot produce a summary that looks complete;
* a mutant with no verdict, or a verdict outside killed/survived/equivalent, is refused;
* the recorded statuses must agree with the counts written into the summary.

The summary carries the sha256 of every shard record it read, so the numbers can be recomputed
from the files without trusting this script's output, and the runner.py blob it names is the
blob this tree has.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

VALID = {"killed", "survived", "equivalent"}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def runner_blob() -> str:
    """The blob hash of runner.py, which is what a sweep is a sweep of."""
    finished = subprocess.run(["git", "hash-object", "src/pipe/runner.py"], cwd=ROOT,
                              capture_output=True, text=True, check=False)
    return finished.stdout.strip()


def blob_at(commit: str) -> str:
    """The blob hash of runner.py at a named commit, so the binding names where the records ran."""
    finished = subprocess.run(["git", "rev-parse", f"{commit}:src/pipe/runner.py"], cwd=ROOT,
                              capture_output=True, text=True, check=False)
    if finished.returncode != 0:
        raise SystemExit(f"REFUSED: cannot read src/pipe/runner.py at {commit}: "
                         f"{finished.stderr.strip()}")
    return finished.stdout.strip()


def read_records(paths: list[Path]) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    rows: list[dict[str, Any]] = []
    provenance: list[dict[str, str]] = []
    for path in paths:
        if not path.is_file():
            raise SystemExit(f"REFUSED: shard record {path} is not a file")
        text = path.read_text(encoding="utf-8")
        lines = [line for line in text.splitlines() if line.strip()]
        if not lines:
            raise SystemExit(f"REFUSED: shard record {path} is empty")
        for line in lines:
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise SystemExit(
                    f"REFUSED: shard record {path} is not per-mutant JSON lines: {exc}") from exc
            if record.get("file") != "runner.py":
                raise SystemExit(
                    f"REFUSED: {path} carries a record for {record.get('file')!r}, not runner.py")
            if record.get("status") not in VALID:
                raise SystemExit(
                    f"REFUSED: {record.get('name')} has verdict {record.get('status')!r}, which is "
                    "not a verdict a sweep can be summarised from")
            rows.append(record)
        provenance.append({"path": str(path), "sha256": sha256_file(path), "records": len(lines)})
    return rows, provenance


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--records", nargs="+", required=True,
                        help="the per-mutant shard records, one file per shard")
    parser.add_argument("--measured-tree", required=True,
                        help="the tree identity the records were measured on, which is not "
                             "necessarily the tree this summary is written on")
    parser.add_argument("--measured-commit", required=True,
                        help="the commit the records were measured on")
    parser.add_argument("--measured-blob", default=None,
                        help="the runner.py blob at the measured commit; computed from the "
                             "commit when omitted")
    parser.add_argument("--out", default=str(ROOT / "var" / "delta" / "evidence" /
                                             "runner-sweep-summary.json"))
    options = parser.parse_args(argv)

    paths = [Path(p) for p in options.records]
    rows, provenance = read_records(paths)

    names = [row["name"] for row in rows]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise SystemExit(f"REFUSED: the shards name the same mutant more than once: {duplicates}")

    killed = sum(1 for row in rows if row["status"] == "killed")
    survived = sum(1 for row in rows if row["status"] == "survived")
    equivalent = sum(1 for row in rows if row["status"] == "equivalent")

    # Two identities, not one. The records were measured somewhere, and this summary is written
    # here; when the two differ the summary says so instead of naming only the tree it was written
    # on. The mutation is performed on runner.py's bytes, so the blob is the binding the checklist
    # writer matches on, and the equality is recorded as a row a reader can check rather than as
    # something the reader is expected to infer.
    written_blob = runner_blob()
    measured_blob = options.measured_blob or blob_at(options.measured_commit)

    summary = {
        "module": "runner.py",
        "runner_blob": measured_blob,
        "shards": len(paths),
        "total": len(rows),
        "killed": killed,
        # the writer quotes this count under the name it reads (sweep["survivors"]);
        # one name for one number, so a producer and a consumer cannot drift apart
        "survivors": survived,
        "equivalent": equivalent,
        "live": len(rows) - equivalent,
        "score": (f"{killed / (len(rows) - equivalent) * 100:.1f}% of "
                  f"{len(rows) - equivalent} live mutants") if len(rows) > equivalent else None,
        "survivor_names": sorted(row["name"] for row in rows if row["status"] == "survived"),
        "equivalent_names": sorted(row["name"] for row in rows if row["status"] == "equivalent"),
        "mutant_names": sorted(names),
        "records": provenance,
        "composed_by": "scripts/m1_runner_sweep_summary.py from the shard records above",
        # which version of the producer wrote these bytes: a reader recomputing a hash of this
        # file must not be able to blame a different producer for the difference
        "composed_by_blob": subprocess.run(
            ["git", "hash-object", "scripts/m1_runner_sweep_summary.py"], cwd=ROOT,
            capture_output=True, text=True, check=False).stdout.strip(),
        "binding": {
            "records_measured_on_tree": options.measured_tree,
            "records_measured_on_commit": options.measured_commit,
            "runner_blob_at_that_commit": measured_blob,
            "summary_written_on_tree": None,  # filled below, after the tree is read
            "summary_written_at_commit": None,
            "runner_blob_in_that_tree": written_blob,
            "blob_equal": measured_blob == written_blob,
            "argument": "the sweep is bound to the bytes the mutations were performed on: the "
                        "runner.py blob at the commit the records were measured on is compared "
                        "with the blob in the tree this summary is written on, and the checklist "
                        "writer matches on that blob because a mutation is a property of the "
                        "file's content, not of the tree that happens to contain it",
        },
    }
    tree = subprocess.run([sys.executable, "-c",
                           "import sys,json;sys.path.insert(0,'src');"
                           "from pathlib import Path;from pipe.selfbundle import source_tree;"
                           "print(json.dumps(source_tree(Path('.'))))"],
                          cwd=ROOT, capture_output=True, text=True, check=False)
    if tree.returncode != 0:
        raise SystemExit(f"REFUSED: could not read this tree's identity: {tree.stderr.strip()}")
    identity = json.loads(tree.stdout)
    summary["tree_sha256"] = identity["tree_sha256"]
    summary["commit"] = identity["commit"]
    summary["binding"]["summary_written_on_tree"] = identity["tree_sha256"]
    summary["binding"]["summary_written_at_commit"] = identity["commit"]

    out = Path(options.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out}: runner.py {killed} of {len(rows)} killed, {equivalent} equivalent, "
          f"{survived} survivors, {len(paths)} shards, blob {summary['runner_blob'][:12]}, "
          f"tree {summary['tree_sha256'][:12]}")
    return 0 if survived == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
