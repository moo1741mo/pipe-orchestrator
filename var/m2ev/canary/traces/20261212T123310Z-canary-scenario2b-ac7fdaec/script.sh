set -eu
/usr/sbin/ip link set lo up
python3 /home/runner/work/pipe-orchestrator/pipe-orchestrator/tests/canary_worker.py serve 33127 /home/runner/work/pipe-orchestrator/pipe-orchestrator/var/runs/20261212T123310Z-canary-scenario2b-ac7fdaec/scenario2b.echo-requests.jsonl /home/runner/work/pipe-orchestrator/pipe-orchestrator/var/runs/20261212T123310Z-canary-scenario2b-ac7fdaec/scenario2b.echo-ready canary-echo-573546c9 > /home/runner/work/pipe-orchestrator/pipe-orchestrator/var/runs/20261212T123310Z-canary-scenario2b-ac7fdaec/scenario2b.echo-requests.jsonl.server.log 2>&1 &
server=$!
for _ in $(seq 1 200); do [ -s /home/runner/work/pipe-orchestrator/pipe-orchestrator/var/runs/20261212T123310Z-canary-scenario2b-ac7fdaec/scenario2b.echo-ready ] && break; sleep 0.05; done
[ -s /home/runner/work/pipe-orchestrator/pipe-orchestrator/var/runs/20261212T123310Z-canary-scenario2b-ac7fdaec/scenario2b.echo-ready ] || { echo 'the echo server never started' >&2; exit 9; }
set +e
/usr/bin/strace -f -o /home/runner/work/pipe-orchestrator/pipe-orchestrator/var/runs/20261212T123310Z-canary-scenario2b-ac7fdaec/scenario2b.trace python3 /home/runner/work/pipe-orchestrator/pipe-orchestrator/tests/canary_worker.py dial /home/runner/work/pipe-orchestrator/pipe-orchestrator/var/runs/20261212T123310Z-canary-scenario2b-ac7fdaec/scenario2b.config.json
status=$?
kill $server 2>/dev/null || true
sleep 0.3
kill -9 $server 2>/dev/null || true
wait $server 2>/dev/null || true
exit $status
