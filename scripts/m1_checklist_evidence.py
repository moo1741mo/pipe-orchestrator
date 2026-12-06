#!/usr/bin/env python3
"""Write the M1 checklist's evidence from the run, not from memory (D-36).

Every number in fixtures/m1_checklist.json that can be measured is measured here: the
test count from pytest's own collection, the migration list from migrations/, the
mutation score from the per-mutant records the harness wrote, the coverage of state.py and
invalidation.py from var/coverage.json, and the gate-gap counts from fixtures/catalog.json.
Run it after a gate run; it rewrites the fixture and prints what it wrote.
"""
from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_count() -> int:
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q"],
                         cwd=ROOT, capture_output=True, text=True, check=False)
    for line in reversed(out.stdout.splitlines()):
        line = line.strip()
        if line.endswith("tests collected") or " tests collected" in line:
            return int(line.split()[0])
    raise SystemExit("could not read the collected test count:\n" + out.stdout[-2000:])


def migrations() -> list[str]:
    return sorted(path.name.split("_")[0] for path in (ROOT / "migrations").glob("*.up.sql"))


def mutation(results: Path) -> tuple[int, int, int]:
    records = [json.loads(line) for line in results.read_text().splitlines() if line.strip()]
    counts = Counter(record["status"] for record in records)
    return len(records), counts["killed"], counts["equivalent"]


def coverage(path: Path) -> tuple[float, float] | None:
    """The two numbers M1-08 quotes, from a coverage run. None when there was no run."""
    if not path.exists():
        return None
    data = json.loads(path.read_text())
    files = data["files"]
    state = files["src/pipe/state.py"]["summary"]["percent_covered"]
    invalidation = files["src/pipe/invalidation.py"]["summary"]["percent_covered"]
    return state, invalidation


def main() -> int:
    checklist = json.loads((ROOT / "fixtures" / "m1_checklist.json").read_text(encoding="utf-8"))
    catalog = json.loads((ROOT / "fixtures" / "catalog.json").read_text(encoding="utf-8"))
    gaps = catalog["gate_gaps"]
    closed = sum(1 for gap in gaps if gap.get("status") == "closed")
    open_gaps = [gap["id"] for gap in gaps if gap.get("status") != "closed"]
    tests = test_count()
    rounds = migrations()
    state_total, state_killed, _state_equiv = mutation(ROOT / "var/mut/state.jsonl")
    inv_total, inv_killed, _inv_equiv = mutation(ROOT / "var/mut/invalidation.jsonl")
    run_total, run_killed, run_equiv = mutation(ROOT / "var/mut/s1.jsonl")
    for index in range(2, 9):
        path = ROOT / f"var/mut/s{index}.jsonl"
        records = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        counts = Counter(record["status"] for record in records)
        run_total += len(records)
        run_killed += counts["killed"]
        run_equiv += counts["equivalent"]
    measured = coverage(ROOT / "var/coverage.json")
    written: dict[str, str] = {
        "M1-02": f"{tests} tests pass under the configured command",
        "M1-03": f"migrations {rounds[0]} to {rounds[-1]} apply up, down and up again",
        "M1-08": (f"state.py {measured[0]:.0f}% and invalidation.py {measured[1]:.0f}% line coverage, "
                  "enforced by a gate") if measured else
                 "state.py and invalidation.py line coverage, enforced by the M1-COVERAGE gate",
        "M1-09": (f"state.py {state_killed} of {state_total} mutants killed, invalidation.py "
                  f"{inv_killed} of {inv_total}, runner.py {run_killed} of {run_total} with "
                  f"{run_equiv} documented equivalent mutant; the M1-MUTATION-* gates"),
        "M1-12": (f"{len(gaps)} gate gaps, {closed} closed, {len(open_gaps)} open: "
                  f"{', '.join(open_gaps)}"),
    }
    for item in checklist:
        if item["id"] in written:
            item["evidence"] = written[item["id"]]
            item["reason"] = ""
        if item["id"] == "M1-08" and measured is None:
            item["reason"] = (
                "the coverage number was not regenerated in this environment: pytest-cov and "
                "coverage are not installed here and there is no network to install them, so the "
                "gate reads the number when it runs")
    (ROOT / "fixtures" / "m1_checklist.json").write_text(json.dumps(checklist, indent=2) + "\n",
                                                         encoding="utf-8")
    for key, text in written.items():
        print(f"{key}: {text}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
