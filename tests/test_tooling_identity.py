"""The cases round 11 asked for, inside the measured set rather than in a self-test beside it.

Round 11 ruled that a runner's tests belong in the tree whose identity the runner computes, and that
the runner's own bytes must be pinned by a value supplied to the check independently. Both are here:
the rules are exercised against a miniature tree built in tmp_path, so a case can plant a file and
watch the identity refuse, and the last case pins var/followup/tooling_identity.py by hash and by the
commit that contains those bytes, then shows a modified runner refused by the merger that reads it.

These tests deliberately avoid the database fixtures in tests/conftest.py: the runner is loaded by
path with importlib, because it lives in var/followup/ and is not an installed module.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RUNNER = "var/followup/tooling_identity.py"
# Supplied to the check from outside the runner it identifies. A runner that rewrote its own manifest
# could report a valid identity; it cannot rewrite these three values without changing its own bytes,
# which the first of them covers.
RUNNER_SHA256 = "37fc96b4acc45777f0b136594ee14ce502d02c8954d050667cd49ee0aff964f7"
RUNNER_COMMIT = "3a13ec2ffa4d6df385c4c65419b74eeccd84e87e"
RUNNER_DEFINITION = "tooling-v1"


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def runner():
    return load("tooling_identity_under_test", ROOT / RUNNER)


def merger():
    return load("gates_merge_under_test", ROOT / "var" / "followup" / "gates_merge.py")


def real():
    """The runner as it ships, with the repository's own operations and classifications."""
    return runner()


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def mini_tree(tmp_path: Path):
    """A miniature tooling tree: one entry point, one helper, one schema, one classified extra."""
    for name in ("scripts", "tests", "src/pipe", "var/followup", "var/data"):
        (tmp_path / name).mkdir(parents=True, exist_ok=True)
    (tmp_path / "scripts" / "run.py").write_text("import helper\nimport json\nimport var.followup.rules\n")
    (tmp_path / "scripts" / "helper.py").write_text("import schema\n")
    (tmp_path / "scripts" / "schema.py").write_text("LIMIT = 3\n")
    (tmp_path / "scripts" / "authoring.py").write_text("print('not on an evidence path')\n")
    (tmp_path / "tests" / "test_run.py").write_text("import helper\n")
    (tmp_path / "var" / "followup" / "tooling_identity.py").write_text("# the runner itself\n")
    (tmp_path / "var" / "followup" / "rules.py").write_text("VERSION = 1\n")
    (tmp_path / "src" / "pipe" / "selfbundle.py").write_text("def source_tree():\n    return None\n")
    (tmp_path / "src" / "pipe" / "unrelated.py").write_text("VALUE = 1\n")
    (tmp_path / "var" / "data" / "input.json").write_text('{"n": 1}\n')
    return tmp_path


def configure(module, operations=None, classified=None, externals=None):
    module.OPERATIONS = operations if operations is not None else {
        "measure": {
            "entry_points": ["scripts/run.py"],
            "boundary": "one measurement run",
            "reads": ["var/data/input.json"],
            "collection_roots": ["tests"],
        }
    }
    module.CLASSIFIED_OUTSIDE = classified if classified is not None else {
        "scripts/authoring.py": "an authoring script that sits on no evidence path",
        "src/pipe/selfbundle.py": ("the digest calculator; this miniature tree does not model the "
                                   "operation that reaches it"),
    }
    module.PINNED_EXTERNALS = externals if externals is not None else {}
    module.RUNNER = "var/followup/tooling_identity.py"
    return module


def record_for(module, root: Path) -> dict:
    return module.identity(root)


# 1. manifest construction
def test_manifest_is_sorted_lines_of_hash_and_path(tmp_path):
    tree = real()
    files, text = tree.manifest(ROOT)
    assert list(files) == sorted(files)
    for line in text.splitlines():
        digest, path = line.split("  ", 1)
        assert digest == hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
        assert path == path.strip()
    assert text.endswith("\n")
    assert text.count("\n") == len(files)
    assert tree.digest_of(text) == hashlib.sha256(text.encode()).hexdigest()


# 2. path coverage
def test_manifest_covers_the_tooling_by_job(tmp_path):
    module = real()
    files, _ = module.manifest(ROOT)
    for path in ("scripts/m1_gates.py", "scripts/m1_battery_run.py", "tests/conftest.py",
                 "tests/test_tooling_identity.py", "var/followup/gates_merge.py",
                 "var/followup/chain.py", "src/pipe/selfbundle.py"):
        assert path in files, f"{path} decides a number and is not in the manifest"
    assert "src/pipe/artifact.py" not in files, "the measured source tree is not tooling"
    assert "fixtures/m1_checklist.json" not in files
    assert RUNNER not in files


# 3. deterministic digest
def test_digest_is_deterministic_across_processes(tmp_path):
    module = real()
    first = module.identity(ROOT)["digest"]
    second = module.identity(ROOT)["digest"]
    assert first == second
    out = subprocess.run(["python3", str(ROOT / RUNNER), "--print"], cwd=ROOT,
                         capture_output=True, text=True, check=True).stdout
    assert json.loads(out)["digest"] == first


# 4. missing-file refusal
def test_a_declared_file_that_is_gone_is_refused(tmp_path):
    tree = mini_tree(tmp_path)
    module = configure(runner())
    record = record_for(module, tree)
    assert record["digest"]
    (tree / "tests" / "test_run.py").unlink()
    # the digest is brought up to date with the tree as it is now, and the record still lists the
    # file that is gone, so only the per-file comparison can catch this: a digest alone would pass
    now = record_for(module, tree)
    record["digest"] = now["digest"]
    record["operations"] = now["operations"]
    assert "tests/test_run.py" in record["files"]
    assert "tests/test_run.py" not in now["files"]
    path = tmp_path / "record.json"
    path.write_text(json.dumps(record))
    assert module.check(path, tree) == 2


# 5. changed-file refusal
def test_a_changed_file_is_refused_against_the_old_record(tmp_path):
    tree = mini_tree(tmp_path)
    module = configure(runner())
    record = record_for(module, tree)
    path = tmp_path / "record.json"
    path.write_text(json.dumps(record))
    assert module.check(path, tree) == 0
    (tree / "scripts" / "schema.py").write_text("LIMIT = 4\n")
    # a digest that agrees with the changed tree would hide the change, so the record keeps the old
    # per-file hash and the digest is brought up to date: only the file comparison can catch this
    now = record_for(module, tree)
    stale = dict(record, digest=now["digest"], operations=now["operations"])
    path.write_text(json.dumps(stale))
    assert module.check(path, tree) == 2


# 6. self-exclusion
def test_the_runner_is_out_of_its_own_manifest(tmp_path):
    module = real()
    record = module.identity(ROOT)
    assert RUNNER not in record["files"]
    assert record["runner"] == RUNNER
    assert record["runner_sha256"] == sha256(ROOT / RUNNER)
    assert record["runner_excluded_because"]


# 7. a newly introduced deciding file cannot silently escape the manifest
def test_a_new_deciding_file_cannot_escape_the_manifest(tmp_path, capsys):
    tree = mini_tree(tmp_path)
    module = configure(runner())
    before = record_for(module, tree)
    # a new file the measurement collects is in the manifest and moves the digest at once
    (tree / "tests" / "test_new_decider.py").write_text("RULE = 1\n")
    after = record_for(module, tree)
    assert "tests/test_new_decider.py" in after["files"]
    assert after["digest"] != before["digest"]
    path = tmp_path / "record.json"
    path.write_text(json.dumps(before))
    assert module.check(path, tree) == 2
    # a new deciding file that no operation reaches is refused outright, not absorbed
    (tree / "scripts" / "silent.py").write_text("RULE = 2\n")
    try:
        module.identity(tree)
    except SystemExit:
        assert "scripts/silent.py" in capsys.readouterr().err
    else:
        raise AssertionError("a new deciding file that no operation reaches was not refused")


# 8. the runner's independently pinned identity
def test_the_runner_is_pinned_by_a_value_it_cannot_rewrite():
    assert sha256(ROOT / RUNNER) == RUNNER_SHA256
    at_commit = subprocess.run(["git", "-C", str(ROOT), "show", f"{RUNNER_COMMIT}:{RUNNER}"],
                               capture_output=True, text=True, check=True).stdout.encode()
    assert hashlib.sha256(at_commit).hexdigest() == RUNNER_SHA256
    pin = merger().RUNNER_PIN
    assert pin["path"] == RUNNER
    assert pin["sha256"] == RUNNER_SHA256
    assert pin["commit"] == RUNNER_COMMIT
    assert pin["definition"] == RUNNER_DEFINITION
    assert merger().check_runner_pin(ROOT) == 0
    # a modified runner is refused by the merger, and the runner's own manifest is untouched
    copy = ROOT / "var" / "followup" / "_pin_plant.py"
    copy.write_bytes((ROOT / RUNNER).read_bytes().replace(b"TOOLING_DEFINITION = ", b"TOOLING_DEFINITION= "))
    try:
        assert merger().check_runner_pin(ROOT, runner_path=copy) == 2
    finally:
        copy.unlink()


def test_exact_toy_tool_classification_does_not_cover_a_new_sibling(tmp_path, capsys):
    tree = mini_tree(tmp_path)
    module = configure(runner())
    literal = 'scripts/m3_pack_contract.py'
    sibling = 'scripts/m3_pack_contract_extra.py'
    real_classification = real().CLASSIFIED_OUTSIDE
    module.CLASSIFIED_OUTSIDE = {**module.CLASSIFIED_OUTSIDE, **real_classification}
    (tree / literal).write_text('LOCAL_TOOL = True\n')
    identity = module.identity(tree)
    assert literal in identity['files']
    assert literal in identity['classified_outside']
    (tree / sibling).write_text('LOCAL_TOOL = True\n')
    with pytest.raises(SystemExit, match='unclassified'):
        module.identity(tree)
    assert f'{sibling} is tooling by rule' in capsys.readouterr().err
