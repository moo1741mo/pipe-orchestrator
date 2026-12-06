"""D-25: fixture rows are marked as fixtures, and every threshold says where it came from.

Round 3 shipped a registry whose thresholds were weaker than the plan with no recorded
reason, whose cert_run_id named a run that never happened, and whose two extra packs had
a different shape from the rest. This is the fixture lint the verdict asked for.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = json.loads((ROOT / "fixtures" / "registry.json").read_text(encoding="utf-8"))


def unmarked(rows: list[dict], label: str) -> list[str]:
    found = []
    for index, row in enumerate(rows):
        name = row.get("id")
        if not name:
            name = (f"{row['frontend']}+{row['backend']}" if row.get("frontend")
                    else f"{label}[{index}]")
        if not row.get("fixture"):
            found.append(f"{label} {name}: no fixture marker")
        note = row.get("fixture_note") or row.get("cert_run_id_note")
        if not str(note or "").strip():
            found.append(f"{label} {name}: no note saying what the fixture stands in for")
    return found


def test_every_fixture_row_is_marked():
    problems = []
    for label in ("packs", "providers", "models", "pairs"):
        problems += unmarked(REGISTRY[label], label)
    assert problems == [], problems


def test_the_lint_catches_an_unmarked_row():
    rows = [dict(REGISTRY["packs"][0], fixture=False)]
    assert any("no fixture marker" in problem for problem in unmarked(rows, "packs"))


def test_every_threshold_records_its_source():
    missing = [gate for gate, row in REGISTRY["gate_thresholds"].items()
               if not str(row.get("source") or "").strip()]
    assert missing == [], missing


def test_the_thresholds_are_the_plans_numbers():
    thresholds = REGISTRY["gate_thresholds"]
    assert (thresholds["G4-04"]["line_min"], thresholds["G4-04"]["branch_min"],
            thresholds["G4-04"]["critical_paths_min"]) == (80, 70, 90)
    assert (thresholds["G4-05"]["min_score"], thresholds["G4-05"]["critical_paths_min"]) == (70, 80)
    assert (thresholds["G7-10"]["min_score"], thresholds["G7-10"]["critical_paths_min"]) == (70, 80)
    assert thresholds["G4-14"]["p95_ms"] == 300, "the golden NFR is 300 ms, not 400"


REQUIRED_PACK_KEYS = {"id", "kind", "name", "version", "status", "manifest", "fixture", "fixture_note"}


def test_every_pack_has_the_same_required_shape():
    """Annotations such as ``certified_at_note`` may differ; the required fields may not."""
    for pack in REGISTRY["packs"]:
        missing = REQUIRED_PACK_KEYS - set(pack)
        assert missing == set(), f"pack {pack.get('id')} is missing {sorted(missing)}"
        assert isinstance(pack["manifest"], dict) and pack["manifest"], pack["id"]
