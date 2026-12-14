"""Local Linux namespace preflight for preinstalled tools; no container image or mirror."""
from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Limits:
    cpu_seconds: int = 2
    address_bytes: int = 128 * 1024 * 1024
    wall_seconds: float = 4
    output_bytes: int = 256 * 1024
    # A rendered gate cannot run under ``address_bytes``: node and chromium reserve address space they
    # never touch (undici's wasm memory, chromium's own mappings), so an address-space bound kills them
    # before a browser exists. 0 leaves RLIMIT_AS unset, which is what the rendered gates declare and what
    # their evidence records, rather than a large number that would read as a bound the run was held to.
    # ``data_bytes`` sets RLIMIT_DATA instead, which bounds the data segment and committed private
    # anonymous mappings. It does not bound shared memory or file-backed mappings, so it is a per-process
    # bound and not a total one. 0 leaves RLIMIT_DATA unset.
    data_bytes: int = 0


@dataclass(frozen=True)
class Result:
    """One sandboxed run, including whether the tool ever started.

    ``start`` is set from the launch, never inferred from the exit code: a namespace that could not be
    created and a tool that ran and failed both produce exit 1, and they are different facts. A capture
    that files the first as a producer result is evidence of a sandbox failure wearing a producer's number.
    """
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool
    start: str = 'sandbox-failed'  # 'started', 'producer-missing' or 'sandbox-failed'

    # ``start`` comes from one line the guard prints to stderr before it execs, which the host requires as
    # the first line of the stream. It cannot be forged for an ordering reason rather than a permission one:
    # the producer only exists after the exec, so nothing it prints can precede the guard's line, and the
    # same text printed later is a second line the parser ignores. The guard tests ``[ -x "$1" ]``, which is
    # the interpreter rather than the script, so 'producer-missing' means the interpreter is absent; a
    # missing script still records 'started' and then carries the interpreter's own exit code.


class SandboxUnavailable(RuntimeError):
    """No valid isolated execution was obtained."""


def require_launcher() -> str:
    launcher = shutil.which('bwrap', path='/usr/bin:/bin')
    if not launcher:
        raise SandboxUnavailable('bubblewrap is required in /usr/bin or /bin; no unsandboxed fallback')
    return launcher


def run(argv: Sequence[str], workspace: Path, *, limits: Limits = Limits(),
        mounts: Sequence[tuple[str, str]] = (), env: Sequence[tuple[str, str]] = ()) -> Result:
    """Run a preinstalled tool in a fresh network/PID/mount namespace, failing closed.

    The read-only mounts and per-process rlimits do not establish aggregate cgroup limits.
    The tool gets a read-only input workspace, isolated scratch, and no inherited handles
    beyond its standard streams. No fallback executes the command on the host.

    ``mounts`` are extra read-only binds as (host source, in-sandbox target), used for a toolchain that
    is too large to travel as plan bytes. Each source must exist, and no mount may take the workspace's
    own target: the workspace stays the only input a gate reads besides its declared toolchain.
    """
    launcher = require_launcher()
    if not argv or not argv[0].startswith('/usr/bin/') or (
            limits.cpu_seconds <= 0 or limits.address_bytes < 0 or limits.wall_seconds <= 0
            or limits.output_bytes <= 0 or limits.data_bytes < 0):
        raise ValueError('expected a preinstalled absolute tool command and positive limits')
    workspace = workspace.resolve(strict=True)
    if not workspace.is_dir():
        raise ValueError('sandbox input must be a directory')
    binds: list[str] = []
    for source, target in mounts:
        source_path = Path(source).resolve(strict=True)
        if not source_path.is_dir():
            raise ValueError(f'mount source {source!r} is not a directory')
        if not target.startswith('/') or target == '/work' or target.startswith('/work/'):
            raise ValueError(f'mount target {target!r} may not be the workspace')
        binds.extend(['--ro-bind', str(source_path), target])
    cmd = [launcher, '--unshare-all', '--die-with-parent', '--cap-drop', 'ALL', '--clearenv',
           '--setenv', 'PATH', '/usr/bin:/bin', '--setenv', 'HOME', '/tmp',
           '--ro-bind', '/usr', '/usr', '--symlink', 'usr/bin', '/bin',
           '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64',
           '--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp',
           *[item for key, value in env for item in ('--setenv', key, value)],
           '--ro-bind', str(workspace), '/work', *binds, '--chdir', '/work', '--',
           '/usr/bin/prlimit', f'--cpu={limits.cpu_seconds}:{limits.cpu_seconds}',
           *([f'--as={limits.address_bytes}:{limits.address_bytes}'] if limits.address_bytes else []),
           *([f'--data={limits.data_bytes}:{limits.data_bytes}'] if limits.data_bytes else []),
           f'--fsize={limits.output_bytes}:{limits.output_bytes}', '--core=0:0', '--', *argv]
    # No writable path is mounted into the sandbox: the launch fact travels on the launch channel, as one
    # fixed line the guard writes to stderr before it execs and the host reads as the first line.
    marker = "gate-launch"
    guard = (f"printf '%s %s\\n' '{marker}' sandbox >&2 || exit 91\n"
             f"if [ -x \"$1\" ]; then printf '%s %s\\n' '{marker}' started >&2 || exit 92; "
             f"else printf '%s %s\\n' '{marker}' producer-missing >&2; exit 127; fi\n"
             'exec "$@"')
    cmd = [*cmd[:-len(argv)], '/bin/sh', '-c', guard, marker, *argv]
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        try:
            with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                                  close_fds=True, start_new_session=True, env={}) as child:
                timed_out = False
                try:
                    code = child.wait(timeout=limits.wall_seconds)
                except subprocess.TimeoutExpired:
                    timed_out = True
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(child.pid, signal.SIGKILL)
                    code = child.wait()
        except OSError as exc:
            raise SandboxUnavailable('sandbox launcher could not start') from exc
        stdout.seek(0)
        stderr.seek(0)
        out = stdout.read(limits.output_bytes).decode(errors='replace')
        err = stderr.read(limits.output_bytes).decode(errors='replace')
        # The guard writes two lines before it execs: the namespace came up, then whether the producer was
        # reached. Both must be the first two lines of the stream; everything after them is the producer's.
        lines = err.split('\n')
        if lines[0].split() == [marker, 'sandbox'] and len(lines) > 1:
            state = lines[1].split()
            if state == [marker, 'started']:
                start, err = 'started', '\n'.join(lines[2:])
            elif state == [marker, 'producer-missing']:
                start, err = 'producer-missing', '\n'.join(lines[2:])
            else:
                start = 'sandbox-failed'
        else:
            start = 'sandbox-failed'  # no marker line: the namespace never came up, and stderr is the launcher's
        return Result(code, out, err, timed_out, start)
