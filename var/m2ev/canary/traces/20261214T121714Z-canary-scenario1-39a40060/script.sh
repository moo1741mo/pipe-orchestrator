set -eu
/usr/sbin/ip link set lo up
exec /usr/bin/strace -f -o /home/runner/work/pipe-orchestrator/pipe-orchestrator/var/runs/20261214T121714Z-canary-scenario1-39a40060/scenario1.trace python3 -c 'from pipe.cli import main; raise SystemExit(main(replay_gates_for_test=True))' run canary-confidential requirements
