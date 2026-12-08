"""The migration inventory is the authoritative input, and the ordering that uses it protects itself.

This file belongs to the ordering correction. The checklist's tree-derived lines (M1-03 for the
migration range, M1-12 for the gate gaps) are pure functions of files in this tree, so they are
generated from the tree before the suite that validates them runs. That removes the cycle the step
9 leg broke once by hand: a stale pointer made the checklist test red, the writer refuses a red
run, so the writer could not be what made the suite green.

Two halves are held here. The inventory module refuses anything ambiguous, with a named reason for
each rule. The writer's inventory stage generates from that inventory alone, works with no run at
all, works while the committed checklist is stale, refuses to write anything from an ambiguous
directory, and generates the same bytes a second time.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pipe import migration_inventory as inventory  # noqa: E402


def _load_writer():
    spec = importlib.util.spec_from_file_location(
        "m1_checklist_evidence", ROOT / "scripts" / "m1_checklist_evidence.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


writer = _load_writer()

CHECKLIST = [
    {"id": "M1-01", "text": "project directory", "status": "done", "evidence": "dir", "reason": ""},
    {"id": "M1-03", "text": "migrations apply up, down and up again", "status": "done",
     "evidence": "migrations 0001 to 0001 apply up, down and up again", "reason": ""},
    {"id": "M1-12", "text": "gate gaps recorded", "status": "done",
     "evidence": "2 gate gaps, 0 closed, 2 open: GG-01, GG-09", "reason": ""},
]


def rounds(tmp_path: Path, *specs: tuple[str, str], extra: list[str] | None = None) -> Path:
    """A migrations directory holding these rounds, one up and one down file each."""
    directory = tmp_path / "migrations"
    directory.mkdir()
    for round_id, name in specs:
        for direction in ("up", "down"):
            (directory / f"{round_id}_{name}.{direction}.sql").write_text("-- noop\n", encoding="utf-8")
    for name in extra or []:
        (directory / name).write_text("-- noop\n", encoding="utf-8")
    return directory


def fake_tree(tmp_path: Path, *specs: tuple[str, str], checklist: list[dict] | None = None,
              gaps: list[dict] | None = None) -> Path:
    """A tree with migrations, a checklist and a catalog, and no var/runs at all."""
    rounds(tmp_path, *specs)
    (tmp_path / "fixtures").mkdir()
    (tmp_path / "fixtures" / "m1_checklist.json").write_text(
        json.dumps(checklist if checklist is not None else CHECKLIST, indent=2) + "\n",
        encoding="utf-8")
    (tmp_path / "fixtures" / "catalog.json").write_text(
        json.dumps({"gate_gaps": gaps if gaps is not None else [{"id": "GG-01"}]}) + "\n",
        encoding="utf-8")
    return tmp_path


# --- the inventory is the authoritative input -------------------------------------------------

def test_the_real_tree_has_one_ordered_inventory():
    found = inventory.read_inventory(ROOT)
    assert found["first"] == "0001"
    assert found["numbers"] == list(range(1, len(found["numbers"]) + 1))
    assert found["pointer"] == f"migrations {found['first']} to {found['last']}"
    assert all(round_["up"] and round_["down"] for round_ in found["rounds"])


def test_directory_order_does_not_decide_the_pointer(tmp_path):
    # written newest first, and with names that would sort the other way alphabetically
    directory = rounds(tmp_path, ("0003", "zzz"), ("0002", "mmm"), ("0001", "aaa"))
    assert [path.name for path in directory.iterdir()] != sorted(
        path.name for path in directory.iterdir())
    found = inventory.read_inventory(tmp_path)
    assert found["numbers"] == [1, 2, 3]
    assert found["pointer"] == "migrations 0001 to 0003"
    assert [round_["name"] for round_ in found["rounds"]] == ["aaa", "mmm", "zzz"]


def test_a_missing_round_is_refused_and_named(tmp_path):
    rounds(tmp_path, ("0001", "init"), ("0003", "later"))
    with pytest.raises(inventory.InventoryError) as refusal:
        inventory.read_inventory(tmp_path)
    assert "0002 is missing" in str(refusal.value)
    assert "0003" in str(refusal.value)


def test_a_duplicated_round_is_refused(tmp_path):
    rounds(tmp_path, ("0001", "init"), ("0002", "second"), extra=["0002_zzz.up.sql"])
    with pytest.raises(inventory.InventoryError) as refusal:
        inventory.read_inventory(tmp_path)
    assert "two up files" in str(refusal.value)
    assert "0002_zzz.up.sql" in str(refusal.value)


def test_a_round_with_two_names_is_refused(tmp_path):
    directory = rounds(tmp_path, ("0001", "init"))
    (directory / "0002_second.up.sql").write_text("-- noop\n", encoding="utf-8")
    (directory / "0002_other.down.sql").write_text("-- noop\n", encoding="utf-8")
    with pytest.raises(inventory.InventoryError) as refusal:
        inventory.read_inventory(tmp_path)
    assert "two names" in str(refusal.value)
    assert "other" in str(refusal.value) and "second" in str(refusal.value)


def test_a_round_with_one_direction_is_refused(tmp_path):
    directory = rounds(tmp_path, ("0001", "init"), ("0002", "second"))
    (directory / "0002_second.down.sql").unlink()
    with pytest.raises(inventory.InventoryError) as refusal:
        inventory.read_inventory(tmp_path)
    assert "no down file" in str(refusal.value)


def test_a_stray_file_is_refused(tmp_path):
    rounds(tmp_path, ("0001", "init"), extra=["notes.txt"])
    with pytest.raises(inventory.InventoryError) as refusal:
        inventory.read_inventory(tmp_path)
    assert "notes.txt is not a round file" in str(refusal.value)


def test_a_name_without_four_digits_is_refused(tmp_path):
    rounds(tmp_path, ("0001", "init"), extra=["15_late.up.sql"])
    with pytest.raises(inventory.InventoryError) as refusal:
        inventory.read_inventory(tmp_path)
    assert "15_late.up.sql is not a round file" in str(refusal.value)


def test_a_subdirectory_is_refused(tmp_path):
    directory = rounds(tmp_path, ("0001", "init"))
    (directory / "archive").mkdir()
    with pytest.raises(inventory.InventoryError) as refusal:
        inventory.read_inventory(tmp_path)
    assert "is a directory inside migrations" in str(refusal.value)


def test_an_empty_inventory_is_refused(tmp_path):
    (tmp_path / "migrations").mkdir()
    with pytest.raises(inventory.InventoryError) as refusal:
        inventory.read_inventory(tmp_path)
    assert "no round files" in str(refusal.value)


def test_no_migrations_directory_is_refused(tmp_path):
    with pytest.raises(inventory.InventoryError) as refusal:
        inventory.read_inventory(tmp_path)
    assert "no migrations directory" in str(refusal.value)


# --- generation from the inventory, with no run and with a stale checklist ---------------------

def test_the_tree_derived_lines_are_generated_from_the_inventory(tmp_path):
    fake_tree(tmp_path, ("0001", "init"), ("0002", "second"),
              gaps=[{"id": "GG-01", "status": "closed"}, {"id": "GG-02"}])
    written = writer.expected_tree_lines(tmp_path, [{"id": "GG-01", "status": "closed"},
                                                   {"id": "GG-02"}])
    assert written["M1-03"] == "migrations 0001 to 0002 apply up, down and up again"
    assert written["M1-12"] == "2 gate gaps, 1 closed, 1 open: GG-02"


def test_a_stale_pointer_is_named_before_anything_runs(tmp_path):
    fake_tree(tmp_path, ("0001", "init"), ("0002", "second"))
    expected = writer.expected_tree_lines(tmp_path, [{"id": "GG-01"}])
    committed = {item["id"]: item["evidence"] for item in CHECKLIST}
    stale = writer.stale_lines(committed, expected)
    assert list(stale) == ["M1-03", "M1-12"]
    assert stale["M1-03"] == ("migrations 0001 to 0001 apply up, down and up again",
                              "migrations 0001 to 0002 apply up, down and up again")


def test_generation_rewrites_the_stale_line_with_no_run_on_disk(tmp_path, monkeypatch, capsys):
    tree = fake_tree(tmp_path, ("0001", "init"), ("0002", "second"))
    assert not (tree / "var").exists()
    monkeypatch.setattr(writer, "ROOT", tree)
    monkeypatch.setattr(sys, "argv", ["m1_checklist_evidence.py", "--inventory"])
    assert writer.main() == 0
    written = json.loads((tree / "fixtures" / "m1_checklist.json").read_text(encoding="utf-8"))
    assert written[1]["evidence"] == "migrations 0001 to 0002 apply up, down and up again"
    assert written[2]["evidence"] == "1 gate gaps, 0 closed, 1 open: GG-01"
    # the rest of the file is not touched by the inventory stage
    assert written[0] == CHECKLIST[0]
    assert "no run was read and none was needed" in capsys.readouterr().out


def test_a_second_generation_is_byte_identical(tmp_path, monkeypatch):
    tree = fake_tree(tmp_path, ("0001", "init"), ("0002", "second"))
    monkeypatch.setattr(writer, "ROOT", tree)
    monkeypatch.setattr(sys, "argv", ["m1_checklist_evidence.py", "--inventory"])
    assert writer.main() == 0
    first = (tree / "fixtures" / "m1_checklist.json").read_bytes()
    assert writer.main() == 0
    assert (tree / "fixtures" / "m1_checklist.json").read_bytes() == first


def test_the_inventory_check_detects_a_deliberately_wrong_pointer(tmp_path, monkeypatch, capsys):
    tree = fake_tree(tmp_path, ("0001", "init"), ("0002", "second"))
    monkeypatch.setattr(writer, "ROOT", tree)
    monkeypatch.setattr(sys, "argv", ["m1_checklist_evidence.py", "--check-inventory"])
    assert writer.main() == 1
    assert "MISMATCH M1-03" in capsys.readouterr().err
    # and it passes once the file is generated from the inventory
    monkeypatch.setattr(sys, "argv", ["m1_checklist_evidence.py", "--inventory"])
    assert writer.main() == 0
    monkeypatch.setattr(sys, "argv", ["m1_checklist_evidence.py", "--check-inventory"])
    assert writer.main() == 0
    assert "OK: the committed checklist's tree-derived lines match this tree" in capsys.readouterr().out


def test_an_ambiguous_inventory_writes_nothing(tmp_path, monkeypatch, capsys):
    tree = fake_tree(tmp_path, ("0001", "init"), ("0003", "later"))
    before = (tree / "fixtures" / "m1_checklist.json").read_bytes()
    monkeypatch.setattr(writer, "ROOT", tree)
    monkeypatch.setattr(sys, "argv", ["m1_checklist_evidence.py", "--inventory"])
    assert writer.main() == 2
    assert "0002 is missing" in capsys.readouterr().err
    assert (tree / "fixtures" / "m1_checklist.json").read_bytes() == before


def test_the_two_readings_of_the_inventory_must_agree(tmp_path):
    """The pointer is computed twice, by the module's rules and by a plain listing."""
    fake_tree(tmp_path, ("0001", "init"), ("0002", "second"), ("0003", "third"))
    assert writer.expected_pointer(tmp_path) == "migrations 0001 to 0003"


def test_the_two_readings_disagreeing_is_a_refusal(tmp_path, monkeypatch):
    fake_tree(tmp_path, ("0001", "init"), ("0002", "second"))
    monkeypatch.setattr(writer, "read_inventory",
                        lambda root: {"pointer": "migrations 0001 to 0001"})
    with pytest.raises(writer.RunRefused) as refusal:
        writer.expected_pointer(tmp_path)
    assert "two readings" in str(refusal.value)
    assert "migrations 0001 to 0001" in str(refusal.value)
    assert "migrations 0001 to 0002" in str(refusal.value)


def test_the_battery_refuses_before_measuring_when_the_tree_derived_lines_are_stale(
        tmp_path, monkeypatch, capsys):
    """The ordering rule at the point where it matters: no red run is ever produced.

    The battery asks the inventory check first. If the committed lines are stale it refuses and
    creates no run directory, so the writer never has to refuse a red run and no admitted red run
    is needed to get the checklist back in step.
    """
    tree = fake_tree(tmp_path, ("0001", "init"), ("0002", "second"))
    spec = importlib.util.spec_from_file_location(
        "m1_battery_run", ROOT / "scripts" / "m1_battery_run.py")
    battery = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(battery)
    monkeypatch.setattr(battery, "ROOT", tree)
    monkeypatch.setattr(battery, "source_tree", lambda root: {
        "tree_sha256": "a" * 64, "definition": "v2-workflows", "commit": "b" * 40,
        "commit_kind": "test", "working_tree_clean": True})
    monkeypatch.setattr(sys, "argv", ["m1_battery_run.py", "--label", "refused"])

    def refuse(argv, **kwargs):
        assert argv[1].endswith("m1_checklist_evidence.py") and argv[2] == "--check-inventory", argv
        return type("Done", (), {"returncode": 1, "stdout": "", "stderr": "MISMATCH M1-03"})()

    monkeypatch.setattr(battery.subprocess, "run", refuse)
    assert battery.main() == 2
    assert not (tree / "var" / "runs").exists(), "a refused battery must not leave a run behind"
    printed = capsys.readouterr().out
    assert "REFUSED" in printed and "--inventory" in printed
