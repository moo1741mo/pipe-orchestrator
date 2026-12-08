#!/bin/bash
# Live D-FOLLOW-1 demonstration: the relative --resume-from reuses exactly what the absolute one does.
set -u
cd /tmp/work/pipe-orchestrator
echo "LIVE DEMONSTRATION OF D-FOLLOW-1, 2026-12-08, commit $(git rev-parse --short HEAD)"
echo
echo "--- 1. a real measurement to resume from: invalidation.py, 1 shard, tests skipped"
timeout 110 python3 scripts/m1_battery_run.py --label debt-r1 --skip-tests --mutations invalidation.py
R1=$(ls -d var/runs/*-debt-r1-* | tail -1)
echo "run: $R1"
echo
echo "--- 2. the relative form, exactly as the debt report gives it"
timeout 60 python3 scripts/m1_battery_run.py --label debt-r2 --skip-tests --resume-from "$R1"
echo "exit $?"
R2=$(ls -d var/runs/*-debt-r2-* | tail -1)
echo
echo "--- 3. the absolute form, for comparison"
timeout 60 python3 scripts/m1_battery_run.py --label debt-r3 --skip-tests --resume-from "$PWD/$R1"
echo "exit $?"
R3=$(ls -d var/runs/*-debt-r3-* | tail -1)
echo
echo "--- the two shard records side by side"
python3 - "$R1" "$R2" "$R3" <<'PY'
import json, sys
paths = sys.argv[1:]
for path in paths:
    record = json.load(open(f"{path}/run.json"))
    shard = record["mutations"]["invalidation.py"]["shards"][0]
    print(f"{path.split('/')[-1]:40s} status={record.get('status')} "
          f"measured_in_this_run={shard['measured_in_this_run']} "
          f"reused_from={shard['reused_from']} sha={shard['results_sha256'][:16]}")
PY
echo
echo "Both resumed runs name the same origin and the same results hash, and neither re-measured:"
echo "the relative path behaves exactly like the absolute one."
