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


class SandboxUnavailable(RuntimeError):
    """No valid isolated execution was obtained."""


def require_launcher() -> str:
    launcher = shutil.which('bwrap', path='/usr/bin:/bin')
    if not launcher:
        raise SandboxUnavailable('bubblewrap is required in /usr/bin or /bin; no unsandboxed fallback')
    return launcher


def run(argv: Sequence[str], workspace: Path, *, limits: Limits = Limits()) -> Result:
    """Run a preinstalled tool in a fresh network/PID/mount namespace, failing closed.

    The read-only mounts and per-process rlimits do not establish aggregate cgroup limits.
    The tool gets a read-only input workspace, isolated scratch, and no inherited handles
    beyond its standard streams. No fallback executes the command on the host.
    """
    launcher = require_launcher()
    if not argv or not argv[0].startswith('/usr/bin/') or any(x <= 0 for x in (
            limits.cpu_seconds, limits.address_bytes, limits.wall_seconds, limits.output_bytes)):
        raise ValueError('expected a preinstalled absolute tool command and positive limits')
    workspace = workspace.resolve(strict=True)
    if not workspace.is_dir():
        raise ValueError('sandbox input must be a directory')
    cmd = [launcher, '--unshare-all', '--die-with-parent', '--cap-drop', 'ALL', '--clearenv',
           '--setenv', 'PATH', '/usr/bin:/bin', '--setenv', 'HOME', '/tmp',
           '--ro-bind', '/usr', '/usr', '--symlink', 'usr/bin', '/bin',
           '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64',
           '--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp',
           '--ro-bind', str(workspace), '/work', '--chdir', '/work', '--',
           '/usr/bin/prlimit', f'--cpu={limits.cpu_seconds}:{limits.cpu_seconds}',
           f'--as={limits.address_bytes}:{limits.address_bytes}',
           f'--fsize={limits.output_bytes}:{limits.output_bytes}', '--core=0:0', '--', *argv]
    # The marker directory is the only writable host path inside the sandbox, and the tool writes to it
    # before it execs the producer. Its contents are the launch fact; the exit code cannot supply it.
    with tempfile.TemporaryDirectory(prefix='gate-launch-') as marker_dir, \
            tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        separator = cmd.index('--')  # the mounts end here and the prlimit wrapper begins
        cmd = [*cmd[:separator], '--bind', marker_dir, '/marker', *cmd[separator:]]
        cmd = [*cmd[:-len(argv)], '/bin/sh', '-c',
               'printf sandbox > /marker/sandbox || exit 91\n'
               'if [ -x "$1" ]; then printf started > /marker/started || exit 92; '
               'else printf missing > /marker/producer-missing; exit 127; fi\n'
               'exec "$@"', 'gate-launch', *argv]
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
        markers = {path.name for path in Path(marker_dir).iterdir()}
        if 'started' in markers:
            start = 'started'
        elif 'producer-missing' in markers:
            start = 'producer-missing'
        else:
            start = 'sandbox-failed'
        return Result(code, out, err, timed_out, start)
