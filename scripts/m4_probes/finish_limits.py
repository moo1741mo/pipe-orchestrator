"""Finish the limits measurement record: what is actually present, and the toolchain pin."""
import datetime
import hashlib
import json
import subprocess

DOC = '/tmp/probe/limits_matrix.json'
TC = '/home/sandbox/pipe-orchestrator/var/toolchain'
OUT = '/home/sandbox/pipe-orchestrator/docs/m4/evidence/g2-limits-measurements.json'

doc = json.load(open(DOC))
doc['toolchain_lock_sha256'] = hashlib.sha256(
    open(f'{TC}/package-lock.json', 'rb').read()).hexdigest()

inner = subprocess.run([
    '/usr/bin/bwrap', '--unshare-all', '--die-with-parent', '--cap-drop', 'ALL', '--clearenv',
    '--setenv', 'PATH', '/usr/bin:/bin',
    '--ro-bind', '/usr', '/usr', '--symlink', 'usr/bin', '/bin',
    '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64',
    '--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp', '--chdir', '/',
    '--', '/bin/sh', '-c',
    'echo "uname: $(uname -srm)"; echo "dev_shm_exists: $(test -d /dev/shm && echo yes || echo no)"; '
    'echo "dev_shm_mount: $(grep " /dev " /proc/mounts | cut -d" " -f1,3)"; '
    'df -h /dev/shm 2>/dev/null | tail -1; '
    'echo "dev_shm_writable: $(touch /dev/shm/probe 2>/dev/null && echo yes || echo no)"'],
    capture_output=True, text=True)
doc['dev_shm_inside_sandbox'] = {
    'raw': inner.stdout.strip(),
    'stderr': inner.stderr.strip(),
    'exit_code': inner.returncode,
}
doc['process_table_at_measurement'] = subprocess.run(
    ['/bin/sh', '-c', "echo zombies=$(ps -eo stat,comm | awk '$1 ~ /^Z/' | wc -l); "
                      "echo defunct_bwrap=$(ps -eo stat,comm | awk '$1 ~ /^Z/ && $2==\"bwrap\"' | wc -l); "
                      "echo pid_max=$(cat /proc/sys/kernel/pid_max)"],
    capture_output=True, text=True).stdout.strip()
doc['resource_failures'] = [
    {'case': row['case'], 'exit_code': row['exit_code'], 'timed_out': row['timed_out'],
     'signal': ('SIGTRAP' if row['exit_code'] == 133 else 'SIGABRT' if row['exit_code'] == 134 else None)}
    for row in doc['rows'] if not row['ok']]
doc['taken_at_finished'] = datetime.datetime.now().astimezone().isoformat()
json.dump(doc, open(OUT, 'w'), indent=1)
print('written', OUT)
print(inner.stdout.strip())
print(doc['process_table_at_measurement'])
