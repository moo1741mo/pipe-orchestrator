"""The measurement table the v1.8 limits condition requires, with the raw output behind every row."""
import datetime
import json
import os
import platform
import subprocess

TC = '/home/sandbox/pipe-orchestrator/var/toolchain'
REPO = '/home/sandbox/pipe-orchestrator'
PROBE = '/probe/axe3-shm.cjs'
WALL = 20


def cgroup_ceiling():
    out = {}
    for name in ('memory.max', 'memory.current', 'memory.peak'):
        path = f'/sys/fs/cgroup/{name}'
        out[name] = open(path).read().strip() if os.path.exists(path) else None
    stat = {}
    for line in open('/sys/fs/cgroup/memory.stat'):
        key, _, value = line.partition(' ')
        if key in ('anon', 'file', 'shmem'):
            stat[key] = int(value)
    out['memory.stat'] = stat
    out['memory.max_present'] = os.path.exists('/sys/fs/cgroup/memory.max')
    out['note'] = ('memory.max is absent, so this container has no cgroup memory ceiling; the bound is the '
                   'host total in /proc/meminfo')
    return out


def base_cmd(limits):
    cmd = ['timeout', str(WALL), '/usr/bin/bwrap', '--unshare-all', '--die-with-parent',
           '--cap-drop', 'ALL', '--clearenv',
           '--setenv', 'PATH', '/usr/bin:/bin', '--setenv', 'HOME', '/tmp',
           '--setenv', 'TC_MODULES', '/toolchain/node_modules/',
           '--setenv', 'PLAYWRIGHT_BROWSERS_PATH',
           '/toolchain/node_modules/playwright-core/.local-browsers',
           '--ro-bind', '/usr', '/usr', '--symlink', 'usr/bin', '/bin',
           '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64',
           '--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp',
           '--ro-bind', '/tmp/probe', '/probe', '--ro-bind', REPO, '/work',
           '--ro-bind', TC, '/toolchain', '--chdir', '/work',
           '--', '/usr/bin/prlimit', f'--cpu={limits["cpu"]}:{limits["cpu"]}']
    if limits.get('as'):
        cmd.append(f'--as={limits["as"]}:{limits["as"]}')
    if limits.get('data'):
        cmd.append(f'--data={limits["data"]}:{limits["data"]}')
    cmd += ['--fsize=1048576:1048576', '--core=0:0', '--', '/usr/bin/node', PROBE, '/work/design/screens']
    return cmd


GB = 1024 ** 3
MB = 1024 ** 2
CASES = [
    ('control: no RLIMIT_AS, RLIMIT_DATA 1024MB', {'cpu': 30, 'data': 1024 * MB}),
    ('RLIMIT_AS 128MB', {'cpu': 30, 'as': 128 * MB}),
    ('RLIMIT_AS 512MB', {'cpu': 30, 'as': 512 * MB}),
    ('RLIMIT_AS 1024MB', {'cpu': 30, 'as': 1024 * MB}),
    ('RLIMIT_AS 4GB', {'cpu': 30, 'as': 4 * GB}),
    ('RLIMIT_AS 8GB', {'cpu': 30, 'as': 8 * GB}),
    ('RLIMIT_AS 16GB', {'cpu': 30, 'as': 16 * GB}),
    ('RLIMIT_CPU 2s per process, RLIMIT_DATA 1024MB, no RLIMIT_AS', {'cpu': 2, 'data': 1024 * MB}),
]

rows = []
for label, limits in CASES:
    proc = subprocess.run(base_cmd(limits), capture_output=True, text=True)
    stdout = proc.stdout.strip()
    stderr = proc.stderr.strip()
    ok = False
    parsed = None
    for line in stdout.splitlines():
        if line.startswith('{'):
            try:
                parsed = json.loads(line)
                ok = bool(parsed.get('ok'))
            except json.JSONDecodeError:
                pass
    rows.append({
        'case': label,
        'limits': limits,
        'exit_code': proc.returncode,
        'ok': ok,
        'timed_out': proc.returncode == 124,
        'result': parsed,
        'raw_stdout_tail': stdout[-1200:],
        'raw_stderr_tail': stderr[-1200:],
    })
    print(json.dumps({'case': label, 'exit': proc.returncode, 'ok': ok,
                      'total_ms': (parsed or {}).get('total_ms'),
                      'stderr_head': stderr[:120]}))

doc = {
    'what': 'The measurement table behind the limits block of the four rendered gates (definition v1.8).',
    'taken_at': datetime.datetime.now().astimezone().isoformat(),
    'kernel': platform.release(),
    'node': subprocess.run(['/usr/bin/node', '--version'], capture_output=True, text=True).stdout.strip(),
    'toolchain_lock_sha256': None,
    'cgroup': cgroup_ceiling(),
    'dev_shm_inside_sandbox': None,
    'sandbox_shape': 'bwrap --unshare-all --die-with-parent --cap-drop ALL --clearenv, ro-bind /usr, '
                     'ro-bind workspace /work, ro-bind toolchain /toolchain, tmpfs /tmp, --dev /dev',
    'probe': 'axe-core scan of both design screens at 360x800, 768x900 and 1280x900 (6 checks)',
    'wall_limit_seconds': WALL,
    'rows': rows,
}
open('/tmp/probe/limits_matrix.json', 'w').write(json.dumps(doc, indent=1))
print('written /tmp/probe/limits_matrix.json')
