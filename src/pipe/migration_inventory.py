"""The migration inventory, read from the migrations directory and from nothing else.

Why this module exists. The checklist's M1-03 line names the range of migrations that apply up,
down and up again, and the test that checks that line reads the migrations directory. Adding a
migration therefore made the line stale, which made the suite red, and the checklist writer refuses
a red run, so the writer could not be the thing that made the suite green. That cycle was broken
once by hand-editing the line. It is broken here by ordering instead: the inventory is read and the
expected pointer computed before anything runs, generation writes that value, and the test
validates the generated value against its own reading of the same directory.

The rules below are deterministic and each one is an error rather than a silent choice, because an
inventory that quietly drops or reorders a file would produce a pointer that is wrong in a way no
reader could see:

  R1  every file in migrations/ is a round file: four digits, an underscore, a lower-case name and
      .up.sql or .down.sql. A subdirectory, a stray file or a differently shaped name is refused,
      so nothing in the directory can be ignored without saying so.
  R2  the order is the integer value of the four-digit prefix. Directory order and name order are
      never consulted, so a reordered directory or a renamed round cannot move the pointer.
  R3  a round has at most one up file and at most one down file; a second one is refused.
  R4  a round number carries one name; two names for one number are refused.
  R5  every round has both directions; a round with only an up or only a down is refused.
  R6  the rounds are exactly 1 to N with no gap: the first is 1 and each is the previous plus one.
      A missing round is refused and named, so the inventory cannot be short without saying so.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

FILE_NAME = re.compile(r"^(?P<round>\d{4})_(?P<name>[a-z0-9_]+)\.(?P<direction>up|down)\.sql$")
DIRECTIONS = ("up", "down")


class InventoryError(Exception):
    """The migrations directory does not describe one unambiguous, ordered inventory."""


def read_inventory(root: Path) -> dict[str, Any]:
    """The rounds, in round order, with the pointer they define.

    Raises InventoryError, never returns a partial inventory, so a caller that wants a pointer
    either gets the whole authoritative answer or gets told why there is none.
    """
    directory = Path(root) / "migrations"
    if not directory.is_dir():
        raise InventoryError(f"there is no migrations directory at {directory}")
    rounds: dict[int, dict[str, Any]] = {}
    seen: dict[tuple[int, str], str] = {}
    for path in sorted(directory.iterdir()):
        if path.is_dir():
            raise InventoryError(
                f"{path.name} is a directory inside migrations; only round files belong there "
                "(R1)")
        match = FILE_NAME.match(path.name)
        if match is None:
            raise InventoryError(
                f"{path.name} is not a round file: a round file is four digits, an underscore, a "
                "lower-case name, and .up.sql or .down.sql (R1)")
        number = int(match.group("round"))
        direction = match.group("direction")
        already = seen.get((number, direction))
        if already is not None:
            raise InventoryError(
                f"round {match.group('round')} has two {direction} files: {already} and "
                f"{path.name} (R3)")
        seen[(number, direction)] = path.name
        entry = rounds.get(number)
        if entry is None:
            entry = {"round": match.group("round"), "name": match.group("name"),
                     "up": None, "down": None}
            rounds[number] = entry
        elif entry["name"] != match.group("name"):
            raise InventoryError(
                f"round {match.group('round')} carries two names: {entry['name']} and "
                f"{match.group('name')} (R4)")
        entry[direction] = path.name
    if not rounds:
        raise InventoryError(f"there are no round files in {directory} (R6)")
    numbers = sorted(rounds)
    expected = 1
    for number in numbers:
        if number != expected:
            raise InventoryError(
                f"the rounds are not 1 to N: round {expected:04d} is missing and the inventory "
                f"continues at {number:04d} (R6)")
        expected = number + 1
    for number in numbers:
        entry = rounds[number]
        for direction in DIRECTIONS:
            if entry[direction] is None:
                raise InventoryError(
                    f"round {entry['round']} has no {direction} file (R5)")
    ordered = [rounds[number] for number in numbers]
    first, last = ordered[0]["round"], ordered[-1]["round"]
    return {
        "rounds": ordered,
        "numbers": numbers,
        "first": first,
        "last": last,
        "pointer": f"migrations {first} to {last}",
    }


def pointer(root: Path) -> str:
    """The range of migrations this tree holds, as the checklist states it."""
    found: dict[str, Any] = read_inventory(root)
    return str(found["pointer"])
