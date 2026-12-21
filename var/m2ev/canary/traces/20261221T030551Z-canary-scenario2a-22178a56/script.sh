set -eu
/usr/sbin/ip link set lo up
set +e
/usr/bin/strace -f -o /home/runner/work/pipe-orchestrator/pipe-orchestrator/var/runs/20261221T030551Z-canary-scenario2a-22178a56/scenario2a.trace python3 /home/runner/work/pipe-orchestrator/pipe-orchestrator/tests/canary_worker.py dial /home/runner/work/pipe-orchestrator/pipe-orchestrator/var/runs/20261221T030551Z-canary-scenario2a-22178a56/scenario2a.config.json
status=$?
exit $status
