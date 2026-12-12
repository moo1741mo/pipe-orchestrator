"""The canary's classifier: what a trace shows, and whether it is a boundary violation.

This lives in ``src/pipe`` rather than beside the tests because the canary's capture is evidence the
bundle cites, and evidence produced by the thing under test is not evidence. The harness in
``tests/canary_harness.py`` runs the production code under strace and hands the trace here; the
capture assembler in ``scripts/m2_capture.py`` reads the same functions. There is one classifier,
and a test cannot quietly change what "clean" means by editing an assertion.

Nothing here dials, opens a socket or reads a database: every function is a pure reading of text a
trace already contains.
"""
from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

INTERNET_FAMILIES = ("AF_INET", "AF_INET6")
NETWORK_SYSCALLS = ("socket", "socketpair", "connect", "send", "sendto", "sendmsg", "sendmmsg")
EGRESS_SYSCALLS = ("connect", "send", "sendto", "sendmsg", "sendmmsg")
LOOPBACK_NETWORKS = (ipaddress.ip_network("127.0.0.0/8"), ipaddress.ip_network("::1/128"))

TEST_DATABASE_NAME = re.compile(r"^pipe_t_[0-9a-f]{10}$")
MARKER_TABLE = "canary_harness_marker"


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
