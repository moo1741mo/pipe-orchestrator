"""M2 step 6, R8-3: the persisted retry count survives process termination.

A fresh connection in the same process proves the count is in the database rather than in a
variable. It does not prove it survives a process dying between scheduling a retry and resuming.
So here a child process applies the failure, commits, and is SIGKILLed by the parent; the parent
then reads the state from its own connection.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from datetime import timedelta
from pathlib import Path

import pytest

from pipe import db, failures, projects

ROOT = Path(__file__).resolve().parents[1]

CHILD = '''
import os, sys, time
sys.path.insert(0, os.environ["PYTHONPATH"])
import psycopg
from psycopg.rows import dict_row
from pipe import db, failures, projects
from pipe.adapters.base import TransportError

dsn = os.environ["PIPE_TEST_DSN"]
marker = os.environ["PIPE_MARKER"]
with psycopg.connect(dsn, row_factory=dict_row, autocommit=True) as conn:
    db.configure(conn)
    stage = projects.stage_row(conn, os.environ["PIPE_PROJECT"], os.environ["PIPE_STAGE_KEY"])
    attempt = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (os.environ["PIPE_ATTEMPT"],))
    answer = failures.classify(TransportError("upstream 503", status=503))
    failures.apply(conn, stage=stage, attempt=attempt, answer=answer)
    with open(marker, "w", encoding="utf-8") as handle:
        handle.write("applied")
        handle.flush()
        os.fsync(handle.fileno())
    while True:  # the parent kills us here
        time.sleep(0.05)
'''


def test_the_retry_count_and_the_scheduled_time_survive_a_killed_process(conn, project, dsn,
                                                                        tmp_path) -> None:
    stage = projects.stage_row(conn, project["id"], "requirements")
    db.x(conn, "UPDATE stage SET state = 'authoring' WHERE id = %s", (stage["id"],))
    attempt_id = "00000000-0000-0000-0000-0000000000f9"
    db.x(conn, """
        INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id,
                             model_id, prompt_hash, input_bundle_hash, idempotency_key, status)
        VALUES (%s, %s, 1, 0, 'author', 'T1', 'local-stub', 'stub-author-v1', 'p', 'i', %s, 'parked')
        """, (attempt_id, stage["id"], attempt_id))

    script = tmp_path / "child.py"
    script.write_text(CHILD, encoding="utf-8")
    marker = tmp_path / "applied.marker"
    env = dict(os.environ)
    env.update({
        "PYTHONPATH": str(ROOT / "src"),
        "PIPE_TEST_DSN": dsn,
        "PIPE_MARKER": str(marker),
        "PIPE_PROJECT": project["id"],
        "PIPE_STAGE_KEY": "requirements",
        "PIPE_ATTEMPT": attempt_id,
    })
    child = subprocess.Popen([sys.executable, str(script)], cwd=ROOT, env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.time() + 60
        while not marker.exists() and time.time() < deadline:
            if child.poll() is not None:
                break
            time.sleep(0.05)
        assert marker.exists(), f"the child never applied the failure: {child.communicate()}"
    finally:
        child.kill()
        child.wait(timeout=30)

    assert child.returncode is not None and child.returncode != 0, "the child was killed, not exited"

    row = db.q1(conn, "SELECT * FROM attempt WHERE id = %s", (attempt_id,))
    assert row["retry_count"] == 1, "the count was written by a process that no longer exists"
    assert row["error_class"] == "provider_unavailable"
    after = projects.stage_row(conn, project["id"], "requirements")
    assert after["next_attempt_at"] is not None, "the scheduled time survived too"
    with pytest.raises(failures.RetryNotDue, match="not before"):
        failures.require_retry_ready(after, now=after["next_attempt_at"] - timedelta(seconds=1))
    failures.require_retry_ready(after, now=after["next_attempt_at"])
