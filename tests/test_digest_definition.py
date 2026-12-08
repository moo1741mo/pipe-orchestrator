"""D-50: the source-tree digest definition is versioned, and the new version measures .github.

The reviewer's reason for the change: the workflow file decides which checks execute, in what
order, and whether a failure blocks later jobs, so a defect there can undermine the whole
hosted gate process. Linting is not a substitute, because a valid workflow can still be
changed after it was validated.

The old definition stays as a named legacy version. These tests hold both ends: the new one
moves when the workflow changes, the legacy one keeps the scope its recorded hashes measured,
and neither of them silently picks up state that is not source.
"""
from __future__ import annotations

import hashlib
import json

import pytest

from pipe import selfbundle
from pipe.hashing import sha256_text


def probe(tmp_path):
    """A small tree with one source file and one workflow file."""
    root = tmp_path / "probe"
    (root / "src").mkdir(parents=True)
    (root / "src" / "a.py").write_text("x = 1\n")
    (root / ".github" / "workflows").mkdir(parents=True)
    (root / ".github" / "workflows" / "ci.yml").write_text("on: push\njobs: {}\n")
    return root


def test_the_new_definition_moves_when_the_workflow_changes(tmp_path):
    root = probe(tmp_path)
    before = selfbundle.source_tree(root, "v2-workflows")["tree_sha256"]
    (root / ".github" / "workflows" / "ci.yml").write_text("on: pull_request\njobs: {}\n")
    after = selfbundle.source_tree(root, "v2-workflows")["tree_sha256"]
    assert before != after


def test_the_new_definition_moves_for_a_workflow_that_is_not_ci_yml(tmp_path):
    root = probe(tmp_path)
    before = selfbundle.source_tree(root, "v2-workflows")["tree_sha256"]
    (root / ".github" / "dependabot.yml").write_text("version: 2\n")
    after = selfbundle.source_tree(root, "v2-workflows")["tree_sha256"]
    assert before != after


def test_the_legacy_definition_ignores_the_workflow_file(tmp_path):
    """This is the gap the new definition closes, kept visible so it is not forgotten."""
    root = probe(tmp_path)
    before = selfbundle.source_tree(root, "v1-legacy")["tree_sha256"]
    (root / ".github" / "workflows" / "ci.yml").write_text("on: pull_request\njobs: {}\n")
    after = selfbundle.source_tree(root, "v1-legacy")["tree_sha256"]
    assert before == after


def test_the_two_definitions_disagree_on_the_same_tree(tmp_path):
    root = probe(tmp_path)
    assert (selfbundle.source_tree(root, "v1-legacy")["tree_sha256"]
            != selfbundle.source_tree(root, "v2-workflows")["tree_sha256"])


def test_neither_definition_measures_generated_state_or_caches(tmp_path):
    root = probe(tmp_path)
    before = {name: selfbundle.source_tree(root, name)["tree_sha256"]
              for name in ("v1-legacy", "v2-workflows")}
    for path in ("var/runs/run.json", "src/__pycache__/a.cpython-310.pyc", ".git/HEAD",
                 "htmlcov/index.html", "pipe_orchestrator.egg-info/PKG-INFO",
                 "coverage.xml", "docs/M1-review-bundle-r4.txt", ".coverage"):
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("generated\n")
    for name, digest in before.items():
        assert selfbundle.source_tree(root, name)["tree_sha256"] == digest, name


def test_a_file_no_definition_includes_does_not_move_either_digest(tmp_path):
    root = probe(tmp_path)
    before = {name: selfbundle.source_tree(root, name)["tree_sha256"]
              for name in ("v1-legacy", "v2-workflows")}
    (root / "notes.txt").write_text("scratch\n")
    for name, digest in before.items():
        assert selfbundle.source_tree(root, name)["tree_sha256"] == digest, name


def test_a_source_byte_moves_both_definitions(tmp_path):
    root = probe(tmp_path)
    before = {name: selfbundle.source_tree(root, name)["tree_sha256"]
              for name in ("v1-legacy", "v2-workflows")}
    (root / "src" / "a.py").write_text("x = 2\n")
    for name, digest in before.items():
        assert selfbundle.source_tree(root, name)["tree_sha256"] != digest, name


def test_the_digest_says_which_definition_measured_it(tmp_path):
    root = probe(tmp_path)
    for name in ("v1-legacy", "v2-workflows"):
        assert selfbundle.source_tree(root, name)["definition"] == name
    assert selfbundle.source_tree(root)["definition"] == selfbundle.SOURCE_DEFINITION
    assert selfbundle.SOURCE_DEFINITION == "v2-workflows"


def test_an_unknown_definition_is_refused_rather_than_defaulted(tmp_path):
    root = probe(tmp_path)
    with pytest.raises(selfbundle.BundleError, match="unknown source-tree digest definition"):
        selfbundle.source_tree(root, "v3-imaginary")
    with pytest.raises(selfbundle.BundleError, match="known definitions: v1-legacy, v2-workflows"):
        selfbundle.source_tree(root, "")


def test_the_legacy_preimage_is_the_original_one(tmp_path):
    """A v1 digest is the sorted file list and nothing else, so hashes recorded under it stay
    reproducible. Computed here from the files, without the module's own code."""
    root = tmp_path / "flat"
    root.mkdir()
    (root / "README.md").write_text("hello\n")
    (root / "Makefile").write_text("all:\n")
    expected_files = [[path, hashlib.sha256((root / path).read_bytes()).hexdigest()]
                      for path in sorted(["Makefile", "README.md"])]
    expected = sha256_text(json.dumps(expected_files, separators=(",", ":")))
    assert selfbundle.source_tree(root, "v1-legacy")["tree_sha256"] == expected


def test_the_new_preimage_names_the_definition(tmp_path):
    """The name is inside the hash, so a v2 digest cannot be read as a v1 digest of the same
    files, and the two never collide even when the file sets are identical."""
    root = tmp_path / "flat"
    root.mkdir()
    (root / "README.md").write_text("hello\n")
    ordered = [["README.md", hashlib.sha256(b"hello\n").hexdigest()]]
    expected = sha256_text(json.dumps({"definition": "v2-workflows", "files": ordered},
                                      separators=(",", ":"), sort_keys=True))
    assert selfbundle.source_tree(root, "v2-workflows")["tree_sha256"] == expected
    assert (selfbundle.source_tree(root, "v2-workflows")["tree_sha256"]
            != selfbundle.source_tree(root, "v1-legacy")["tree_sha256"])


def test_the_legacy_definition_is_frozen():
    """The recorded legacy hashes are only valid for the scope they measured, so this
    definition may not be edited. If this test fails, a historical digest was redefined."""
    legacy = selfbundle.SOURCE_DEFINITIONS["v1-legacy"]
    assert legacy["include"] == ("src", "tests", "migrations", "fixtures", "scripts", "docs",
                                 "Makefile", "pyproject.toml", "requirements.txt",
                                 "requirements-dev.txt", "README.md")
    assert legacy["exclude_parts"] == {"__pycache__", ".pytest_cache", ".mypy_cache",
                                       ".ruff_cache", "var", ".git", "pipe_orchestrator.egg-info",
                                       "htmlcov"}
    assert legacy["exclude_prefixes"] == ("M1-review-bundle", "m1_gate-r", "m1_gate.part",
                                          "coverage.xml", ".coverage")
    assert legacy["names_itself"] is False


def test_the_new_definition_adds_exactly_one_entry(tmp_path):
    """v2 is v1 plus .github: nothing else was quietly widened or narrowed."""
    legacy = selfbundle.SOURCE_DEFINITIONS["v1-legacy"]
    current = selfbundle.SOURCE_DEFINITIONS["v2-workflows"]
    assert set(current["include"]) - set(legacy["include"]) == {".github"}
    assert set(legacy["include"]) - set(current["include"]) == set()
    assert current["exclude_parts"] == legacy["exclude_parts"]
    assert current["exclude_prefixes"] == legacy["exclude_prefixes"]
    assert current["names_itself"] is True


def test_every_file_under_github_is_measured_not_only_workflow_yaml(tmp_path):
    """The review asked whether .github means the whole directory. It does: the definition
    includes the directory and walks it recursively, so CODEOWNERS, an action's own config and
    a workflow in a subdirectory each move the digest on their own."""
    root = probe(tmp_path)
    files = {
        ".github/CODEOWNERS": "* @owner\n",
        ".github/actions/build/action.yml": "name: build\nruns:\n  using: composite\n",
        ".github/ISSUE_TEMPLATE/bug.md": "---\nname: bug\n---\n",
        ".github/workflows/nested/deep.yml": "on: workflow_dispatch\n",
        ".github/pull_request_template.md": "thanks\n",
    }
    for path, text in files.items():
        before = selfbundle.source_tree(root, "v2-workflows")["tree_sha256"]
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        after = selfbundle.source_tree(root, "v2-workflows")["tree_sha256"]
        assert before != after, f"{path} did not move the v2 digest"
        target.unlink()
        assert selfbundle.source_tree(root, "v2-workflows")["tree_sha256"] == before, path


def test_the_same_github_files_never_move_the_legacy_digest(tmp_path):
    root = probe(tmp_path)
    before = selfbundle.source_tree(root, "v1-legacy")["tree_sha256"]
    for path in (".github/CODEOWNERS", ".github/actions/build/action.yml",
                 ".github/workflows/nested/deep.yml"):
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x\n")
    assert selfbundle.source_tree(root, "v1-legacy")["tree_sha256"] == before


def test_repeated_calculation_is_deterministic(tmp_path):
    """Two calculations of the same tree agree, including after the files' mtimes change and
    after an unrelated read, so a digest difference always means a content difference."""
    import os

    root = probe(tmp_path)
    first = selfbundle.source_tree(root, "v2-workflows")
    second = selfbundle.source_tree(root, "v2-workflows")
    assert first["tree_sha256"] == second["tree_sha256"]
    assert first["files"] == second["files"]
    for path in root.rglob("*"):
        if path.is_file():
            os.utime(path, (1, 1))
    third = selfbundle.source_tree(root, "v2-workflows")
    assert third["tree_sha256"] == first["tree_sha256"]
    assert third["files"] == first["files"]


def test_each_definition_states_the_scope_it_measures():
    for name, spec in selfbundle.SOURCE_DEFINITIONS.items():
        assert spec["measures"].strip(), name
    assert ".github/ recursively" in selfbundle.SOURCE_DEFINITIONS["v2-workflows"]["measures"]
    assert ".github is not measured" in selfbundle.SOURCE_DEFINITIONS["v1-legacy"]["measures"]
