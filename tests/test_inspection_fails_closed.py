"""The inspection's two defects, from ck66, held down by tests.

Defect A was a per-match label that did not come from the inventory: every finding in the first
version printed ``[tooling]``, including the production execution path and the one socket call,
because the label was a variable left over from the inventory loop rather than a lookup. The fix is
``class_of``, and the tests here pin all four answers it can give: production, test-only, tooling,
and unclassified, which fails closed.

Defect B was a composite that was printed rather than computed. The fix is ``boundary_clauses``: a
list of named clauses evaluated over the findings, conjoined into one predicate. The negative test
is the one that matters and the one ck66 asked for: plant a second production-reachable network
route in a copy of this tree and the composite must evaluate to false, naming the clause it broke.
A composite that cannot be made false by a violation is not a check.
"""
from __future__ import annotations

import ast
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "inspect_call_paths.py"


def _module():
    spec = importlib.util.spec_from_file_location("inspect_call_paths", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    # a dataclass resolves its own module through sys.modules, so register it before executing
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _run(root: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(root / "scripts" / "inspect_call_paths.py")],
                          capture_output=True, text=True, cwd=str(root))


# --- defect A: the label is a lookup in the inventory -----------------------

def test_class_of_answers_all_four_ways_from_the_inventory() -> None:
    module = _module()
    inventory = {"src/pipe/execution.py": "production",
                 "tests/test_m2_step10_provider_rows.py": "test-only",
                 "scripts/inspect_call_paths.py": "tooling"}
    assert module.class_of("src/pipe/execution.py", inventory) == "production"
    assert module.class_of("tests/test_m2_step10_provider_rows.py", inventory) == "test-only"
    assert module.class_of("scripts/inspect_call_paths.py", inventory) == "tooling"
    assert module.class_of("src/pipe/a_file_nobody_inventoried.py", inventory) == "unclassified"


def test_every_printed_match_takes_its_label_from_the_inventory() -> None:
    """The end-to-end check of defect A: no match may carry a label the inventory disagrees with."""
    result = _run(ROOT)
    assert result.returncode == 0, result.stdout[-2000:]
    lines = [line for line in result.stdout.splitlines() if line.startswith("   ")
             and line.rstrip().endswith(("]", ")"))]
    labelled = []
    for line in lines:
        body, _, label = line.rstrip().rpartition(" [")
        if ":" not in body:
            continue
        path = body.strip().split(":")[0]
        if not path.endswith(".py"):
            continue
        labelled.append((path, label.rstrip("]")))
    assert labelled, "the sections printed no classified match at all"
    inventory = {}
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0] in {"production", "test-only", "tooling"} \
                and len(parts[1]) == 64:
            inventory[parts[2]] = parts[0]
    assert len(inventory) > 500, f"the inventory printed only {len(inventory)} entries"
    wrong = [(path, label, inventory.get(path)) for path, label in labelled
             if inventory.get(path) != label]
    assert not wrong, f"matches labelled against the inventory: {wrong[:5]}"
    seen = {label for _path, label in labelled}
    assert {"production", "test-only", "tooling"} <= seen, (
        f"the output should show all three classes in the matches; it showed {sorted(seen)}")


# --- defect B: the composite is a predicate over the findings ---------------

def test_the_composite_holds_on_this_tree() -> None:
    result = _run(ROOT)
    assert result.returncode == 0, result.stdout[-2000:]
    assert "the composite: true" in result.stdout
    clauses = [line for line in result.stdout.splitlines() if line.startswith("  [ok] ")]
    assert len(clauses) >= 10, "the composite printed fewer clauses than it evaluates"


def test_a_second_production_network_route_makes_the_composite_false(tmp_path) -> None:
    """The negative test ck66 asked for, on a copy of this tree with one line planted."""
    clone = tmp_path / "planted"
    made = subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(ROOT), str(clone)],
                          capture_output=True, text=True)
    assert made.returncode == 0, made.stderr
    planted = clone / "src" / "pipe" / "db.py"
    planted.write_text(planted.read_text(encoding="utf-8")
                       + "\nimport urllib.request  # a second route to the network\n",
                       encoding="utf-8")
    result = _run(clone)
    assert result.returncode == 1, "the inspection passed a tree with a second network route"
    assert "the composite: false" in result.stdout
    assert "the network is imported by one production module only" in result.stdout
    failing = [line for line in result.stdout.splitlines()
               if line.startswith("  [FAIL] the network is imported")]
    assert failing, "the composite did not name the clause that broke"
    assert "src/pipe/db.py" in failing[0]


def test_a_second_transport_construction_makes_the_composite_false(tmp_path) -> None:
    """The same predicate, broken at the construction boundary rather than at the import."""
    clone = tmp_path / "planted-transport"
    made = subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(ROOT), str(clone)],
                          capture_output=True, text=True)
    assert made.returncode == 0, made.stderr
    planted = clone / "src" / "pipe" / "db.py"
    planted.write_text(planted.read_text(encoding="utf-8")
                       + "\n\ndef _second_route(activation=None, reservation=None):\n"
                         "    from .adapters.transport import LiveTransport\n"
                         "    return LiveTransport(activation=activation, reservation=reservation)\n",
                       encoding="utf-8")
    result = _run(clone)
    assert result.returncode == 1
    assert "the composite: false" in result.stdout
    assert "the transport is constructed on one production boundary only" in result.stdout


def test_an_uninventoried_file_fails_closed(tmp_path) -> None:
    """A finding in a file the inventory does not know is a failure, not a default label."""
    clone = tmp_path / "planted-untracked"
    made = subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(ROOT), str(clone)],
                          capture_output=True, text=True)
    assert made.returncode == 0, made.stderr
    (clone / "src" / "pipe" / "surprise.py").write_text(
        "from .adapters.transport import LiveTransport\n\n\n"
        "def make():\n    return LiveTransport()\n", encoding="utf-8")
    result = _run(clone)
    assert result.returncode == 1
    assert "untracked python" in result.stdout or "not in the inventory" in result.stdout


def test_a_second_construction_without_a_reservation_fails_the_authorization_clause(tmp_path) -> None:
    """The universal form, on the case that separates it from the existential one.

    The original authorized construction stays exactly as it is, and a second construction is added
    in the same production file without a reservation. The existential predicate this replaces
    would have passed, because one site still carried both arguments. The universal one must fail,
    must fail at the construction-authorization clause, and must name the site that failed.
    """
    clone = tmp_path / "planted-second-construction"
    made = subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(ROOT), str(clone)],
                          capture_output=True, text=True)
    assert made.returncode == 0, made.stderr
    planted = clone / "src" / "pipe" / "execution.py"
    original = planted.read_text(encoding="utf-8")
    # structural, not a match on formatted source: exactly one construction, and it carries both
    # keywords. The composite's own claim is asserted further down and by the inspection's output.
    constructions = [node for node in ast.walk(ast.parse(original))
                     if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                     and node.func.id == "LiveTransport"]
    assert len(constructions) == 1, (
        f"the production file constructs LiveTransport {len(constructions)} times, not once")
    keywords = {keyword.arg for keyword in constructions[0].keywords}
    assert {"activation", "reservation"} <= keywords, (
        f"the one production construction does not carry both keywords: {sorted(keywords)}")
    planted.write_text(original + '''

def _second_construction(activation=None):
    """A second production construction, without a reservation. The inspection must refuse it."""
    return LiveTransport(activation=activation)
''', encoding="utf-8")
    result = _run(clone)
    assert result.returncode == 1, "a second construction without a reservation passed"
    assert "the composite: false" in result.stdout
    clause_line = next((line for line in result.stdout.splitlines()
                        if line.startswith("  [FAIL] every production transport construction")), "")
    assert clause_line, "the composite did not fail at the construction-authorization clause"
    assert "_second_construction" in clause_line, (
        "the clause did not name the site that failed")
    failing = [line for line in result.stdout.splitlines() if line.startswith("  [FAIL] ")]
    assert len(failing) == 1, f"the composite failed somewhere else as well: {failing}"
    # the clause names the site that failed and only that site: the original construction carries
    # both keywords, so it cannot appear in the unauthorized list, and this asserts it did not.
    assert "in _authorized_call" not in clause_line, (
        "the clause named the original, authorized construction as failing")
    assert clause_line.count(" in ") == 1, (
        f"the clause named more than one site: {clause_line}")
    assert "the transport is constructed on one production boundary only" in result.stdout


def test_a_reservation_outside_the_execution_path_fails_the_quota_clause(tmp_path) -> None:
    """The exception allowance is by name, not by file, and this is the test that says so.

    The row builder in this tree constructs ``QuotaExhausted`` to hand the classifier the fault a
    provider would produce, and the composite holds with that exception named. A call to the
    module's reserving function from the same file is a different claim: it would put a reservation
    outside the execution path. The planted file keeps the exception construction and gains the
    reservation, so a clause that let the file through because of the first would pass here, and
    the clause must instead fail, name the file, and say the use was not an exception.
    """
    clone = tmp_path / "planted-reservation"
    made = subprocess.run(["git", "clone", "-q", "--no-hardlinks", str(ROOT), str(clone)],
                          capture_output=True, text=True)
    assert made.returncode == 0, made.stderr
    planted = clone / "src" / "pipe" / "m2rows.py"
    original = planted.read_text(encoding="utf-8")
    assert "QuotaExhausted" in original, (
        "the file no longer constructs the quota exception, so this test no longer plants the "
        "case it is about: an exception allowance that is mistaken for a file allowance")
    planted.write_text(original + '''

def _planted_reservation(conn, **kwargs):
    """A reservation outside the execution path, in a file the exception allowance covers."""
    from . import quota

    return quota.reserve(conn, **kwargs)
''', encoding="utf-8")
    result = _run(clone)
    assert result.returncode == 1, "a reservation outside the execution path passed"
    assert "the composite: false" in result.stdout
    clause_line = next((line for line in result.stdout.splitlines()
                        if line.startswith("  [FAIL] the execution path uses the quota module")), "")
    assert clause_line, "the composite did not fail at the quota clause"
    assert "src/pipe/m2rows.py" in clause_line, (
        f"the clause did not name the file that reserved: {clause_line}")
    reserving_part = clause_line.split("faults only:")[0]
    assert "src/pipe/m2rows.py" in reserving_part, (
        f"the reservation was listed as a fault input instead of a reservation: {clause_line}")
    assert "quota.reserve" not in clause_line, (
        "the clause printed the call it refused rather than the name it took from the module")
    # The script prints the same claim twice, as a composite clause and as a strict requirement, so
    # the assertion here is that every failure is that claim rather than that there is one line.
    failing = [line for line in result.stdout.splitlines() if line.startswith("  [FAIL] ")]
    assert failing, "the composite did not fail at all"
    unexpected = [line for line in failing if "quota module" not in line]
    assert not unexpected, f"the composite failed somewhere else as well: {unexpected}"


# --- the enumeration itself: it has to equal the files on disk ---------------

def test_the_enumeration_equals_the_test_files_on_disk() -> None:
    """TEST_FILES is a gate, so it is only as strong as its completeness.

    The inspection refuses a test file it meets that has no entry, and refuses an entry with no
    file. That guard only fires for a file it scans, so the set is pinned here against the disk:
    every .py under tests/ enumerated, every entry present, in both directions.
    """
    module = _module()
    on_disk = {path.relative_to(ROOT).as_posix() for path in (ROOT / "tests").rglob("*.py")}
    missing = sorted(on_disk - module.TEST_FILES)
    stale = sorted(entry for entry in module.TEST_FILES if not (ROOT / entry).is_file())
    assert not missing, f"test files on disk with no TEST_FILES entry: {missing}"
    assert not stale, f"TEST_FILES entries that are not on disk: {stale}"


@pytest.mark.parametrize(('old', 'new'), [
    ("path='/usr/bin:/bin'", "path='/tmp:/usr/bin:/bin'"),
    ("'--unshare-all'", "'--unshare-user'"),
    ('    launcher = require_launcher()', '    subprocess.Popen(argv)\n    launcher = require_launcher()'),
])
def test_sandbox_launch_boundary_refuses_changed_argv_or_second_spawn(old, new):
    module = _module()
    path = 'src/pipe/gate_sandbox.py'
    source = (ROOT / path).read_text(encoding='utf-8')
    assert module.sandbox_worker_shape({path: source})[0]
    assert old in source
    mutated = source.replace(old, new, 1)
    assert not module.sandbox_worker_shape({path: mutated})[0]
