#!/usr/bin/env python3
"""Write fixtures/egress_allowlist.json from the registry, and refuse anything it cannot derive.

The allowlist is a fact about the registry, not a list somebody types: one entry per provider whose
recorded data classes include confidential, with the host read from the adapter that dials it. A
cleared provider this build cannot derive a host for is refused, because omitting it would publish
an allowlist that silently disagrees with the registry.

Run with the database the run uses: ``PIPE_DSN=... python scripts/build_egress_allowlist.py``.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pipe import db, egress  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="write nothing; exit non-zero if the committed file is not this "
                             "registry's allowlist")
    args = parser.parse_args()
    with db.connect() as conn:
        rendered = egress.render(conn)
        if args.check:
            committed = egress.load(ROOT)
            if committed.get("hosts") != rendered["hosts"] or \
                    committed.get("providers") != rendered["providers"]:
                print("REFUSED: the committed egress allowlist is not this registry's allowlist")
                print(f"  committed: {committed.get('hosts')}")
                print(f"  registry:  {rendered['hosts']}")
                return 1
            print(f"the committed egress allowlist is this registry's: {rendered['hosts']} "
                  f"sha256 {egress.sha256(ROOT)}")
            return 0
        egress.write(conn, ROOT)
        print(f"wrote {egress.allowlist_path(ROOT).relative_to(ROOT)}: {rendered['hosts']} "
              f"sha256 {egress.sha256(ROOT)}")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
