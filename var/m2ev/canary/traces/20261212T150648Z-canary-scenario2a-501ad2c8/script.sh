set -eu
/usr/sbin/ip link set lo up
set +e
/usr/bin/strace -f -o /home/runner/work/pipe-orchestrator/pipe-orchestrator/var/runs/20261212T150648Z-canary-scenario2a-501ad2c8/scenario2a.trace python3 /home/runner/work/pipe-orchestrator/pipe-orchestrator/tests/canary_worker.py dial /home/runner/work/pipe-orchestrator/pipe-orchestrator/var/runs/20261212T150648Z-canary-scenario2a-501ad2c8/scenario2a.config.json
status=$?
exit $status
