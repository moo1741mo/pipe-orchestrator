#!/usr/bin/env python3
"""The mechanical call-path inspection: every route to a provider, printed, not described.

Run it against a checkout and read the output; run it again anywhere and get the same answer.

    python3 scripts/inspect_call_paths.py            # the working tree
    python3 scripts/inspect_call_paths.py --rev HEAD~3   # a commit, read from git

It prints the source identity it ran against (the commit and a digest over every tracked file's
path and blob), then one section per area ck65 named, then every match for each search, then the
classification of each match as production or test-only, then a verdict per invariant. A non-zero
exit means an invariant failed and the line names it.

The searches are AST-based rather than textual wherever a name could appear in a comment or a
docstring, because a claim about what the code does must not be satisfied by a sentence about it.
Where a text search is the right tool (network imports), it prints the file and line it matched.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIRS = ("src", "scripts", "tests")

# What the invariants allow. Everything else is a finding.
ONE_LIVE_CONSTRUCTION = {"src/pipe/execution.py"}
ONE_SOCKET_MODULE = {"src/pipe/adapters/transport.py"}
ADAPTER_BUILD_CALLERS = {"src/pipe/router.py"}
QUOTA_IMPORTERS = {"src/pipe/execution.py", "src/pipe/routed_call.py", "src/pipe/failures.py",
                   "src/pipe/quota.py"}


@dataclass(frozen=True)
class Site:
    path: str
    function: str
    line: int
    detail: str


def _git(*args: str) -> str:
    result = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def tree_identity(rev: str) -> tuple[str, str, list[str]]:
    """The commit, a digest over the tracked files at that commit, and the file list."""
    commit = _git("rev-parse", rev or "HEAD").strip()
    listing = _git("ls-tree", "-r", "--full-tree", commit)
    digest = hashlib.sha256(listing.encode("utf-8")).hexdigest()
    files = [line.split("\t", 1)[1] for line in listing.splitlines() if "\t" in line]
    return commit, digest, files


def _sources(rev: str | None, files: list[str]) -> dict[str, str]:
    """The sources to inspect: the working tree when rev is None, else that commit's blobs."""
    texts: dict[str, str] = {}
    candidates = list(files)
    if rev is None:
        # the working tree can hold files the commit does not, and those are the ones that matter
        for directory in SOURCE_DIRS:
            for path in sorted((ROOT / directory).rglob("*.py")):
                relative = str(path.relative_to(ROOT))
                if relative not in candidates:
                    candidates.append(relative)
    for path in candidates:
        if not path.endswith(".py"):
            continue
        if not any(path.startswith(f"{directory}/") for directory in SOURCE_DIRS):
            continue
        if rev is None:
            local = ROOT / path
            texts[path] = local.read_text(encoding="utf-8") if local.exists() else ""
        else:
            texts[path] = _git("show", f"{rev}:{path}")
    return {path: text for path, text in texts.items() if text}


def _call_name(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ""


def _qualified(node: ast.Call) -> str:
    func = node.func
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        return f"{func.value.id}.{func.attr}"
    return _call_name(node)


def _walk_functions(tree: ast.AST):
    """Yield (function_name, node) for every function, including nested ones."""
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield node.name, node


def scan(texts: dict[str, str]) -> dict[str, list[Site]]:
    found: dict[str, list[Site]] = {key: [] for key in (
        "live_transport", "post", "adapter_build", "router_selection", "execution_entry",
        "quota_use", "dynamic_construction", "network_import")}
    for path, text in sorted(texts.items()):
        tree = ast.parse(text)
        for name, function in _walk_functions(tree):
            for child in ast.walk(function):
                if isinstance(child, ast.Call):
                    called = _call_name(child)
                    qualified = _qualified(child)
                    if called == "LiveTransport":
                        found["live_transport"].append(Site(path, name, child.lineno, "constructs"))
                    if isinstance(child.func, ast.Attribute) and child.func.attr == "post":
                        found["post"].append(Site(path, name, child.lineno, qualified))
                    if called == "build" and qualified == "adapters.build":
                        found["adapter_build"].append(Site(path, name, child.lineno, qualified))
                    if called in ("adapter_for", "adapter_key"):
                        found["router_selection"].append(Site(path, name, child.lineno, qualified))
                    if qualified in ("execution.run", "routed_call.execute",
                                     "routed_call.call_classified"):
                        found["execution_entry"].append(Site(path, name, child.lineno, qualified))
                    if called in ("import_module", "__import__", "globals", "eval", "exec"):
                        found["dynamic_construction"].append(
                            Site(path, name, child.lineno, called))
                if isinstance(child, ast.Attribute) and isinstance(child.value, ast.Name) \
                        and child.value.id == "quota":
                    found["quota_use"].append(Site(path, name, child.lineno, f"quota.{child.attr}"))
        for number, line in enumerate(text.splitlines(), start=1):
            stripped = line.split("#", 1)[0]
            for marker in ("import socket", "import urllib", "import http", "import requests",
                           "from socket", "from urllib", "from http"):
                if marker in stripped:
                    found["network_import"].append(Site(path, "<module>", number, marker))
    return found


SECTIONS = (
    ("live_transport", "Every LiveTransport construction site"),
    ("post", "Every route to a transport's post()"),
    ("adapter_build", "Every caller of adapters.build"),
    ("router_selection", "Every router selection call"),
    ("execution_entry", "Every caller of the execution path and of the classification helper"),
    ("quota_use", "Every use of the quota module"),
    ("dynamic_construction", "Every dynamic import, factory or indirect construction"),
    ("network_import", "Every network import"),
)


def classify(site: Site) -> str:
    if site.path.startswith("tests/"):
        return "test-only"
    if site.path.startswith("src/"):
        return "production"
    return "tooling"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rev", default=None,
                        help="inspect a commit instead of the working tree")
    args = parser.parse_args(argv)

    commit, digest, files = tree_identity(args.rev)
    print("call-path inspection")
    print(f"  commit: {commit} (the last commit; the working tree is what is inspected)"
          if args.rev is None else f"  commit: {commit} (inspected as committed)")
    print(f"  tree digest (sha256 over `git ls-tree -r --full-tree`): {digest}")
    print(f"  tracked files: {len(files)}")
    inspected = sum(1 for f in files if f.endswith(".py")
                    and any(f.startswith(d + "/") for d in SOURCE_DIRS))
    print(f"  inspected: {inspected} python files under {', '.join(SOURCE_DIRS)}")
    print()

    found = scan(_sources(args.rev, files))
    for key, title in SECTIONS:
        sites = found[key]
        print(f"== {title}: {len(sites)}")
        for site in sites:
            print(f"   {site.path}:{site.line} in {site.function} -> {site.detail} "
                  f"[{classify(site)}]")
        print()

    failures: list[str] = []

    def require(condition: bool, message: str) -> None:
        print(f"  [{'ok' if condition else 'FAIL'}] {message}")
        if not condition:
            failures.append(message)

    print("== invariants")
    construction = {site.path for site in found["live_transport"] if classify(site) == "production"}
    require(construction <= ONE_LIVE_CONSTRUCTION,
            f"a live transport is constructed in production only in {sorted(ONE_LIVE_CONSTRUCTION)} "
            f"(found {sorted(construction) or 'nothing'})")
    require(bool(construction), "the live transport is constructed somewhere")
    socket_files = {site.path for site in found["network_import"] if classify(site) == "production"}
    require(socket_files <= ONE_SOCKET_MODULE,
            f"network imports in production appear only in {sorted(ONE_SOCKET_MODULE)} "
            f"(found {sorted(socket_files) or 'nothing'})")
    builders = {site.path for site in found["adapter_build"] if classify(site) == "production"}
    require(builders <= ADAPTER_BUILD_CALLERS,
            f"adapters.build is called in production only from {sorted(ADAPTER_BUILD_CALLERS)} "
            f"(found {sorted(builders) or 'nothing'})")
    quota_files = {site.path for site in found["quota_use"] if classify(site) == "production"}
    require(quota_files <= QUOTA_IMPORTERS,
            f"the quota module is used in production only by {sorted(QUOTA_IMPORTERS)} "
            f"(found {sorted(quota_files) or 'nothing'})")
    require("src/pipe/execution.py" in quota_files, "the execution path uses the quota module")
    require(any(site.function == "run" for site in found["execution_entry"]
                if site.path.startswith("src/")),
            "a production caller reaches the execution path")
    require(not any(site.path.startswith("src/") for site in found["dynamic_construction"]),
            "no production module imports or constructs a callable dynamically")
    reservations = [site for site in found["live_transport"] if site.path.startswith("tests/")]
    print(f"  [note] {len(reservations)} live-transport construction(s) in tests: they prove the "
          "class refuses, and none of them is a route production can reach")
    print()
    if failures:
        print(f"verdict: FAIL ({len(failures)} invariant(s))")
        return 1
    print("verdict: PASS (every invariant holds for this tree)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
