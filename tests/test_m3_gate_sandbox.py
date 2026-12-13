from pathlib import Path

import pytest

from pipe import gate_sandbox


def _python(text: str, workspace: Path, **kwargs):
    return gate_sandbox.run(['/usr/bin/python3', '-c', text], workspace, **kwargs)


def test_namespace_has_no_route_to_the_documentation_network(tmp_path):
    result = _python('import errno,socket; s=socket.socket(); '
                     'assert s.connect_ex(("192.0.2.1",80))==errno.ENETUNREACH; print("unreachable")', tmp_path)
    assert result.exit_code == 0, result
    assert result.stdout == 'unreachable\n'


def test_work_input_is_read_only_and_other_workspace_not_visible(tmp_path):
    work = tmp_path / 'work'
    work.mkdir()
    marker = tmp_path / 'outside.txt'
    marker.write_text('private')
    result = _python(f'import os, pathlib; assert not pathlib.Path({str(marker)!r}).exists(); '
                     'assert os.getcwd()=="/work"; assert not os.access("/work",os.W_OK); '
                     'pathlib.Path("/tmp/scratch").write_text("ok"); print("isolated")', work)
    assert result.exit_code == 0, result
    assert result.stdout == 'isolated\n'


def test_wall_clock_and_nonzero_tool_exit_are_observable(tmp_path):
    stalled = _python('import time; time.sleep(60)', tmp_path, limits=gate_sandbox.Limits(wall_seconds=.3))
    assert stalled.timed_out and stalled.exit_code != 0
    crash = _python('raise RuntimeError("test crash")', tmp_path)
    assert crash.exit_code != 0 and not crash.timed_out and 'test crash' in crash.stderr


def test_per_process_hard_limits_are_visible_inside(tmp_path):
    result = _python('import resource as r; assert r.getrlimit(r.RLIMIT_CPU)==(2,2); '
                     'assert r.getrlimit(r.RLIMIT_AS)==(134217728,134217728); print("limits")', tmp_path)
    assert result.exit_code == 0, result
    assert result.stdout == 'limits\n'


def test_inheritable_host_descriptor_is_not_visible_in_tool(tmp_path):
    import os

    fd = os.open(tmp_path / 'descriptor', os.O_CREAT | os.O_RDONLY, 0o600)
    try:
        os.set_inheritable(fd, True)
        result = _python(f'import os; assert not os.path.exists("/proc/self/fd/{fd}"); print("closed")', tmp_path)
    finally:
        os.close(fd)
    assert result.exit_code == 0 and result.stdout == 'closed\n', result


_XFAIL = '<testcase name="expected"><skipped type="pytest.xfail"/></testcase>'
_SKIP = '<testcase name="omitted"><skipped type="pytest.skip"/></testcase>'


@pytest.mark.parametrize(('parser', 'command', 'expected_status', 'recorded_code', 'evidence'), [
    ('json', 'raise RuntimeError("fixture crashed")', 'error', 1, 'fixture crashed'),
    ('junit', f'print({("<testsuite>" + _XFAIL + "</testsuite>")!r})',
     'pass', 0, '1 executed, 0 skipped, 1 xfail'),
    ('junit', f'print({("<testsuite>" + _XFAIL + _SKIP + "</testsuite>")!r})',
     'error', 65, '1 executed, 1 skipped, 1 xfail'),
    ('junit', f'print({("<testsuite>" + _SKIP + "</testsuite>")!r})',
     'error', 65, '0 executed, 1 skipped, 0 xfail'),
])
def test_crash_skips_and_expected_failures_persist_the_right_status(conn, store, project, tmp_path,
                                                                    parser, command, expected_status,
                                                                    recorded_code, evidence):
    from pipe import db, gate_execution, projects
    from pipe.ids import stable_id

    stage = projects.stage_row(conn, project['id'], 'requirements')
    gate = {'id': 'M3-crash-fixture', 'version': 1, 'parser': parser}
    db.x(conn, "INSERT INTO gate_def (id, version, stage_key, name, command, parser, blocking) "
               "VALUES (%s, 1, 'requirements', 'prototype crash test', 'fixture', %s, true)", (gate['id'], parser))
    attempt_id = stable_id('attempt', stage['id'], 'm3-crash-fixture')
    db.x(conn, "INSERT INTO attempt (id, stage_id, outer_round, inner_index, kind, tier, provider_id, model_id, "
               "prompt_hash, input_bundle_hash, idempotency_key, status) VALUES "
               "(%s, %s, 1, 0, 'author', 'T1', 'local-stub', 'stub-author-v1', 'p', 'i', %s, 'parked')",
         (attempt_id, stage['id'], attempt_id))
    result = gate_execution.record(conn, store, attempt_id=attempt_id, gate_def=gate,
                                   argv=['/usr/bin/python3', '-c', command],
                                   workspace=tmp_path, source_tree_hash='test-local-prototype', tool_version='python')
    row = db.q1(conn, 'SELECT r.status, r.exit_code, d.blocking FROM gate_result r '
                      'JOIN gate_def d ON d.id=r.gate_def_id AND d.version=r.gate_def_version WHERE r.id=%s',
                (result['id'],))
    assert row == {'status': expected_status, 'exit_code': recorded_code, 'blocking': True}
    assert evidence in store.get(result['raw_output_ref'])


def test_cpu_and_address_space_limits_are_enforced_not_only_reported(tmp_path, m3_evidence):
    cpu = _python('while True: pass', tmp_path, limits=gate_sandbox.Limits(cpu_seconds=1, wall_seconds=4))
    assert cpu.exit_code != 0 and not cpu.timed_out, cpu
    mem = _python('bytearray(200 * 1024 * 1024)', tmp_path)
    assert mem.exit_code != 0 and 'MemoryError' in mem.stderr, mem
    m3_evidence('sandbox-limits', {'scope': 'per-process, not aggregate',
                                      'cpu': vars(cpu), 'address_space': vars(mem)})


def test_timeout_kills_descendant_in_own_session(tmp_path):
    import concurrent.futures
    import time
    import uuid

    marker = str(uuid.uuid4())
    text = """import os, sys, time
if os.fork() == 0:
    os.setsid()
    os.execv('/usr/bin/python3', ['python3', '-c', 'import time; time.sleep(60)', sys.argv[1]])
else:
    time.sleep(60)
"""

    def descendant_pids():
        pids = set()
        for path in Path('/proc').glob('*/cmdline'):
            try:
                argv = path.read_bytes().split(b'\x00')
            except (FileNotFoundError, PermissionError, ProcessLookupError):
                continue
            if argv[:4] == [b'python3', b'-c', b'import time; time.sleep(60)', marker.encode()]:
                pids.add(path.parent.name)
        return pids

    with concurrent.futures.ThreadPoolExecutor() as pool:
        run = pool.submit(gate_sandbox.run, ['/usr/bin/python3', '-c', text, marker], tmp_path,
                          limits=gate_sandbox.Limits(wall_seconds=1.2))
        seen = set()
        while not run.done() and not seen:
            seen = descendant_pids()
            time.sleep(.03)
        assert seen, 'child in a distinct session was not observed before timeout'
        assert run.result(timeout=4).timed_out
        deadline = time.monotonic() + 2
        while seen & descendant_pids() and time.monotonic() < deadline:
            time.sleep(.03)
        assert not (seen & descendant_pids()), 'sandbox descendant survived timeout'


def test_decoded_network_capture_distinguishes_isolation_from_loopback_control(tmp_path, m3_evidence):
    import socket
    import subprocess

    from pipe import canary

    # The no-isolation control targets only our own temporary loopback listener, never an
    # external endpoint. The trace must show the same destination but a different kernel result.
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        address = listener.getsockname()
        off_namespace = ('192.0.2.1', 80)  # RFC 5737, no real public service or host-side dial.
        dial = 'import socket; s=socket.socket(); s.connect_ex({!r}); s.close()'
        loopback = dial.format(address)
        both = loopback + '; ' + dial.format(off_namespace)
        sandbox_drive = (
            'import sys; from pathlib import Path; from pipe import gate_sandbox; '
            'r=gate_sandbox.run(["/usr/bin/python3", "-I", "-B", "-c", sys.argv[1]], Path(sys.argv[2])); '
            'raise SystemExit(r.exit_code)'
        )
        import sys

        drives = {
            'isolated': [sys.executable, '-c', sandbox_drive, both, str(tmp_path)],
            'no-isolation-loopback-only': ['/usr/bin/python3', '-I', '-B', '-c', loopback],
        }
        evidence = {}
        for name, argv in drives.items():
            raw = tmp_path / f'{name}.trace'
            run = subprocess.run(['/usr/bin/strace', '-f', '-s', '256', '-e', 'trace=connect',
                                  '-o', str(raw), *argv], check=False, capture_output=True, timeout=15)
            assert run.returncode == 0, run.stderr
            targets = [address, off_namespace] if name == 'isolated' else [address]
            attempts = [c for c in canary.parse_trace(raw.read_text()) if (c.address, c.port) in targets]
            assert [(c.address, c.port) for c in attempts] == targets, raw.read_text()
            assert len({c.pid for c in attempts}) == 1, 'the isolated probes must share the very same process'
            evidence[name] = [{'destination': c.destination, 'kernel_result': c.result, 'pid': c.pid}
                              for c in attempts]
        inside, outside = evidence['isolated']
        control, = evidence['no-isolation-loopback-only']
        assert inside['destination'] == control['destination']
        assert inside['kernel_result'].startswith('-1 ECONNREFUSED')
        assert outside['kernel_result'].startswith('-1 ENETUNREACH')
        assert control['kernel_result'] == '0'
        m3_evidence('sandbox-network', {
            'decoded': evidence, 'scope': 'per-process; no aggregate claim',
            'interpretation': ('The loopback pair proves separate network stacks: the same listener is reachable '
                               'without isolation. The non-loopback documentation address proves the isolated '
                               'process has no route there. No host-side non-loopback request was sent: that control '
                               'would not discriminate on a host that has no route either.'),
            'raw_traces': {n: (tmp_path / f'{n}.trace').read_text() for n in drives}})
