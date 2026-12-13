set -eu
/usr/sbin/ip link set lo up
exec /usr/bin/strace -f -o /home/runner/work/pipe-orchestrator/pipe-orchestrator/var/runs/20261213T120841Z-canary-scenario1-042ac718/scenario1.trace python3 -m pipe.cli run canary-confidential requirements
