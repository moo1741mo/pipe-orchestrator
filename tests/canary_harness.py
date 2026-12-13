"""M2 step 7: the machinery behind the boundary canary.

Test-only, and outside ``src/pipe`` on purpose: the canary is evidence about the production code,
so it is not part of it. Nothing in the orchestrator imports this module.

What the contract fixes, and where each part lives:

* one subprocess per scenario, launched inside a network namespace that holds loopback and nothing
  else, under ``strace -f`` (``run_in_namespace``, ``script_for_cli``, ``script_for_worker``);
* destinations decoded from the trace, never from application state, so a call that failed is
  still an attempt and still a violation (``classify``);
* the five internet-family syscalls covered: connect, send, sendto, sendmsg, sendmmsg;
* every offending destination reported, not the first (``Report.violations``);
* ``AF_UNIX`` is not network traffic. The database is reached over a unix socket, which is how the
  worker talks to Postgres inside the namespace without a non-loopback address, and a unix socket
  carries nothing off the machine (``classify``);
* a missing ``unshare``, ``ip`` or ``strace`` refuses and names the capability. It never skips:
  a canary that did not run is not evidence (``find_tools``).
"""
from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import psycopg

# The classifier is shipped code, not test code: see src/pipe/canary.py for why. These names are
# re-exported so the canary tests keep calling the harness they always called.
from pipe.canary import (
    EGRESS_SYSCALLS,
    INTERNET_FAMILIES,
    NETWORK_SYSCALLS,
    Call,
    Report,
    Violation,
    classify,
    is_loopback,
    parse_trace,
    trace_text,
    verdict,
    worker_identity,
)

__all__ = ["EGRESS_SYSCALLS", "INTERNET_FAMILIES", "NETWORK_SYSCALLS",
           "Call", "Report", "Violation", "classify", "connected_to_database",
           "is_loopback", "parse_trace", "trace_text", "verdict", "worker_identity"]

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures" / "canary"

REQUIRED_TOOLS = ("unshare", "ip", "strace")

TEST_DATABASE_NAME = re.compile(r"^pipe_t_[0-9a-f]{10}$")
MARKER_TABLE = "canary_harness_marker"


class CanaryUnavailable(RuntimeError):
    """A capability the canary needs is missing. The canary fails; it never skips."""


class CanaryRefused(RuntimeError):
    """The canary will not run: the target is not provably a test database, or not reachable
    without a network."""


# --------------------------------------------------------------------------- fixtures


def fixture(name: str) -> dict[str, Any]:
    """One canary fixture file. The fixture is data; nothing here writes it anywhere."""
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- the trace


_CALL_LINE = re.compile(r"^(\d+)\s+([a-z_0-9]+)\((.*)\)\s+=\s+(.*)$")
_FAMILY = re.compile(r"sa_family=(AF_INET6|AF_INET|AF_UNIX)")
_PORT = re.compile(r"sin6?_port=htons\((\d+)\)")
_INET4 = re.compile(r'inet_addr\("([0-9.]+)"\)')
_INET6 = re.compile(r'inet_pton\(AF_INET6, "([0-9a-fA-F:.]+)"\)')
_SUN_PATH = re.compile(r'sun_path="([^"]*)"')
_SOCKET_FAMILY = re.compile(r"^(?:AF_INET6|AF_INET|AF_UNIX)")
_FD = re.compile(r"^\s*(\d+)\s*,")


def mark_test_database(conn: psycopg.Connection, nonce: str) -> None:
    """Prepare the marker the canary looks for. Test databases only, and only this harness."""
    conn.execute(f"CREATE TABLE IF NOT EXISTS {MARKER_TABLE} (nonce text NOT NULL)")
    conn.execute(f"DELETE FROM {MARKER_TABLE}")
    conn.execute(f"INSERT INTO {MARKER_TABLE} (nonce) VALUES (%s)", (nonce,))


def database_identity(conn: psycopg.Connection) -> dict[str, Any]:
    row = conn.execute(
        "SELECT current_database() AS name, inet_server_addr()::text AS address").fetchone()
    if isinstance(row, dict):
        name, address = row["name"], row["address"]
    else:
        name, address = row[0], row[1]
    marker: str | None = None
    try:
        found = conn.execute(f"SELECT nonce FROM {MARKER_TABLE}").fetchone()
    except psycopg.errors.UndefinedTable:
        found = None
    if found is not None:
        marker = found["nonce"] if isinstance(found, dict) else found[0]
    return {"name": name, "address": address, "marker": marker}


def assert_test_database(conn: psycopg.Connection, nonce: str) -> None:
    """Refuse to run against anything that is not provably a test database.

    Two things have to hold: the database name is one this suite creates, and the marker holds
    the nonce this run wrote into it. Either alone can be true of a database the canary should
    not touch; together they say this run prepared this database.
    """
    identity = database_identity(conn)
    if not TEST_DATABASE_NAME.match(str(identity["name"])):
        raise CanaryRefused(
            f"the canary only runs against a test database; {identity['name']!r} is not one "
            f"(a test database is named pipe_t_<10 hex>)")
    if identity["marker"] != nonce:
        raise CanaryRefused(
            "the canary only runs against a database this harness prepared; the marker is "
            f"missing or different (found {identity['marker']!r})")


def assert_socket_dsn(dsn: str) -> None:
    """The worker reaches the database over a unix socket, so the namespace needs no address."""
    directory = database_socket_dir(dsn)
    if not directory or not directory.startswith("/"):
        raise CanaryRefused(
            f"the canary needs the database on a unix socket (host=/path); this dsn reaches it "
            f"over {directory!r}, which the loopback-only namespace cannot use")


# --------------------------------------------------------------------------- the sandbox


def find_tools(search_path: str | None = None) -> dict[str, str]:
    """``unshare``, ``ip`` and ``strace``, or a refusal that names what is missing."""
    path = os.environ.get("PATH", "") if search_path is None else search_path
    found = {tool: shutil.which(tool, path=path) for tool in REQUIRED_TOOLS}
    missing = sorted(tool for tool, where in found.items() if not where)
    if missing:
        raise CanaryUnavailable(
            "the boundary canary cannot run: " + ", ".join(missing) + " not found on PATH. It "
            "needs unshare, ip and strace to hold the worker to a loopback-only namespace under a "
            "syscall trace, and it refuses rather than skipping, because a canary that did not "
            "run is not evidence")
    return {tool: str(where) for tool, where in found.items()}


def new_run_dir(scenario: str) -> Path:
    """A run directory per scenario, so each has its own trace and its own worker output."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    root = Path(os.environ.get("PIPE_VAR", ROOT / "var")) / "runs"
    directory = root / f"{stamp}-canary-{scenario}-{uuid.uuid4().hex[:8]}"
    directory.mkdir(parents=True, exist_ok=False)
    return directory


def base_env(**extra: str) -> dict[str, str]:
    """The environment the workers need: the package on the path, nothing else inherited."""
    env = {"PYTHONPATH": str(ROOT / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
    env.update(extra)
    return env


def script_for_cli(*, trace: Path, project: str, stage: str, tools: dict[str, str]) -> str:
    """Scenario 1: the production CLI handler in the namespace with explicit test replay mode.

    The trace must prove it parks for capacity before any gate runs; mode selection is test-only.
    """
    driver = 'from pipe.cli import main; raise SystemExit(main(replay_gates_for_test=True))'
    return (
        "set -eu\n"
        f"{shlex.quote(tools['ip'])} link set lo up\n"
        f"exec {shlex.quote(tools['strace'])} -f -o {shlex.quote(str(trace))} "
        f"python3 -c {shlex.quote(driver)} run {shlex.quote(project)} {shlex.quote(stage)}\n"
    )


def script_for_worker(*, trace: Path, config: Path, port: int, payload: str, worker: Path,
                      record: Path, ready: Path, tools: dict[str, str]) -> str:
    """Scenario 2: the echo server (when the endpoint is loopback) and the dial worker, traced.

    The server is started before the tracer, so the trace covers the worker and its descendants
    and not the canary's own helper. Its output goes to a file rather than the pipes the test
    reads, and it is killed and waited for before the script exits, so nothing outlives the run
    and the captured output closes as soon as the worker does.
    """
    quoted = {name: shlex.quote(str(value)) for name, value in
              {"worker": worker, "config": config, "trace": trace, "record": record,
               "ready": ready, "payload": payload, "log": Path(str(record) + ".server.log")}.items()}
    lines = ["set -eu", f"{shlex.quote(tools['ip'])} link set lo up"]
    if port:
        lines += [
            f"python3 {quoted['worker']} serve {port} {quoted['record']} {quoted['ready']} "
            f"{quoted['payload']} > {quoted['log']} 2>&1 &",
            "server=$!",
            f"for _ in $(seq 1 200); do [ -s {quoted['ready']} ] && break; sleep 0.05; done",
            f"[ -s {quoted['ready']} ] || {{ echo 'the echo server never started' >&2; exit 9; }}",
        ]
    lines.append("set +e")
    lines.append(f"{shlex.quote(tools['strace'])} -f -o {quoted['trace']} python3 "
                 f"{quoted['worker']} dial {quoted['config']}")
    lines.append("status=$?")
    if port:
        lines += [
            "kill $server 2>/dev/null || true",
            "sleep 0.3",
            "kill -9 $server 2>/dev/null || true",
            "wait $server 2>/dev/null || true",
        ]
    lines.append("exit $status")
    return "\n".join(lines) + "\n"


def run_in_namespace(script: str, run_dir: Path, *, env: dict[str, str] | None = None,
                     timeout: float = 300.0) -> subprocess.CompletedProcess[str]:
    """Run one scenario script inside ``unshare -rn`` and keep its output beside its trace."""
    tools = find_tools()
    command = [tools["unshare"], "-rn", "--fork", "--kill-child", "--", "sh", "-c", script]
    environment = dict(os.environ)
    environment.update(env or {})
    finished = subprocess.run(command, cwd=str(ROOT), env=environment, capture_output=True,
                              text=True, timeout=timeout)
    (run_dir / "script.sh").write_text(script, encoding="utf-8")
    (run_dir / "worker.stdout").write_text(finished.stdout, encoding="utf-8")
    (run_dir / "worker.stderr").write_text(finished.stderr, encoding="utf-8")
    return finished


def assert_dead(pid: int, what: str, timeout: float = 15.0) -> None:
    """The teardown assertion: nothing the scenario started is still running."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        except PermissionError:
            pass
        time.sleep(0.05)
    raise AssertionError(f"{what} (pid {pid}) was still running {timeout}s after the namespace exited")


def database_socket_dir(dsn: str) -> str | None:
    """The unix-socket directory a dsn names, in either the URI or the keyword/value form."""
    if "://" in dsn:
        host = parse_qs(urlparse(dsn).query).get("host", [None])[0]
    else:
        found = re.search(r"(?:^|\s)host=(\S+)", dsn)
        host = found.group(1).strip("'\"") if found else None
    return host


def connected_to_database(report: Report, pid: int, dsn: str) -> bool:
    """True when this pid opened the database's unix socket: only the worker does that."""
    directory = database_socket_dir(dsn)
    if not directory:
        return False
    return any(call.pid == pid and call.family == "AF_UNIX" and call.sun_path
               and call.sun_path.startswith(directory) for call in report.calls)


# --------------------------------------------------------------------------- the database
