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
        if row.get("fixture") is False:
            # a real row says it is not a stand-in and names the record that made it real,
            # which is a stronger statement than a fixture note: it can be checked
            if not row.get("fixture_record"):
                found.append(f"{label} {name}: not a fixture, and names no record")
            continue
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
    assert any("names no record" in problem for problem in unmarked(rows, "packs")), (
        "a row that says it is not a fixture must name the record that made it real")
    rows = [dict(REGISTRY["packs"][0])]
    rows[0].pop("fixture", None)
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


def test_the_test_registry_is_derived_from_the_shipped_one() -> None:
    """The test copy is generated, not maintained.

    A hand-edited second registry drifts: the pins in it stop matching the shipped pins, and a
    test then measures a registry nobody ships. The copy is one function's output, and this fails
    the moment the file on disk stops being that output.
    """
    from conftest import local_registry

    from pipe import registry as registry_module

    production = json.loads((ROOT / "fixtures" / "registry.json").read_text(encoding="utf-8"))
    on_disk = json.loads(registry_module.DEFAULT_REGISTRY_PATH.read_text(encoding="utf-8"))
    assert local_registry(production) == on_disk, (
        "tests/fixtures/registry_local.json is not what local_registry(fixtures/registry.json) "
        "returns; regenerate it from the function rather than editing it")
    assert {row["id"] for row in on_disk["providers"] if row["status"] == "active"} == {
        "local-stub", "local-stub-critic", "local-escalation-author"}, \
        "the test copy has no active network provider, so a test database cannot hold a live pin"
    assert "groq" in {row["id"] for row in on_disk["providers"]}, \
        "the network provider stays in the copy, disabled, so a test can name it and find it off"


def test_every_real_model_row_resolves_through_the_activation_table() -> None:
    """A row that says it is not a fixture is only as good as the record it names.

    The allowlist carries the model rows each activation authorises, with the digest of the
    record that authorised them. A real row that names a record the table does not carry, or
    whose record no longer hashes to the recorded digest, is a claim nobody can check.
    """
    import hashlib

    allowlist = json.loads((ROOT / "fixtures" / "provider_activation.json").read_text(encoding="utf-8"))
    authorised: dict[str, dict] = {}
    for entry in allowlist["entries"]:
        for model in entry.get("models", []):
            authorised[model["id"]] = {**model, "provider": entry["provider"]}

    problems = []
    for row in REGISTRY["models"]:
        if row.get("fixture") is not False:
            continue
        record = authorised.get(row["id"])
        if record is None:
            problems.append(f"{row['id']}: not a fixture, and no activation entry authorises it")
            continue
        if record["provider"] != row["provider_id"]:
            problems.append(f"{row['id']}: the activation entry names provider "
                            f"{record['provider']!r} and the row says {row['provider_id']!r}")
        if record["record_path"] != row.get("fixture_record"):
            problems.append(f"{row['id']}: the activation entry names {record['record_path']!r} "
                            f"and the row names {row.get('fixture_record')!r}")
        digest = hashlib.sha256((ROOT / record["record_path"]).read_bytes()).hexdigest()
        if digest != record["record_sha256"]:
            problems.append(f"{row['id']}: {record['record_path']} hashes to {digest[:12]} and the "
                            f"activation entry records {record['record_sha256'][:12]}")
    assert problems == [], problems


def test_every_real_provider_row_resolves_through_the_activation_table() -> None:
    """The provider row's record is a different file from the model records, and it is checked too."""
    import hashlib

    allowlist = json.loads((ROOT / "fixtures" / "provider_activation.json").read_text(encoding="utf-8"))
    by_provider = {entry["provider"]: entry for entry in allowlist["entries"]}
    problems = []
    for row in REGISTRY["providers"]:
        if row.get("fixture") is not False:
            continue
        entry = by_provider.get(row["id"])
        if entry is None:
            problems.append(f"{row['id']}: not a fixture, and no activation entry names it")
            continue
        record = entry.get("provider_record")
        if not record:
            problems.append(f"{row['id']}: the activation entry carries no provider record")
            continue
        if record["record_path"] != row.get("fixture_record"):
            problems.append(f"{row['id']}: the entry names {record['record_path']!r} and the row "
                            f"names {row.get('fixture_record')!r}")
        digest = hashlib.sha256((ROOT / record["record_path"]).read_bytes()).hexdigest()
        if digest != record["record_sha256"]:
            problems.append(f"{row['id']}: {record['record_path']} hashes to {digest[:12]} and the "
                            f"entry records {record['record_sha256'][:12]}")
    assert problems == [], problems
