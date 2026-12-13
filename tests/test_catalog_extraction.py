"""D-36: the catalog is what the plan text says, checked against the plan itself.

The catalog was extracted from the plan by a table-to-text converter that hard-wraps
cells mid-word, and the first extraction carried the wrapping into the fixture:
``probl em+json``, ``sta ging``, ``break s``, and two checklist items cut short
(C3-03 and C5-10). Those strings feed the gate rules and the prompts, so a test that
only counts rows would not have caught them.

This test does the two things the verdict asked for: it re-extracts the plan and
compares the result with the committed catalog, and it names the corruption and
truncation cases so a regression fails on the case rather than on a diff nobody reads.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "fixtures" / "catalog.json"


def _extractor():
    spec = importlib.util.spec_from_file_location(
        "extract_catalog_for_test", ROOT / "scripts" / "extract_catalog.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_catalog_is_what_the_plan_extracts_to():
    """Extraction and fixture are the same text, so the fixture cannot drift from the plan."""
    module = _extractor()
    lines = module.PLAN.read_text(encoding="utf-8").split("\n")
    extracted = {
        "gates": module.extract_gates(lines),
        "checklists": module.extract_checklists(lines),
        "known_mistakes": module.extract_known_mistakes(lines),
    }
    committed = json.loads(CATALOG.read_text(encoding="utf-8"))
    # A gate the repository has since implemented carries fields Appendix B cannot know: its command,
    # its parser, a higher version and the reason for it. Those are the only differences allowed, and
    # they are asserted rather than skipped, so a gate cannot gain a command without a version and a
    # reason beside it, or lose one silently.
    extractable = ("id", "stage_key", "name", "rule", "blocking", "blocking_raw")
    committed_by_id = {gate["id"]: gate for gate in committed["gates"]}
    for gate in extracted["gates"]:
        mine = committed_by_id[gate["id"]]
        assert {key: mine[key] for key in extractable} == {key: gate[key] for key in extractable}, (
            f"{gate['id']} differs from the plan outside the fields an implementation adds")
        implemented = "command" in mine
        assert implemented == (mine["version"] > gate["version"]), (
            f"{gate['id']}: a declared command and a version above the extraction must travel together")
        if implemented:
            assert mine.get("version_reason", "").strip(), f"{gate['id']}: no recorded reason for the version"
            assert mine.get("parser") == "json", f"{gate['id']}: an implemented gate names its parser"
            assert mine["command"][0].startswith("/usr/bin/"), f"{gate['id']}: command is not a preinstalled tool"
    assert len(committed["gates"]) == len(extracted["gates"])
    assert committed["known_mistakes"] == extracted["known_mistakes"], "known_mistakes differ from the plan"
    added_later = set(committed["checklists"]) - set(extracted["checklists"])
    assert added_later <= {"m1_gate"}, added_later
    for stage, items in extracted["checklists"].items():
        assert committed["checklists"][stage] == items, f"{stage} differs from the plan"
    assert [stage["key"] for stage in committed["stages"]] == [s[0] for s in module.STAGES]


def test_the_reported_extraction_corruptions_are_gone():
    """The three mid-word splits the verdict named, each with the whole word beside it."""
    text = CATALOG.read_text(encoding="utf-8")
    for broken, whole in (("probl em", "problem+json"),
                          ("sta ging", "staging"),
                          ("break s", "breaks")):
        assert broken not in text, f"{broken!r} is still in the catalog"
        assert whole in text, f"{whole!r} is missing from the catalog"


def test_the_two_truncated_checklist_items_are_whole():
    """C3-03 and C5-10 were cut short in the extraction; both now carry the full sentence."""
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    contract = " ".join(item["text"] for item in catalog["checklists"]["contract_schema"])
    frontend = " ".join(item["text"] for item in catalog["checklists"]["frontend"])
    assert "token or session" in contract, contract[-200:]
    assert "no console errors during e2e" in frontend, frontend[-200:]
