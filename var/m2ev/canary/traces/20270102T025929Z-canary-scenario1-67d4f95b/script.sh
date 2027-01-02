set -eu
/usr/sbin/ip link set lo up
exec /usr/bin/strace -f -o /home/runner/work/pipe-orchestrator/pipe-orchestrator/var/runs/20270102T025929Z-canary-scenario1-67d4f95b/scenario1.trace python3 -c 'from pipe.cli import main; raise SystemExit(main(replay_gates_for_test=True))' run canary-confidential requirements
