"""Named fault points, so a crash test can kill the process at a chosen step.

A test sets ``PIPE_KILL_AT`` to a point's name and starts a child process. At that point
the child writes a marker file, flushes it, and waits to be killed by its parent. The
crash is a real SIGKILL from outside the process, not an exit code the process chose to
return (M1 review D-06), and every point is a place where a resumed run has to end up
with a complete, duplicate-free result (D-31).
"""
from __future__ import annotations

import os
import time

KILL_POINT_ENV = "PIPE_KILL_AT"
KILL_MARKER_ENV = "PIPE_KILL_MARKER"


def fault_point(name: str) -> None:
    """Block at ``name`` when the environment asks for it; return immediately otherwise."""
    if os.environ.get(KILL_POINT_ENV) != name:
        return
    marker = os.environ.get(KILL_MARKER_ENV)
    if marker:
        with open(marker, "w", encoding="utf-8") as handle:
            handle.write(name)
            handle.flush()
            os.fsync(handle.fileno())
    while True:  # the parent kills us here
        time.sleep(0.05)
