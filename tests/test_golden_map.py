"""D-18(c) and M0.5: every gate keeps the element of the golden project that proves it.

The map is ``fixtures/golden_gate_map.json``; the table it is copied from is in
``docs/00-m0-decisions/05-golden-project.md``. A gate that loses its element, or a map
that grows a gate the catalog does not define, fails here.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAP = ROOT / "fixtures" / "golden_gate_map.json"
DOC = ROOT / "docs" / "00-m0-decisions" / "05-golden-project.md"


def catalog_gate_ids() -> list[str]:
    catalog = json.loads((ROOT / "fixtures" / "catalog.json").read_text(encoding="utf-8"))
    return [gate["id"] for gate in catalog["gates"]]


def problems(map_rows: dict, gate_ids: list[str]) -> list[str]:
    found: list[str] = []
    for gate_id in gate_ids:
        row = map_rows.get(gate_id)
        if row is None:
            found.append(f"{gate_id}: no golden element")
            continue
        if not str(row.get("element", "")).strip():
            found.append(f"{gate_id}: the golden element is empty")
        if not str(row.get("name", "")).strip():
            found.append(f"{gate_id}: the gate has no name")
    for extra in sorted(set(map_rows) - set(gate_ids)):
        found.append(f"{extra}: the map names a gate the catalog does not define")
    return found


def doc_rows() -> dict[str, dict[str, str]]:
    rows: dict[str, dict[str, str]] = {}
    for line in DOC.read_text(encoding="utf-8").splitlines():
        if not re.match(r"^\| G\d-\d\d ", line):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        rows[cells[0]] = {"name": cells[1], "element": cells[2]}
    return rows


def test_every_catalog_gate_has_a_golden_element():
    rows = json.loads(MAP.read_text(encoding="utf-8"))["gates"]
    assert problems(rows, catalog_gate_ids()) == []


def test_the_map_and_the_document_agree():
    rows = json.loads(MAP.read_text(encoding="utf-8"))["gates"]
    assert rows == doc_rows(), "the fixture and the document's gate map table have drifted"


def test_a_gate_that_loses_its_element_is_reported():
    rows = json.loads(MAP.read_text(encoding="utf-8"))["gates"]
    broken = dict(rows)
    first = catalog_gate_ids()[0]
    broken[first] = {"name": "x", "element": "   "}
    del broken[catalog_gate_ids()[-1]]
    found = problems(broken, catalog_gate_ids())
    assert any(first in problem and "empty" in problem for problem in found), found
    assert any("no golden element" in problem for problem in found), found
