set -eu
/usr/sbin/ip link set lo up
exec /usr/bin/strace -f -o /home/runner/work/pipe-orchestrator/pipe-orchestrator/var/runs/20261212T133723Z-canary-scenario1-a47e4416/scenario1.trace python3 -m pipe.cli run canary-confidential requirements
