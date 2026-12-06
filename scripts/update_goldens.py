#!/usr/bin/env python3
"""Regenerate the golden bundle files used by tests/test_bundles_and_review.py.

Run this deliberately, then read the diff: a golden file changing means the bundle
format or the golden project's stub artifacts changed, and both are review-relevant.

    python3 scripts/update_goldens.py
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from pipe import db, migrate, paperrun, projects, registry  # noqa: E402
from pipe.store import ArtifactStore  # noqa: E402

GOLDEN = ROOT / "tests" / "golden" / "bundles"


def main() -> None:
    import pgserver

    directory = tempfile.mkdtemp(prefix="pipe-golden-")
    server = pgserver.get_server(directory)
    uri = server.get_uri()
    try:
        with psycopg.connect(uri, autocommit=True) as conn:
            conn.execute("CREATE DATABASE golden")
        uri = uri.replace("/postgres?", "/golden?")
        with psycopg.connect(uri, row_factory=dict_row, autocommit=True) as conn:
            db.configure(conn)
            migrate.up(conn)
            registry.seed(conn)
            projects.create_project(conn, name="golden-synthetic", data_class="synthetic",
                                    frontend_pack_id="frontend-react", backend_pack_id="backend-node")
            out = Path(directory) / "bundles"
            result = paperrun.run_paper(conn, ArtifactStore(Path(directory) / "store"),
                                        "golden-synthetic", outdir=str(out))
            if not result["completed"]:
                raise SystemExit(f"paper run did not complete: {result}")
        GOLDEN.mkdir(parents=True, exist_ok=True)
        for old in GOLDEN.glob("*.txt"):
            old.unlink()
        for path in sorted(out.glob("*.bundle.txt")):
            shutil.copy(path, GOLDEN / path.name)
            print("golden:", path.name)
    finally:
        server.cleanup()


if __name__ == "__main__":
    main()
