"""Protected-path enforcement (plan section 2.1 and Appendix G.2).

Every diff an agent produces is checked before gates run. A hit fails the attempt:
gate configuration, CI, lint and type-check configuration, coverage and mutation
thresholds, pack manifests, lockfiles, and test-skip markers.

Matching rules:

* a pattern matches at any depth unless it starts with ``/`` (root-anchored);
  ``app/pyproject.toml`` and ``packs/frontend-react/pack.yaml`` are protected by the
  same patterns that protect the root files, because the plan's own layout nests them;
* ``**`` matches zero or more path components, ``*`` and ``?`` match inside one;
* a path is normalised with ``posixpath.normpath`` first, so ``./pyproject.toml`` and
  ``a/../pyproject.toml`` are the same file as ``pyproject.toml``;
* an absolute path, or one that still climbs out of the root (``../x``), is a
  violation in its own right: the check refuses to guess which file it means;
* two classes of marker, because they mean different things (M1 review D-39). A skip
  marker disables a test, so it is only meaningful in a test file: ``process.exit(1)``,
  ``sys.exit(0)`` and ``os._exit(`` are ordinary code, and a marker quoted in a document
  is a quotation. A suppression marker (``# noqa``, ``@ts-ignore``, ``@ts-expect-error``,
  ``// eslint-disable``) silences a checker in whatever file it appears in, so it is
  refused in every code file, test or not;
* a marker is matched on a word boundary at each end that is a word, so ``exit(`` is not
  ``xit(`` and ``test.describe.skip(`` is still a skipped test (D-39);
* matching is case-insensitive, because a case-insensitive filesystem opens
  ``PYPROJECT.TOML`` when the pattern says ``pyproject.toml`` (D-38);
* a target that is a symlink is refused rather than followed, and a pack may publish
  an allow-list for the paths its own fixtures need, while a dependency change is a
  step of its own rather than something a build stage can slip in (D-38).
"""
from __future__ import annotations

import posixpath
import re
from collections.abc import Iterable
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

import psycopg

from . import db

# Appendix G.2, one block per class. The comment on each line names the class, so a
# reader can check the list against the plan without reading the tests.
DEFAULT_PROTECTED_PATHS = [
    # CI workflow files
    ".github/**",
    ".gitlab-ci.yml",
    "*.gitlab-ci.yml",
    ".circleci/**",
    "azure-pipelines.yml",
    "Jenkinsfile",
    # gate definitions and thresholds
    "gates/**",
    "packs/**/gates/**",
    "gate.config.json",
    "coverage.thresholds.json",
    "mutation.thresholds.json",
    "coverage.config.*",
    "stryker.conf.*",
    "lighthouserc.*",
    ".size-limit.*",
    # linter, formatter and type-checker configuration
    "eslint.config.*",
    ".eslintrc*",
    ".prettierrc*",
    "prettier.config.*",
    "tsconfig*.json",
    "ruff.toml",
    ".ruff.toml",
    "mypy.ini",
    ".mypy.ini",
    "setup.cfg",
    "pytest.ini",
    ".coveragerc",
    ".flake8",
    ".pylintrc",
    "biome.json",
    "stylelint.config.*",
    # test, browser and budget configuration that can switch checks off
    "vitest.config.*",
    "playwright.config.*",
    "jest.config.*",
    "karma.conf.*",
    "conftest.py",
    "jest.setup.*",
    "setupTests.*",
    "test-setup.*",
    ".pre-commit-config.yaml",
    # pack manifest
    "pack.yaml",
    # dependency declarations: adding one is the dependency step's job, and a build
    # stage that rewrites the manifest has changed what the project installs (D-45)
    "package.json",
    "requirements*.txt",
    "requirements*.in",
    "Pipfile",
    # lockfiles
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "npm-shrinkwrap.json",
    "*-lock.json",
    "*-lock.yaml",
    "*.lock",
    "poetry.lock",
    "Pipfile.lock",
    "composer.lock",
    "Gemfile.lock",
    "uv.lock",
    # gate configuration that lives in a project file
    "pyproject.toml",
]

# Contract and schema files belong to the contract stage. Every later stage may not
# edit them, but the stage that produces them must be able to write them, so they are
# a separate list applied by stage.
CONTRACT_PROTECTED_PATHS = [
    "openapi.*",
    "schema.graphql",
    "schema.prisma",
    "migrations/**",
]
CONTRACT_OWNER_STAGE = "contract_schema"

# Adding a dependency is a step of its own, not something a build stage does (D-38: the
# blanket list stopped normal work such as adding a dependency). The carve-out below lifts
# the dependency manifests for that step and nothing else: test configuration and the
# checker settings stay protected in every stage, because a dependency step that could
# edit conftest.py or pytest.ini could switch a test off while adding a package.
#
# The stage name is not in the catalog yet, so in release 1 no stage can reach the
# carve-out at all; the test that says so fails the day the stage is added, which is when
# the carve-out has to be reviewed rather than inherited.
DEPENDENCY_OWNER_STAGE = "dependency_update"
DEPENDENCY_PROTECTED_PATHS = [
    "pyproject.toml",
    "requirements*.txt",
    "requirements*.in",
    "Pipfile",
    "package.json",
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "npm-shrinkwrap.json",
    "*-lock.json",
    "*-lock.yaml",
    "*.lock",
    "poetry.lock",
    "Pipfile.lock",
    "composer.lock",
    "Gemfile.lock",
    "uv.lock",
]

# D-39: two classes of marker, because they mean different things.
#
# A skip marker disables a test, so it only means anything in a test file: ``test.skip(``
# in product code is a string, and a marker quoted in a document is a quotation.
SKIP_MARKERS = [
    "it.skip(",
    "describe.skip(",
    "test.skip(",
    "xit(",
    "xdescribe(",
    "pytest.mark.skip",
    "pytest.mark.xfail",
    "pytest.skip(",
    "unittest.skip",
    "unittest.skipIf",
    "unittest.skipUnless",
]

# A suppression marker silences a checker in whatever file it appears in, so it is
# refused everywhere: product code that switches off lint or type rules is what Appendix
# G.2 and the D4 list forbid. Round 3 checked these only in test files, so a build agent
# could have written a lint-suppression comment in the product and passed (D-39a).
SUPPRESSION_MARKERS = [
    "@ts-ignore",
    "@ts-expect-error",
    "@ts-nocheck",
    "// eslint-disable",
    "/* eslint-disable",
    # spelled in two pieces so ruff does not read this line as a directive on this file
    "# " + "noqa",
    "# type: ignore",
]


def _marker_pattern(marker: str) -> re.Pattern[str]:
    """A marker on a word boundary at each end that is a word.

    D-27 kept ``xit(`` out of ``exit(``, but its lookbehind also excluded a dot, so
    ``test.describe.skip(``, Playwright's standard form, stopped being seen (D-39b). The
    boundary that matters is a word character in front, not a dot.
    """
    tail = "" if marker.endswith("(") else r"(?!\w)"
    return re.compile(r"(?<!\w)" + re.escape(marker) + tail)


SKIP_PATTERNS = [_marker_pattern(marker) for marker in SKIP_MARKERS]
SUPPRESSION_PATTERNS = [_marker_pattern(marker) for marker in SUPPRESSION_MARKERS]

# The names earlier rounds and their docs use, kept so a reader's grep still works.
TEST_SKIP_MARKERS = SKIP_MARKERS
TEST_SKIP_PATTERNS = SKIP_PATTERNS

TEST_DIR_PARTS = {"tests", "test", "__tests__", "spec", "specs", "e2e"}

# Extensions whose content is code: a suppression marker in one of these switches off a
# checker. The same text in a document is prose (D-39).
CODE_SUFFIXES = {
    ".py", ".pyi", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue", ".svelte",
    ".go", ".rs", ".rb", ".java", ".kt", ".cs", ".php", ".sh", ".bash", ".sql",
}

_DRIVE = re.compile(r"^[A-Za-z]:")


@dataclass(frozen=True)
class Violation:
    path: str
    rule: str
    detail: str

    def as_dict(self) -> dict[str, str]:
        return {"path": self.path, "rule": self.rule, "detail": self.detail}


def normalise_path(path: str) -> tuple[str, str | None]:
    """Return ``(normalised, problem)``.

    ``problem`` is ``None`` for a usable relative path, ``"absolute"`` for a path that
    names a location outside the project by being absolute, ``"escape"`` for one that
    climbs out of the root, and ``"empty"`` for a path with nothing in it.
    """
    raw = path.strip().replace("\\", "/")
    if not raw:
        return "", "empty"
    if raw.startswith("/") or _DRIVE.match(raw):
        return raw, "absolute"
    normal = posixpath.normpath(raw)
    if normal in (".", ""):
        return "", "empty"
    if normal == ".." or normal.startswith("../"):
        return normal, "escape"
    return normal, None


def _glob(path_parts: list[str], pattern_parts: list[str]) -> bool:
    if not pattern_parts:
        return not path_parts
    head = pattern_parts[0]
    if head == "**":
        rest = pattern_parts[1:]
        if not rest:
            return True
        return any(_glob(path_parts[start:], rest) for start in range(len(path_parts) + 1))
    if not path_parts:
        return False
    # D-38: case-insensitive, because a case-insensitive filesystem would open the file.
    if not fnmatchcase(path_parts[0].casefold(), head.casefold()):
        return False
    return _glob(path_parts[1:], pattern_parts[1:])


def matches(path: str, pattern: str) -> bool:
    """True when ``path`` is protected by ``pattern`` (see the module docstring)."""
    normal, problem = normalise_path(path)
    if problem is not None:
        return False
    raw_pattern = pattern.strip().replace("\\", "/")
    anchored = raw_pattern.startswith("/")
    pattern_parts = [part for part in raw_pattern.lstrip("/").split("/") if part not in ("", ".")]
    if not pattern_parts:
        return False
    path_parts = [part.casefold() for part in normal.split("/")]
    if anchored:
        return _glob(path_parts, pattern_parts)
    # Unanchored patterns match at any depth: a nested copy of a protected file is
    # the same file, and the plan's layout nests every one of these classes.
    return any(_glob(path_parts[start:], pattern_parts) for start in range(len(path_parts)))


def protected_paths_for(conn: psycopg.Connection, project: dict[str, Any]) -> list[str]:
    patterns: list[str] = list(DEFAULT_PROTECTED_PATHS)
    rows = db.q(
        conn,
        "SELECT manifest_json FROM pack WHERE id = ANY(%s)",
        ([project["frontend_pack_id"], project["backend_pack_id"]],),
    )
    for row in rows:
        for pattern in (row["manifest_json"] or {}).get("protected_paths", []):
            if pattern not in patterns:
                patterns.append(pattern)
    return patterns


def allow_patterns_for(conn: psycopg.Connection, project: dict[str, Any]) -> list[str]:
    """Paths a pack allows its own fixtures to use (D-38).

    The default list blocks ``gates/**`` and ``conftest.py`` everywhere, which is right
    for product code and wrong for a pack whose own test fixtures live in such a
    directory. A pack manifest names those paths explicitly; nothing else is allowed.
    """
    allowed: list[str] = []
    rows = db.q(
        conn,
        "SELECT manifest_json FROM pack WHERE id = ANY(%s)",
        ([project["frontend_pack_id"], project["backend_pack_id"]],),
    )
    for row in rows:
        for pattern in (row["manifest_json"] or {}).get("protected_path_allow", []):
            if pattern not in allowed:
                allowed.append(pattern)
    return allowed


def is_test_file(path: str) -> bool:
    """True when ``path`` is a test file, the only place a skip marker means anything."""
    parts = path.split("/")
    if any(part.casefold() in TEST_DIR_PARTS for part in parts[:-1]):
        return True
    name = parts[-1].casefold()
    return (name.startswith("test_") or name.endswith("_test.py")
            or ".test." in name or ".spec." in name)


def is_code_file(path: str) -> bool:
    """True when ``path`` is code, where a suppression marker silences a checker."""
    return Path(path).suffix.casefold() in CODE_SUFFIXES


def marker_hit(path: str, content: str, *, skip_markers: list[str] | None = None) -> str | None:
    """The first marker ``content`` carries for ``path``, or ``None``.

    Skip markers count in test files only; suppression markers count in every code file,
    because that is where they do their damage (D-39).

    A caller-supplied list goes through the same boundary-aware pattern as the default
    list (D-27): the earlier branch searched ``marker in content``, so an explicit list
    reported ``xit(`` inside ``exit(``. Nothing in the tree passes one today, and the
    keyword-only form keeps it that way: no positional argument can land here.
    """
    if is_test_file(path):
        if skip_markers is None:
            found = next((item for item in SKIP_PATTERNS if item.search(content)), None)
            if found is not None:
                return found.pattern
        else:
            for marker in skip_markers:
                if _marker_pattern(marker).search(content):
                    return marker
    if is_code_file(path):
        found = next((item for item in SUPPRESSION_PATTERNS if item.search(content)), None)
        if found is not None:
            return found.pattern
    return None


def _symlinked(root: Path, normal: str) -> bool:
    """True when the target, or any directory on the way to it, is a symlink."""
    current = root
    for part in normal.split("/"):
        current = current / part
        if current.is_symlink():
            return True
    return False


def check_files(files: Iterable[dict[str, str]], patterns: list[str],
                *, skip_markers: list[str] | None = None,
                root: Path | None = None,
                allow_patterns: Iterable[str] = ()) -> list[Violation]:
    """Check a diff. ``root`` enables the filesystem checks (a symlinked target)."""
    allow = [pattern for pattern in allow_patterns if pattern]
    violations: list[Violation] = []
    for file in files:
        path = file.get("path", "")
        content = file.get("content", "")
        normal, problem = normalise_path(path)
        if problem == "absolute":
            violations.append(Violation(
                path, "PATH-ESCAPE",
                "absolute path; a diff may only name files inside the project"))
            continue
        if problem == "escape":
            violations.append(Violation(path, "PATH-ESCAPE", "path climbs out of the project root after normalisation"))
            continue
        if problem == "empty":
            violations.append(Violation(path, "PATH-EMPTY", "empty path in a diff"))
            continue
        allowed = any(matches(normal, pattern) for pattern in allow)
        # D-39c: an allow-list entry says "this path may be written", not "anything goes
        # here". A symlinked target and a suppression marker are refused either way.
        if root is not None and _symlinked(Path(root), normal):
            violations.append(Violation(
                normal, "SYMLINK-TARGET",
                "the target is a symlink; a diff may not redirect a write outside the project"))
            continue
        if not allowed:
            for pattern in patterns:
                if matches(normal, pattern):
                    violations.append(Violation(normal, "PROTECTED-PATH",
                                                f"matches protected pattern {pattern!r}"))
                    break
        hit = marker_hit(normal, content, skip_markers=skip_markers)
        if hit is not None:
            violations.append(Violation(normal, "TEST-SKIP-MARKER",
                                        f"contains the skip or suppression marker {hit!r}"))
    return violations


def check_project(conn: psycopg.Connection, project: dict[str, Any],
                  files: Iterable[dict[str, str]], stage_key: str | None = None,
                  *, root: Path | None = None) -> list[Violation]:
    patterns = protected_paths_for(conn, project)
    if stage_key == DEPENDENCY_OWNER_STAGE:
        patterns = [pattern for pattern in patterns if pattern not in DEPENDENCY_PROTECTED_PATHS]
    elif stage_key != CONTRACT_OWNER_STAGE:
        patterns = patterns + CONTRACT_PROTECTED_PATHS
    return check_files(files, patterns, allow_patterns=allow_patterns_for(conn, project), root=root)
