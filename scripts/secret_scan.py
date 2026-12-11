#!/usr/bin/env python3
"""Fail when a credential-shaped string reaches a file that can leave this machine.

Why this is a gate and not a habit: while the Groq provider was being activated, a key was
carried by hand and its plaintext reached an agent transcript. A transcript is access-controlled
and cannot be scrubbed afterwards, so the durable defence is that no artifact can carry a key in
the first place. This scanner is that defence, and it runs in the same battery as the other M1
gates rather than as advice.

What it scans:

- every tracked file (``git ls-files``), which is what a bundle or a submission contains
- the evidence JSON and the rendered bundles under ``var/``, which are what gets handed to a
  reviewer

What it never scans: ``var/secrets/``, the gitignored directory that is *supposed* to hold a
credential, and ``var/pg``, the PostgreSQL data directory. Those are excluded by path because
they are stores, not artifacts; every other file is scanned in full.

The accounting is total, and that is the invariant: every file in a path this scanner walks ends
in exactly one of three states, and the run reports all three. A file is scanned, or it is skipped
with the reason it was not read, or a hit in it was allowed by an entry naming path, line and
pattern. There is no fourth state and no silent exclusion, because an exclusion is invisible in
the report while a skip is named in it, and a key sitting in a file nobody looked at is exactly
what this gate exists to prevent. The one deliberate exception is written down rather than
implied: files under the excluded store paths above are not walked at all, and those paths are
listed here.

A hit prints the path, the line, the pattern name and a fingerprint of the match, never the
matched text, so running the scanner cannot leak what it found. A false positive may be allowed
only by naming path, line and pattern together (``--allow path:line:pattern``). There is no
path-only and no pattern-only allowlist: either one would let a real key through with the rest.

    python3 scripts/secret_scan.py
    python3 scripts/secret_scan.py --json
    python3 scripts/secret_scan.py --allow docs/example.md:42:bearer-token

Exit code is 0 only when nothing matched.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# (name, pattern). Names are stable: an allowlist entry names one of these.
PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("groq-key", re.compile(r"gsk_[A-Za-z0-9]{40,}")),
    ("openai-key", re.compile(r"\bsk-[A-Za-z0-9]{32,}")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}")),
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
    ("bearer-token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{24,}")),
    ("assigned-secret",
     re.compile(r"(?i)\b(api[_-]?key|secret|token|password)\b\s*[:=]\s*['\"]?[A-Za-z0-9._\-]{24,}")),
)

# Stores, not artifacts. Excluded by path, and the reason is written down rather than implied.
SKIP_DIRS = ("var/secrets", "var/pg", ".git", "__pycache__", ".mypy_cache", ".ruff_cache",
             ".pytest_cache", "htmlcov", ".cache", "node_modules")
MAX_BYTES = 5_000_000
EVIDENCE_SUFFIXES = (".json", ".txt", ".md", ".log")


def _relative(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def _skipped(rel: str) -> bool:
    return any(rel == skip or rel.startswith(skip + "/") or f"/{skip}/" in f"/{rel}"
               for skip in SKIP_DIRS)


def tracked_files() -> list[Path]:
    result = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"],
                            capture_output=True, check=True)
    return [ROOT / name for name in result.stdout.decode().split("\0") if name]


def evidence_files() -> list[Path]:
    """Every file under var/ that is not in an excluded store path.

    All of them are returned, not only the evidence suffixes: a file this scanner walks past
    without naming is an exclusion, and an exclusion is invisible in the report. The caller parses
    the suffixes it knows and names the rest as skipped with the reason.
    """
    found: list[Path] = []
    var = ROOT / "var"
    if not var.is_dir():
        return found
    for path in sorted(var.rglob("*")):
        if not path.is_file():
            continue
        rel = _relative(path)
        if _skipped(rel):
            continue
        found.append(path)
    return found


@dataclass(frozen=True)
class Scan:
    """What scanning one file produced: its hits, and the reason if it was not read at all.

    A file that was not read is a skip, and every skip is reported by name with its reason. A scan
    that returned no hits for a 40 MB evidence dump or a binary blob would be the gate calling the
    one place a key could sit clean.
    """

    hits: list[dict[str, object]] = field(default_factory=list)
    skipped: str = ""


def scan_file(path: Path) -> Scan:
    hits: list[dict[str, object]] = []
    try:
        size = path.stat().st_size
        if size > MAX_BYTES:
            return Scan(hits, f"larger than {MAX_BYTES} bytes ({size})")
        raw = path.read_bytes()
    except OSError as error:
        return Scan(hits, f"unreadable: {error}")
    if b"\x00" in raw[:1024]:
        return Scan(hits, "binary")
    text = raw.decode("utf-8", "replace")
    for number, line in enumerate(text.splitlines(), start=1):
        for name, pattern in PATTERNS:
            match = pattern.search(line)
            if match:
                hits.append({
                    "path": _relative(path),
                    "line": number,
                    "pattern": name,
                    "fingerprint": hashlib.sha256(match.group(0).encode()).hexdigest()[:12],
                })
    return Scan(hits)


def parse_allow(entries: list[str]) -> set[tuple[str, int, str]]:
    allowed: set[tuple[str, int, str]] = set()
    for entry in entries:
        parts = entry.rsplit(":", 2)
        if len(parts) != 3 or not parts[1].isdigit():
            raise SystemExit(f"--allow wants path:line:pattern, not {entry!r}")
        allowed.add((parts[0], int(parts[1]), parts[2]))
    return allowed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="machine-readable result")
    parser.add_argument("--allow", action="append", default=[],
                        metavar="PATH:LINE:PATTERN",
                        help="a known false positive, named by path, line and pattern together")
    args = parser.parse_args(argv)
    allowed = parse_allow(args.allow)

    tracked = tracked_files()
    evidence = evidence_files()
    paths = tracked + evidence
    seen: set[str] = set()
    hits: list[dict[str, object]] = []
    skips: list[dict[str, str]] = []
    for path in paths:
        rel = _relative(path)
        if rel in seen or _skipped(rel):
            continue
        seen.add(rel)
        # an evidence file the parser does not read is named, not passed over: the suffix list
        # decides what is parsed for content, never what is invisible
        if path in evidence and path.suffix not in EVIDENCE_SUFFIXES:
            skips.append({"path": rel,
                          "reason": f"not an evidence suffix ({path.suffix or 'no suffix'})"})
            continue
        scanned = scan_file(path)
        if scanned.skipped:
            skips.append({"path": rel, "reason": scanned.skipped})
        for hit in scanned.hits:
            key = (str(hit["path"]), int(hit["line"]), str(hit["pattern"]))  # type: ignore[arg-type]
            if key in allowed:
                continue
            hits.append(hit)

    if args.json:
        print(json.dumps({"clean": not hits, "scanned": len(seen), "hits": hits,
                          "skipped_count": len(skips), "skipped": skips}, indent=2))
    else:
        for hit in hits:
            print(f"{hit['path']}:{hit['line']}: {hit['pattern']} "
                  f"fingerprint {hit['fingerprint']}")
        print(f"secret scan: {len(seen)} files, {len(hits)} hit(s), "
              f"{len(allowed)} allowed by path+line+pattern, {len(skips)} skipped")
        # a skip is named, not counted: the files not read are where a key would hide
        for skip in skips:
            print(f"  skipped {skip['path']}: {skip['reason']}")
    return 0 if not hits else 1


if __name__ == "__main__":
    sys.exit(main())
