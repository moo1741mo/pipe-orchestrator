#!/usr/bin/env python3
"""Regenerate the golden bundle files used by tests/test_bundles_and_review.py.

Run this deliberately, then read the diff: a golden file changing means the bundle
format or the golden project's stub artifacts changed, and both are review-relevant.

    python3 scripts/update_goldens.py

It runs on the local pin slots, the same baseline the test suite seeds, because that is
what the golden files were made on: their bundle rows say provider=local-stub. Seeding the
shipped registry instead takes the live path, and the live path stops at DormantAdapter,
which is how this script came to need PIPE_ALLOW_LIVE_PROVIDER=1 to run at all. No flag is
needed and none is read.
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

from pipe import adapters, db, migrate, paperrun, projects, registry  # noqa: E402
from pipe.store import ArtifactStore  # noqa: E402

GOLDEN = ROOT / "tests" / "golden" / "bundles"
LOCAL_REGISTRY = ROOT / "tests" / "fixtures" / "registry_local.json"


def _refuse_live_pins(conn: psycopg.Connection) -> None:
    """Refuse to regenerate on a pin that names an implemented provider.

    The shipped registry pins every stage to the activated provider. A regeneration seeded
    from it does not reproduce the golden files, it takes the live path and stops at
    DormantAdapter. This refusal is here so the two cannot be confused silently again: the
    message says which pins, rather than leaving a transport error to explain it.
    """
    rows = db.q(conn, "SELECT p.stage_key, p.role, m.provider_id FROM stage_model_pin p "
                      "JOIN model_registry m ON m.id = p.primary_model_id")
    offenders = sorted({row["provider_id"] for row in rows if row["provider_id"] in adapters.IMPLEMENTED})
    if offenders:
        raise SystemExit(
            f"REFUSED: these pins name an implemented provider: {offenders}. A golden "
            "regeneration runs on the local slots (tests/fixtures/registry_local.json); a "
            "live pin here would mean the bundle was made by the live path, not by the stub "
            "path the goldens record.")


def regenerate(destination: Path) -> list[Path]:
    """Write the golden bundles for the paper run into ``destination``, and return them."""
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
            registry.seed(conn, registry_path=LOCAL_REGISTRY)
            _refuse_live_pins(conn)
            golden = projects.create_project(conn, name="golden-synthetic", data_class="synthetic",
                                             frontend_pack_id="frontend-react",
                                             backend_pack_id="backend-node")
            for brief_name, brief_text in paperrun.GOLDEN_BRIEFS.items():
                projects.register_brief(conn, ArtifactStore(Path(directory) / "store"), golden["id"],
                                        brief_name, brief_text, actor="golden")
            out = Path(directory) / "bundles"
            result = paperrun.run_paper(conn, ArtifactStore(Path(directory) / "store"),
                                        "golden-synthetic", outdir=str(out))
            if not result["completed"]:
                raise SystemExit(f"paper run did not complete: {result}")
        destination.mkdir(parents=True, exist_ok=True)
        for old in destination.glob("*.txt"):
            old.unlink()
        written = []
        for path in sorted(out.glob("*.bundle.txt")):
            shutil.copy(path, destination / path.name)
            written.append(destination / path.name)
        return written
    finally:
        server.cleanup()


def main() -> None:
    for path in regenerate(GOLDEN):
        print("golden:", path.name)


if __name__ == "__main__":
    main()
