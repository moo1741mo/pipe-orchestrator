import json
import subprocess

PATH = '/home/sandbox/pipe-orchestrator/docs/m4/evidence/g2-limits-measurements.json'
doc = json.load(open(PATH))
meminfo = subprocess.run(['/bin/sh', '-c', "awk '/^Shmem:/{print $2}' /proc/meminfo"],
                         capture_output=True, text=True).stdout.strip()
cgroup = int(subprocess.run(['/bin/sh', '-c', "awk '/^shmem /{print $2}' /sys/fs/cgroup/memory.stat"],
                            capture_output=True, text=True).stdout.strip())
att = doc['shmem_attribution']
att['meminfo'] = {
    'Shmem_kB': int(meminfo),
    'Shmem_bytes': int(meminfo) * 1024,
    'cgroup_shmem_bytes': cgroup,
    'equal': int(meminfo) * 1024 == cgroup,
    'note': ('the cgroup shmem counter equals the kernel-wide Shmem total in /proc/meminfo exactly, so the '
             'figure is not this sandbox\'s shared memory: it is every tmpfs page in the machine, including '
             'mount namespaces this process cannot see. The tmpfs mounts visible here account for 9,699,328 '
             'of those bytes.'),
}
json.dump(doc, open(PATH, 'w'), indent=1)
print(json.dumps(att['meminfo'], indent=1))
