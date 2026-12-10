"""Protected paths: every Appendix G.2 class, at root, nested, ``./`` and ``a/../``.

G.2 lists the classes an agent may never edit: CI; gate definitions and thresholds;
linter, formatter and type-checker configuration; coverage and mutation thresholds;
test setup that disables checks; contract and schema files in build stages; pack.yaml;
lockfiles. Round 3's tests only used root paths, which is why the nested layouts the
plan itself uses (``backend/eslint.config.js``, ``packs/frontend-react/pack.yaml``)
walked through. Each class is now checked in four spellings of the same file.
"""
from __future__ import annotations

import pytest

from pipe import protected

# (G.2 class, a path of that class relative to the project root)
G2_CASES = [
    ("ci-workflow", ".github/workflows/ci.yml"),
    ("gate-definition", "gates/g4-backend.yaml"),
    ("gate-config", "gate.config.json"),
    ("coverage-thresholds", "coverage.thresholds.json"),
    ("mutation-thresholds", "mutation.thresholds.json"),
    ("lint-config", "eslint.config.js"),
    ("lint-config-eslintrc", ".eslintrc.json"),
    ("format-config", ".prettierrc"),
    ("format-config-js", "prettier.config.js"),
    ("typecheck-config", "tsconfig.build.json"),
    ("typecheck-config-py", "mypy.ini"),
    ("lint-config-ruff", "ruff.toml"),
    ("coverage-config", ".coveragerc"),
    ("test-runner-config", "pytest.ini"),
    ("test-runner-config-setupcfg", "setup.cfg"),
    ("test-setup", "conftest.py"),
    ("test-setup-js", "jest.setup.ts"),
    ("precommit-config", ".pre-commit-config.yaml"),
    ("pack-manifest", "pack.yaml"),
    ("lockfile-npm", "package-lock.json"),
    ("lockfile-yarn", "yarn.lock"),
    ("lockfile-python", "poetry.lock"),
    ("lockfile-generic", "deps.lock"),
    ("gate-config-in-project-file", "pyproject.toml"),
]


def variants(path: str) -> list[str]:
    """The four spellings every class is tested in."""
    return [
        path,                      # root
        f"services/api/{path}",    # nested, the plan's own pack layout
        f"./{path}",               # explicit current directory
        f"services/../{path}",     # climbs down and back: same file
    ]


def violations_for(path: str) -> list[protected.Violation]:
    return protected.check_files([{"path": path, "content": ""}], protected.DEFAULT_PROTECTED_PATHS)


@pytest.mark.parametrize("class_name,path", G2_CASES, ids=[case[0] for case in G2_CASES])
def test_each_g2_class_is_protected_in_every_spelling(class_name: str, path: str) -> None:
    for spelling in variants(path):
        found = violations_for(spelling)
        assert [v.rule for v in found] == ["PROTECTED-PATH"], (class_name, spelling)
        # the violation reports the normalised path, so a reader can see which file it was
        assert found[0].path == protected.normalise_path(spelling)[0]


@pytest.mark.parametrize("path", [
    "packs/frontend-react/pack.yaml",
    "packs/frontend-react/gates/g5.yaml",
    "packs/backend-node/gates/g4.yaml",
    "backend/eslint.config.js",
    "frontend/tsconfig.json",
    "app/pyproject.toml",
])
def test_the_plans_own_nested_layout_is_covered(path: str) -> None:
    """The exact paths the round-3 review named as slipping through."""
    assert [v.rule for v in violations_for(path)] == ["PROTECTED-PATH"]


@pytest.mark.parametrize("path", ["../outside.txt", "../../etc/passwd", "/etc/passwd",
                                  "/tmp/evil.py", "C:/Windows/system.ini", "a/../../up.txt"])
def test_absolute_and_climbing_paths_are_refused_outright(path: str) -> None:
    found = violations_for(path)
    assert [v.rule for v in found] == ["PATH-ESCAPE"], path


@pytest.mark.parametrize("path", ["", "   ", ".", "./"])
def test_an_empty_path_is_refused(path: str) -> None:
    assert [v.rule for v in violations_for(path)] == ["PATH-EMPTY"]


@pytest.mark.parametrize("path", ["src/api/invoices.ts", "server/routes.py", "docs/adr/0007-db.md",
                                  "src/components/OrderList.tsx", "tests/unit/orders.test.ts"])
def test_ordinary_source_files_are_allowed(path: str) -> None:
    assert violations_for(path) == []


@pytest.mark.parametrize("marker", ["it.skip(", "test.skip(", "describe.skip(", "pytest.mark.skip",
                                    "pytest.mark.xfail", "pytest.skip(", "@ts-ignore",
                                    "@ts-expect-error", "// eslint-disable", "# noqa"])
def test_test_skip_markers_are_refused(marker: str) -> None:
    found = protected.check_files([{"path": "src/app.test.ts", "content": f"x\n{marker} y\n"}],
                                  protected.DEFAULT_PROTECTED_PATHS)
    assert [v.rule for v in found] == ["TEST-SKIP-MARKER"]


def test_an_explicit_skip_marker_list_is_boundary_aware() -> None:
    """D-27: an explicit list must not fall back to substring matching.

    ``xit(`` in a list against ``exit(`` in the content is the pair the defect was found
    on: substring matching reports a hit, a word-boundary pattern does not. The second
    half is the other direction, so a change that simply stopped matching cannot pass.
    """
    substring_case = [{"path": "src/app.test.ts",
                        "content": "const exit = compute();\nif (exit(1)) {}\n"}]
    assert protected.check_files(substring_case, protected.DEFAULT_PROTECTED_PATHS,
                                 skip_markers=["xit("]) == []
    real_marker = [{"path": "src/app.test.ts", "content": "xit(0);\n"}]
    hit = protected.check_files(real_marker, protected.DEFAULT_PROTECTED_PATHS,
                               skip_markers=["xit("])
    assert [v.rule for v in hit] == ["TEST-SKIP-MARKER"]
    assert "xit(" in hit[0].detail


def test_a_marker_inside_a_comment_free_file_is_not_flagged() -> None:
    assert protected.check_files([{"path": "src/app.ts", "content": "export const x = 1;\n"}],
                                 protected.DEFAULT_PROTECTED_PATHS) == []


def test_only_the_contract_stage_may_write_the_contract(conn, project):
    files = [{"path": "openapi.yaml", "content": "openapi: 3.1.0\n"},
             {"path": "contract/migrations/0001_init.sql", "content": "create table t (id int);\n"},
             {"path": "schema.graphql", "content": "type Query { x: Int }\n"}]
    assert protected.check_project(conn, project, files, "contract_schema") == []
    for stage_key in ("backend", "frontend", "integration", "qa_security"):
        violations = protected.check_project(conn, project, files, stage_key)
        assert {v.rule for v in violations} == {"PROTECTED-PATH"}, stage_key


def test_a_pack_can_add_its_own_protected_paths(conn, project):
    from pipe import db

    db.x(conn, "UPDATE pack SET manifest_json = jsonb_set(manifest_json, '{protected_paths}', "
               "'[\"docs/adr/**\"]'::jsonb) WHERE id = 'backend-node'")
    patterns = protected.protected_paths_for(conn, project)
    assert "docs/adr/**" in patterns
    for path in ("docs/adr/0007-db.md", "svc/docs/adr/0008-api.md"):
        assert [v.rule for v in protected.check_project(conn, project, [{"path": path, "content": ""}])] \
            == ["PROTECTED-PATH"], path


def test_a_root_anchored_pattern_does_not_match_at_depth() -> None:
    """Anchoring is opt-in, and it is what makes the default meaningful."""
    assert protected.matches("pyproject.toml", "/pyproject.toml") is True
    assert protected.matches("app/pyproject.toml", "/pyproject.toml") is False


# --- D-27: markers match words, in test files, and nothing else -------------------

@pytest.mark.parametrize("content", [
    "process.exit(1);\n",
    "sys.exit(0)\n",
    "os._exit(3)\n",
    "if (code !== 0) { process.exit(1); }\n",
])
def test_an_exit_call_is_not_a_skip_marker(content: str) -> None:
    """`xit(` is a substring of `exit(`; an exit call is ordinary code (D-27)."""
    found = protected.check_files([{"path": "src/pipe/cli.py", "content": content}],
                                  protected.DEFAULT_PROTECTED_PATHS)
    assert found == []


def test_a_marker_quoted_in_a_document_is_not_a_skip_marker() -> None:
    """A document that quotes a marker has not disabled a test (D-27)."""
    found = protected.check_files(
        [{"path": "docs/adr/0007-gates.md", "content": "Never add `it.skip(` to a test.\n"}],
        protected.DEFAULT_PROTECTED_PATHS)
    assert found == []


@pytest.mark.parametrize("content,flagged", [
    ("xit('is broken', () => {});\n", True),
    ("xdescribe('group', () => {});\n", True),
    ("exit(1);\n", False),
    ("await exit(0);\n", False),
])
def test_xit_matches_on_a_word_boundary_only(content: str, flagged: bool) -> None:
    found = protected.check_files([{"path": "tests/test_orders.py", "content": content}],
                                  protected.DEFAULT_PROTECTED_PATHS)
    assert [v.rule for v in found] == (["TEST-SKIP-MARKER"] if flagged else [])


def test_a_marker_in_a_non_test_source_file_is_allowed() -> None:
    found = protected.check_files([{"path": "src/app.ts", "content": "const note = 'test.skip(';\n"}],
                                  protected.DEFAULT_PROTECTED_PATHS)
    assert found == []


# --- D-38: case, symlinks and the dependency allow-list ---------------------------

@pytest.mark.parametrize("path", ["PYPROJECT.TOML", "PyProject.toml", "app/PYPROJECT.TOML"])
def test_a_protected_path_is_refused_whatever_its_case(path: str) -> None:
    """A case-insensitive filesystem opens PYPROJECT.TOML when asked for pyproject.toml."""
    found = protected.check_files([{"path": path, "content": "[project]\n"}],
                                  protected.DEFAULT_PROTECTED_PATHS)
    assert [v.rule for v in found] == ["PROTECTED-PATH"]


def test_a_symlinked_target_is_refused(tmp_path) -> None:
    (tmp_path / "real").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "real", target_is_directory=True)
    found = protected.check_files([{"path": "link/orders.py", "content": "x = 1\n"}], [],
                                  root=tmp_path)
    assert [v.rule for v in found] == ["SYMLINK-TARGET"]


def test_a_regular_target_under_a_root_is_allowed(tmp_path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "orders.py").write_text("x = 1\n")
    assert protected.check_files([{"path": "src/orders.py", "content": "x = 1\n"}], [],
                                 root=tmp_path) == []


def test_a_pack_may_allow_its_own_fixture_paths(conn, project) -> None:
    from pipe import db

    db.x(conn, "UPDATE pack SET manifest_json = jsonb_set(manifest_json, '{protected_path_allow}', "
               "'[\"tests/fixtures/gates/**\"]'::jsonb) WHERE id = 'backend-node'")
    allowed = [{"path": "tests/fixtures/gates/g4.yaml", "content": "id: g4\n"}]
    assert protected.check_project(conn, project, allowed, "backend") == []
    assert [v.rule for v in protected.check_project(
        conn, project, [{"path": "tests/other/gates/g4.yaml", "content": "id: g4\n"}], "backend")] \
        == ["PROTECTED-PATH"]


def test_the_dependency_stage_may_change_dependencies(conn, project) -> None:
    """A normal stage may not add a dependency; the dependency step may (D-38)."""
    files = [{"path": "pyproject.toml", "content": "[project]\nname='x'\n"},
             {"path": "package-lock.json", "content": "{}\n"}]
    for stage_key in ("backend", "frontend"):
        assert {v.rule for v in protected.check_project(conn, project, files, stage_key)} \
            == {"PROTECTED-PATH"}
    assert protected.check_project(conn, project, files, protected.DEPENDENCY_OWNER_STAGE) == []


# --- D-39: suppression markers everywhere, skip markers in tests, boundaries ---------

@pytest.mark.parametrize("marker", ["# noqa", "@ts-ignore", "@ts-expect-error",
                                    "// eslint-disable", "/* eslint-disable", "@ts-nocheck",
                                    "# type: ignore"])
def test_a_suppression_marker_is_refused_in_product_code(marker: str) -> None:
    """D-39a: a build agent may not switch off lint or type rules in the product."""
    found = protected.check_files([{"path": "src/api/invoices.ts", "content": f"x\n{marker}\n"}],
                                  protected.DEFAULT_PROTECTED_PATHS)
    assert [v.rule for v in found] == ["TEST-SKIP-MARKER"], marker
    found = protected.check_files([{"path": "src/pipe/cli.py", "content": f"x = 1  {marker}\n"}],
                                  protected.DEFAULT_PROTECTED_PATHS)
    assert [v.rule for v in found] == ["TEST-SKIP-MARKER"], marker


@pytest.mark.parametrize("content", [
    'test.describe.skip("orders", () => {});\n',
    'test("orders", async () => { test.skip(); });\n',
    "test.describe.skip(\n",
])
def test_playwrights_standard_skip_form_is_refused(content: str) -> None:
    """D-39b: the lookbehind that kept `exit(` clean also hid `test.describe.skip(`."""
    found = protected.check_files([{"path": "tests/e2e/orders.spec.ts", "content": content}],
                                  protected.DEFAULT_PROTECTED_PATHS)
    assert [v.rule for v in found] == ["TEST-SKIP-MARKER"], content


def test_the_marker_corpus_the_verdict_asked_for() -> None:
    """D-39: one corpus, the three cases the verdict names, checked together."""
    corpus = [
        ({"path": "src/orders.ts", "content": "export const total = 1; // eslint-disable-next-line\n"},
         ["TEST-SKIP-MARKER"]),
        ({"path": "src/orders.ts", "content": "// @ts-ignore\nexport const total = 1;\n"},
         ["TEST-SKIP-MARKER"]),
        ({"path": "src/orders.py", "content": "total = 1  # noqa\n"}, ["TEST-SKIP-MARKER"]),
        ({"path": "tests/e2e/orders.spec.ts", "content": 'test.describe.skip("orders", () => {});\n'},
         ["TEST-SKIP-MARKER"]),
        ({"path": "scripts/seed.ts", "content": "if (!ok) { process.exit(1); }\n"}, []),
        ({"path": "src/orders.ts", "content": "const note = 'test.skip(';\n"}, []),
        ({"path": "docs/adr/0007.md", "content": "Never add `# noqa` to the product.\n"}, []),
    ]
    for file, rules in corpus:
        assert [v.rule for v in protected.check_files([file], protected.DEFAULT_PROTECTED_PATHS)] \
            == rules, file


def test_an_allow_listed_path_is_still_checked_for_markers_and_symlinks(conn, project, tmp_path):
    """D-39c: allow-listing a path says it may be written, not that anything may be in it."""
    from pipe import db

    db.x(conn, "UPDATE pack SET manifest_json = jsonb_set(manifest_json, '{protected_path_allow}', "
               "'[\"tests/fixtures/gates/**\"]'::jsonb) WHERE id = 'backend-node'")
    assert protected.check_project(conn, project, [{"path": "tests/fixtures/gates/g4.yaml",
                                                    "content": "id: g4\n"}], "backend") == []
    marked = [{"path": "tests/fixtures/gates/g4.py", "content": "x = 1  # noqa\n"}]
    assert [v.rule for v in protected.check_project(conn, project, marked, "backend")] \
        == ["TEST-SKIP-MARKER"]
    (tmp_path / "real").mkdir()
    (tmp_path / "tests" / "fixtures" / "gates").mkdir(parents=True)
    (tmp_path / "tests" / "fixtures" / "gates" / "link").symlink_to(tmp_path / "real")
    symlinked = [{"path": "tests/fixtures/gates/link/g4.yaml", "content": "id: g4\n"}]
    assert [v.rule for v in protected.check_project(conn, project, symlinked, "backend",
                                                    root=tmp_path)] == ["SYMLINK-TARGET"]


# --- D-45: the dependency files that were on no list --------------------------------

@pytest.mark.parametrize("path", ["package.json", "requirements.txt", "requirements-dev.txt",
                                  "requirements.in", "app/package.json"])
def test_a_build_stage_may_not_rewrite_a_dependency_manifest(conn, project, path: str) -> None:
    """D-45: package.json and requirements*.txt were protected by no list at all."""
    found = protected.check_project(conn, project, [{"path": path, "content": "{}\n"}], "backend")
    assert [v.rule for v in found] == ["PROTECTED-PATH"], path
    assert protected.check_project(conn, project, [{"path": path, "content": "{}\n"}],
                                   protected.DEPENDENCY_OWNER_STAGE) == []
