"""Protected-path enforcement (plan section 2.1 and Appendix G.2).

Every diff an agent produces is checked before gates run. A hit fails the attempt:
gate configuration, CI, lint and type-check configuration, coverage and mutation
thresholds, pack manifests, lockfiles, and test-skip markers.

Matching rules (M1 review D-19):

* a pattern matches at any depth unless it starts with ``/`` (root-anchored);
  ``app/pyproject.toml`` and ``packs/frontend-react/pack.yaml`` are protected by the
  same patterns that protect the root files, because the plan's own layout nests them;
* ``**`` matches zero or more path components, ``*`` and ``?`` match inside one;
* a path is normalised with ``posixpath.normpath`` first, so ``./pyproject.toml`` and
  ``a/../pyproject.toml`` are the same file as ``pyproject.toml``;
* an absolute path, or one that still climbs out of the root (``../x``), is a
  violation in its own right: the check refuses to guess which file it means.
"""
from __future__ import annotations

import posixpath
import re
from collections.abc import Iterable
from dataclasses import dataclass
from fnmatch import fnmatchcase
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

TEST_SKIP_MARKERS = [
    "it.skip(",
    "describe.skip(",
    "test.skip(",
    "xit(",
    "xdescribe(",
    "pytest.mark.skip",
    "pytest.mark.xfail",
    "pytest.skip(",
    "unittest.skip",
    "@ts-ignore",
    "@ts-expect-error",
    "// eslint-disable",
    "/* eslint-disable",
    "# noqa",
]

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
    if not fnmatchcase(path_parts[0], head):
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
    path_parts = normal.split("/")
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


def check_files(files: Iterable[dict[str, str]], patterns: list[str],
                skip_markers: list[str] | None = None) -> list[Violation]:
    markers = skip_markers if skip_markers is not None else TEST_SKIP_MARKERS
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
        for pattern in patterns:
            if matches(normal, pattern):
                violations.append(Violation(normal, "PROTECTED-PATH", f"matches protected pattern {pattern!r}"))
                break
        for marker in markers:
            if marker in content:
                violations.append(Violation(normal, "TEST-SKIP-MARKER",
                                            f"contains the skip or suppression marker {marker!r}"))
                break
    return violations


def check_project(conn: psycopg.Connection, project: dict[str, Any],
                  files: Iterable[dict[str, str]], stage_key: str | None = None) -> list[Violation]:
    patterns = protected_paths_for(conn, project)
    if stage_key != CONTRACT_OWNER_STAGE:
        patterns = patterns + CONTRACT_PROTECTED_PATHS
    return check_files(files, patterns)
