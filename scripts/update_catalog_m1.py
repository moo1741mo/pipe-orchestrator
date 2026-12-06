"""Update fixtures/catalog.json: the M1 gate checklist and four more gate gaps."""
from __future__ import annotations

import json
from pathlib import Path

path = Path(__file__).resolve().parents[1] / "fixtures" / "catalog.json"
catalog = json.loads(path.read_text())

catalog["checklists"]["m1_gate"] = [
    {"id": f"M1-{index:02d}", "text": text}
    for index, text in enumerate(
        [
            "project directory with code, tests and README",
            "every gate run through the project's configured command",
            "migrations 0001 to 0003 apply up, down and up again",
            "state machine: both loops, every guard, illegal transitions refused",
            "invalidation is recursive and includes the producing stage",
            "bundle writer matches the goldens, checked by an independent 4.2 parser",
            "review verdict, approval and repair brief per 4.3 and 4.5",
            "state and invalidation line coverage at 90% or more, enforced by a gate",
            "automated mutation score over state, invalidation and runner",
            "SIGKILL resume matrix with no duplicate attempts or versions",
            "protected paths: one test per Appendix G.2 class",
            "seven original gate gaps and four review gaps recorded in the catalog",
            "source tree artifact and header commit recorded in the bundle",
            "M0 documents signed by the owner",
            "production model funding chosen",
        ],
        start=1,
    )
]

extra_gaps = [
    {"id": "GG-08", "name": "non-owner database role", "stage_key": "*",
     "rule": "triggers are bypassable by the table owner; the application must run as a role without "
             "TRIGGER or ownership, and a test must prove the invariant still holds there",
     "blocking": True, "status": "open", "target_milestone": "M2"},
    {"id": "GG-09", "name": "provider allow-list audit", "stage_key": "*",
     "rule": "every edit to provider.allowed_data_classes needs a freshness date and an audit event; a "
             "stale terms_checked_on blocks the provider",
     "blocking": True, "status": "open", "target_milestone": "M2"},
    {"id": "GG-10", "name": "resume kill-point matrix", "stage_key": "*",
     "rule": "crash at every named point in the run (attempt, artifacts, gates, review, bundle) and resume "
             "with no duplicate attempts, versions or gate results",
     "blocking": True, "status": "open", "target_milestone": "M1"},
    {"id": "GG-11", "name": "UTC-only rendering", "stage_key": "*",
     "rule": "bundles render every timestamp in UTC so a reviewer never compares two offsets",
     "blocking": True, "status": "open", "target_milestone": "M1"},
]
known = {gap["id"] for gap in catalog["gate_gaps"]}
for gap in extra_gaps:
    if gap["id"] not in known:
        catalog["gate_gaps"].append(gap)

path.write_text(json.dumps(catalog, indent=2) + "\n")
print("checklist items", len(catalog["checklists"]["m1_gate"]), "gaps", len(catalog["gate_gaps"]))
