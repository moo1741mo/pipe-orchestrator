#!/usr/bin/env python3
"""Gate-set diff against the catalog and against the previous bundle.

Gate gap from the round-3 verdict ("a gate-set diff against the previous approved
bundle"). Round 3's gate-count test compared the gates passed in with the gates
rendered, which is true by construction. This compares the rendered set with
``fixtures/m1_gate_set.json`` (what the battery must run) and with the previous
bundle's set, and refuses an addition, removal or version bump that is not written
down in ``fixtures/m1_gate_set_changes.json`` with a reason.

    python3 scripts/gate_set_diff.py [--dsn DSN]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import psycopg  # noqa: E402

from pipe import bundles, db, paths  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dsn", default=None)
    options = parser.parse_args()
    dsn = options.dsn or os.environ.get("PIPE_DSN")
    if not dsn:
        import pgserver

        dsn = pgserver.get_server("/tmp/pipe-gateset-pg").get_uri()

    with db.Database(dsn).autocommit() as conn:
        try:
            row = db.q1(
                conn,
                "SELECT b.id FROM bundle b JOIN stage s ON s.id = b.stage_id "
                "WHERE s.stage_key = 'm1_gate' ORDER BY b.created_at DESC LIMIT 1",
            )
        except psycopg.errors.UndefinedTable:
            row = None  # no migrations applied here yet, so no bundle either
        if row is None:
            # Before the bundle exists there is no rendered set to diff, so the check is
            # the one that still means something: the battery runs exactly the expected set.
            from importlib import util as importlib_util

            spec = importlib_util.spec_from_file_location("m1_gates", ROOT / "scripts" / "m1_gates.py")
            assert spec is not None and spec.loader is not None
            module = importlib_util.module_from_spec(spec)
            spec.loader.exec_module(module)
            battery = {gate["id"] for gate in module.gates_for(ROOT / "var" / "m1ev")}
            fixture = json.loads((paths.fixtures_dir() / "m1_gate_set.json").read_text(encoding="utf-8"))
            expected = {gate["id"] for gate in fixture["gates"]}
            print(f"no bundle yet: the battery runs {len(battery)} gates, the fixture expects {len(expected)}")
            missing, extra = sorted(expected - battery), sorted(battery - expected)
            if missing or extra:
                print(f"FAIL: missing {missing}, unexpected {extra}")
                return 1
            print("PASS: the battery runs exactly the expected gate set")
            return 0
        diff = bundles.gate_set_diff(conn, row["id"])

    documented = {"changes": []}
    path = paths.fixtures_dir() / "m1_gate_set_changes.json"
    if path.exists():
        documented = json.loads(path.read_text(encoding="utf-8"))
    documented_ids = {entry["id"] for entry in documented.get("changes", [])}

    print(f"rendered {diff['rendered_count']} gates, expected {diff['expected_count']}")
    print(f"missing {diff['missing'] or 'none'}")
    print(f"unexpected {diff['extra'] or 'none'}")
    print(f"version changed vs catalog {diff['version_changed'] or 'none'}")
    print(f"blocking changed vs catalog {diff['blocking_changed'] or 'none'}")
    print(f"previous set: {diff['previous']}")
    print(f"added {diff['added'] or 'none'}")
    print(f"removed {diff['removed'] or 'none'}")
    print(f"version bumped {diff['bumped'] or 'none'}")

    problems = list(diff["problems"])
    for gate_id in [*diff["added"], *diff["removed"], *diff["bumped"]]:
        if gate_id not in documented_ids:
            problems.append(f"{gate_id} changed since the previous bundle and is not recorded "
                            f"in fixtures/m1_gate_set_changes.json with a reason")
    if problems:
        print("FAIL:")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("PASS: the rendered set is the expected set, and every change since the previous "
          "bundle carries a recorded reason")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
