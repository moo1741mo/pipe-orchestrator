set -eu
/usr/sbin/ip link set lo up
set +e
/usr/bin/strace -f -o /home/runner/work/pipe-orchestrator/pipe-orchestrator/var/runs/20261223T030200Z-canary-scenario2a-b3a784e5/scenario2a.trace python3 /home/runner/work/pipe-orchestrator/pipe-orchestrator/tests/canary_worker.py dial /home/runner/work/pipe-orchestrator/pipe-orchestrator/var/runs/20261223T030200Z-canary-scenario2a-b3a784e5/scenario2a.config.json
status=$?
exit $status
