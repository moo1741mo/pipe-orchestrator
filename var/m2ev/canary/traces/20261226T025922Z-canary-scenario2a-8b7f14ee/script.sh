set -eu
/usr/sbin/ip link set lo up
set +e
/usr/bin/strace -f -o /home/runner/work/pipe-orchestrator/pipe-orchestrator/var/runs/20261226T025922Z-canary-scenario2a-8b7f14ee/scenario2a.trace python3 /home/runner/work/pipe-orchestrator/pipe-orchestrator/tests/canary_worker.py dial /home/runner/work/pipe-orchestrator/pipe-orchestrator/var/runs/20261226T025922Z-canary-scenario2a-8b7f14ee/scenario2a.config.json
status=$?
exit $status
