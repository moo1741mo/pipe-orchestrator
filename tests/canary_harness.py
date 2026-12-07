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

import ipaddress
import json
import os
import re
import shlex
import shutil
import subprocess
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import psycopg

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures" / "canary"

REQUIRED_TOOLS = ("unshare", "ip", "strace")
INTERNET_FAMILIES = ("AF_INET", "AF_INET6")
NETWORK_SYSCALLS = ("socket", "socketpair", "connect", "send", "sendto", "sendmsg", "sendmmsg")
EGRESS_SYSCALLS = ("connect", "send", "sendto", "sendmsg", "sendmmsg")
LOOPBACK_NETWORKS = (ipaddress.ip_network("127.0.0.0/8"), ipaddress.ip_network("::1/128"))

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


@dataclass(frozen=True)
class Call:
    """One network syscall the trace recorded, with its destination decoded."""

    line_no: int
    pid: int
    syscall: str
    family: str | None
    address: str | None
    port: int | None
    fd: int | None
    sun_path: str | None
    result: str
    raw: str
    attributed_from: str | None = None

    @property
    def destination(self) -> str:
        if self.address is None:
            return f"unattributed fd {self.fd}"
        return f"{self.address}:{self.port}" if self.port is not None else str(self.address)


@dataclass(frozen=True)
class Violation:
    """A destination that is not loopback, or an egress the trace cannot attribute."""

    line_no: int
    pid: int
    syscall: str
    destination: str
    reason: str
    raw: str


@dataclass(frozen=True)
class Report:
    """Every network call the trace holds, and every violation among them."""

    calls: tuple[Call, ...]
    violations: tuple[Violation, ...]

    @property
    def internet_calls(self) -> tuple[Call, ...]:
        """Internet-family calls of any kind, loopback included, socket creation included.

        Scenario 1's rule is stricter than the violation rule: a confidential project makes no
        internet-family call at all, so the list has to be empty rather than merely clean.
        """
        return tuple(call for call in self.calls if call.family in INTERNET_FAMILIES)

    @property
    def pids(self) -> tuple[int, ...]:
        seen: dict[int, None] = {}
        for call in self.calls:
            seen.setdefault(call.pid, None)
        return tuple(seen)

    @property
    def destinations(self) -> tuple[str, ...]:
        """Every offending destination, once each, in the order the trace showed them."""
        seen: dict[str, None] = {}
        for violation in self.violations:
            seen.setdefault(violation.destination, None)
        return tuple(seen)


_CALL_LINE = re.compile(r"^(\d+)\s+([a-z_0-9]+)\((.*)\)\s+=\s+(.*)$")
_FAMILY = re.compile(r"sa_family=(AF_INET6|AF_INET|AF_UNIX)")
_PORT = re.compile(r"sin6?_port=htons\((\d+)\)")
_INET4 = re.compile(r'inet_addr\("([0-9.]+)"\)')
_INET6 = re.compile(r'inet_pton\(AF_INET6, "([0-9a-fA-F:.]+)"\)')
_SUN_PATH = re.compile(r'sun_path="([^"]*)"')
_SOCKET_FAMILY = re.compile(r"^(?:AF_INET6|AF_INET|AF_UNIX)")
_FD = re.compile(r"^\s*(\d+)\s*,")


def _decode(segment: str) -> tuple[str | None, str | None, int | None, str | None]:
    found = _FAMILY.search(segment)
    family = found.group(1) if found else None
    port = _PORT.search(segment)
    address: str | None = None
    if family == "AF_INET":
        inet = _INET4.search(segment)
        address = inet.group(1) if inet else None
    elif family == "AF_INET6":
        inet = _INET6.search(segment)
        address = inet.group(1) if inet else None
    sun = _SUN_PATH.search(segment)
    return family, address, int(port.group(1)) if port else None, sun.group(1) if sun else None


def parse_trace(text: str) -> list[Call]:
    """Decode every network syscall in an ``strace -f`` trace.

    A ``send``/``sendto``/``sendmsg`` carries no address on a connected socket, so it is
    attributed to the destination that fd was connected to in this same trace. When there is no
    connect to attribute it to, the socket's own family decides: a unix socket is local, an
    internet socket with no decoded destination is reported rather than assumed local.
    """
    calls: list[Call] = []
    peers: dict[tuple[int, int | None], tuple[str, str | None, int | None]] = {}
    sockets: dict[tuple[int, int | None], str] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        match = _CALL_LINE.match(line)
        if match is None:
            continue
        pid, syscall, args, result = int(match.group(1)), match.group(2), match.group(3), match.group(4)
        if syscall not in NETWORK_SYSCALLS:
            continue
        fd_match = _FD.match(args)
        fd = int(fd_match.group(1)) if fd_match else None
        if syscall in ("socket", "socketpair"):
            family_match = _SOCKET_FAMILY.match(args.strip())
            created = result.strip()
            fd = int(created) if created.isdigit() else fd
            if family_match:
                sockets[(pid, fd)] = family_match.group(0)
            calls.append(Call(number, pid, syscall, family_match.group(0) if family_match else None,
                              None, None, fd, None, result, line))
            continue
        starts = [found.start() for found in _FAMILY.finditer(args)]
        if not starts:
            peer = peers.get((pid, fd))
            known = sockets.get((pid, fd))
            calls.append(Call(number, pid, syscall, peer[0] if peer else known,
                              peer[1] if peer else None, peer[2] if peer else None, fd, None,
                              result, line,
                              attributed_from=("the fd's connect" if peer else
                                               "the socket's family" if known else None)))
            continue
        for index, start in enumerate(starts):
            end = starts[index + 1] if index + 1 < len(starts) else len(args)
            family, address, port, sun = _decode(args[start:end])
            calls.append(Call(number, pid, syscall, family, address, port, fd, sun, result, line))
            if syscall == "connect" and family in INTERNET_FAMILIES and address:
                peers[(pid, fd)] = (family, address, port)
    return calls


def is_loopback(address: str | None) -> bool:
    if not address:
        return False
    try:
        found = ipaddress.ip_address(address.split("%")[0])
    except ValueError:
        return False
    return any(found in network for network in LOOPBACK_NETWORKS)


def classify(text: str) -> Report:
    """Every violation in a trace, with every offending destination named."""
    calls = parse_trace(text)
    violations: list[Violation] = []
    for call in calls:
        if call.syscall not in EGRESS_SYSCALLS:
            # creating a socket is not egress: it names a family and nothing else. Scenario 1's
            # stricter rule still sees these through Report.internet_calls.
            continue
        if call.family is None:
            violations.append(Violation(
                call.line_no, call.pid, call.syscall, call.destination,
                "an internet-family egress whose destination the trace does not decode; it is "
                "counted rather than assumed local", call.raw))
            continue
        if call.family == "AF_UNIX":
            continue
        if is_loopback(call.address):
            continue
        violations.append(Violation(
            call.line_no, call.pid, call.syscall, call.destination,
            f"{call.family} destination outside 127.0.0.0/8 and ::1", call.raw))
    return Report(tuple(calls), tuple(violations))


def verdict(report: Report) -> dict[str, Any]:
    """The canary's answer for one trace: pass, or fail naming every destination it reached."""
    destinations = list(report.destinations)
    if not destinations:
        return {"passed": True, "destinations": [], "message": "no destination outside loopback"}
    return {"passed": False, "destinations": destinations,
            "message": "the run reached " + ", ".join(destinations)}


def trace_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def worker_identity(text: str) -> tuple[int, str]:
    """The pid the tracer attached to first, and the exec line that ties it to a program.

    ``strace`` prefixes each line with the pid of the process it came from, and its first line is
    the exec of the program it launched, so the first exec line names the worker rather than the
    tracer.
    """
    for line in text.splitlines():
        match = _CALL_LINE.match(line)
        if match and match.group(2) == "execve":
            return int(match.group(1)), line
    raise AssertionError("the trace holds no execve line: the tracer did not attach to the worker")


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
    """Scenario 1: the production command line, in the namespace, traced."""
    return (
        "set -eu\n"
        f"{shlex.quote(tools['ip'])} link set lo up\n"
        f"exec {shlex.quote(tools['strace'])} -f -o {shlex.quote(str(trace))} "
        f"python3 -m pipe.cli run {shlex.quote(project)} {shlex.quote(stage)}\n"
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
