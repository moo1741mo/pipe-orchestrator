#!/usr/bin/env python3
"""The identity of the evidence tooling, computed by a runner that is not part of it.

Round 10's finding: v2-workflows covers src/, tests/, scripts/ and fixtures/, so the merger at
var/followup/gates_merge.py and the chain at var/followup/chain.py are outside it. Two equal
v2-workflows digests therefore prove the measured source tree was identical across two commits; they
do not prove that the tool deciding whether evidence is admitted stayed identical. This file is the
separate identity for that tooling.

Two rules shape it, both from the reviewer and both deliberate:

  * the identified set is generous. Every Python file under scripts/ and tests/, src/pipe/selfbundle.py
    (which computes the source digest itself), and every Python file under var/followup/ is in the
    manifest, whether or not it is also inside v2-workflows. A file that can change a number, a
    pass/fail or an admission decision belongs in it. Leaving one out is the failure this closes.

  * the runner is NOT in the identified set. A tool that reports its own identity can misreport it,
    so this file is excluded from its own manifest by rule, not by oversight, and says so in the
    record. It hashes and compares; it makes no admission decision. gates_merge.py never computes
    this identity, it only records the one it is handed and refuses a record that is missing or
    internally inconsistent; the independent check is `--check`, here.

Definition tooling-v1: one line per file, "<sha256>  <path>", sorted by path, joined with newlines
and one trailing newline; the digest is sha256 of that text. It is a separate definition from
v2-workflows on purpose and neither is redefined by the other: v2-workflows is untouched, and a
tooling digest can never be mistaken for a source digest because the definition name travels with
every value.

Per-operation digests are computed the same way over the subset of files each operation uses, so the
record can say which tooling assembled the payloads, which merged them, which checked them and which
wrote the chain record, rather than one number for everything.

    python3 var/followup/tooling_identity.py --write          # write the identity record
    python3 var/followup/tooling_identity.py --check FILE     # refuse a different identity
    python3 var/followup/tooling_identity.py --self-test      # the cases below, each with an exit code
"""
from __future__ import annotations

import argparse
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
RUNNER = "var/followup/tooling_identity.py"

GATE_SCRIPTS = ("scripts/m1_gates.py",)
MEASUREMENT = ("scripts/m1_battery_run.py", "tests/mutation/run_mutations.py",
               "src/pipe/selfbundle.py")
MERGE = ("var/followup/gates_merge.py", "src/pipe/selfbundle.py", "scripts/m1_gates.py")
CHAIN = ("var/followup/chain.py", "src/pipe/selfbundle.py", "tests/mutation/run_mutations.py")


def refuse(message: str) -> None:
    raise SystemExit(f"REFUSED: {message}")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def tooling_paths(root: Path = ROOT) -> list[str]:
    """Every file that can change a number, a pass/fail or an admission decision.

    The rule is the file's job, not its directory: everything under scripts/ and tests/, the module
    that computes the source digest, and everything under var/followup/ except this runner.
    """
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


def subset_digest(files: dict[str, str], paths: tuple[str, ...] | list[str]) -> str:
    text = "".join(f"{files[path]}  {path}\n" for path in sorted(paths) if path in files)
    return digest_of(text)


def gate_payload_paths(root: Path = ROOT) -> list[str]:
    """The files a gate command can execute, read from the gate set itself rather than listed here."""
    sys.path.insert(0, str(root / "src"))
    sys.path.insert(0, str(root / "scripts"))
    import m1_gates  # noqa: E402

    workdir = root / "var" / "m1ev" / "followup" / "work"
    used: set[str] = set(GATE_SCRIPTS)
    for gate in m1_gates.gates_for(workdir):
        for argument in gate["cmd"]:
            if isinstance(argument, str) and argument.endswith(".py") and (root / argument).is_file():
                used.add(argument)
    return sorted(used)


def identity(root: Path = ROOT) -> dict[str, Any]:
    files, text = manifest(root)
    head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True,
                          text=True, check=False).stdout.strip()
    status = subprocess.run(["git", "-C", str(root), "status", "--porcelain"], capture_output=True,
                            text=True, check=False).stdout.strip()
    operations = {
        "payload-assembly": gate_payload_paths(root),
        "merge": list(MERGE),
        "check": list(MERGE),
        "chain-record": list(CHAIN),
        "battery-measurement": list(MEASUREMENT),
    }
    return {
        "definition": TOOLING_DEFINITION,
        "definition_text": ("one line per file, '<sha256>  <path>', sorted by path, newline-joined "
                            "with one trailing newline; sha256 of that text"),
        "digest": digest_of(text),
        "file_count": len(files),
        "files": files,
        "manifest": text,
        "operations": {name: {"paths": paths, "digest": subset_digest(files, paths)}
                       for name, paths in sorted(operations.items())},
        "runner": RUNNER,
        "runner_excluded_because": ("the identifier must not be the identified: this runner hashes "
                                    "and compares, it makes no admission decision, and it is out of "
                                    "its own manifest by rule"),
        "commit": head,
        "worktree_clean": not status,
        "computed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "root": str(root),
    }


def declared(record: dict[str, Any]) -> dict[str, Any]:
    """The identity a file declares: its own record, or the tooling block of an evidence file."""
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
        want = subset_digest(now["files"], entry.get("paths") or [])
        if entry.get("digest") != want:
            problems.append(f"operation {operation}: declared {entry.get('digest')} and recomputes "
                            f"to {want}")
    if problems:
        for problem in problems[:20]:
            print(f"REFUSED: {problem}", file=sys.stderr)
        return 2
    print(f"OK: tooling {TOOLING_DEFINITION} {now['digest']} over {now['file_count']} files matches "
          f"{path.name}; operations " + ", ".join(
              f"{name} {entry['digest'][:16]}" for name, entry in sorted(now["operations"].items())))
    return 0


def self_test(root: Path = ROOT) -> int:
    """Each case prints PASS or FAIL and the run exits non-zero if any case failed."""
    failures = 0

    def case(name: str, ok: bool, detail: str = "") -> None:
        nonlocal failures
        if not ok:
            failures += 1
        print(f"{'PASS' if ok else 'FAIL'} {name}" + (f"  {detail}" if detail else ""))

    first = identity(root)
    second = identity(root)
    case("T1 the digest is deterministic across two computations",
         first["digest"] == second["digest"], first["digest"])

    required = ["var/followup/gates_merge.py", "var/followup/chain.py",
                "scripts/m1_gates.py", "scripts/m1_battery_run.py",
                "scripts/m1_checklist_evidence.py", "tests/mutation/run_mutations.py",
                "src/pipe/selfbundle.py"]
    missing = [path for path in required if path not in first["files"]]
    case("T2 the manifest covers every deciding file the record names", not missing, str(missing))

    case("T3 the runner is not in its own manifest", RUNNER not in first["files"],
         f"{first['file_count']} files")
    case("T4 no test or script under the tree is left out",
         all(path in first["files"] for path in tooling_paths(root)),
         f"{len(tooling_paths(root))} paths by rule")

    tampered = dict(first["files"])
    victim = "var/followup/gates_merge.py"
    tampered[victim] = "0" * 64
    text = "".join(f"{digest}  {path}\n" for path, digest in sorted(tampered.items()))
    case("T5 one changed file hash changes the digest", digest_of(text) != first["digest"],
         f"{victim} planted")

    scratch = Path("/tmp/tooling-identity-case.json")
    scratch.write_text(json.dumps(dict(first, digest="1" * 64), indent=2) + "\n", encoding="utf-8")
    code = check(scratch, root)
    case("T6 a record declaring another tooling digest is refused", code == 2, f"exit {code}")

    without = json.loads(scratch.read_text(encoding="utf-8"))
    without["files"].pop("var/followup/chain.py")
    without["digest"] = first["digest"]
    scratch.write_text(json.dumps(without, indent=2) + "\n", encoding="utf-8")
    code = check(scratch, root)
    case("T7 a record whose manifest is missing a deciding file is refused", code == 2, f"exit {code}")

    print(f"{'FAILED' if failures else 'OK'}: {failures} case(s) failed")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true", help="write the identity record")
    parser.add_argument("--check", default=None, help="refuse an identity other than the declared one")
    parser.add_argument("--self-test", action="store_true", help="run the identity cases")
    parser.add_argument("--print", action="store_true", help="print the identity without writing it")
    options = parser.parse_args()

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
            print(f"  {name:<20} {entry['digest']}  {len(entry['paths'])} files")
        return 0
    parser.error("one of --write, --check, --self-test or --print is required")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
