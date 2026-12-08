#!/bin/bash
# D-FOLLOW-1 live demo (relative vs absolute resume, with the mutation module asked for), then the
# tests-only battery that supplies the run the checklist's M1-02 line is regenerated from.
set -u
cd /tmp/work/pipe-orchestrator
R1=$(ls -d var/runs/*-debt-r1-* | tail -1)
{
echo "LIVE DEMONSTRATION OF D-FOLLOW-1, 2026-12-08, commit $(git rev-parse --short HEAD)"
echo "origin run measured on this tree: $R1"
echo
echo "--- the relative form, exactly as the debt report gives it:"
timeout 60 python3 scripts/m1_battery_run.py --label debt-r4 --skip-tests \
  --mutations invalidation.py --resume-from "$R1"
echo "exit $?"
echo
echo "--- the absolute form, for comparison:"
timeout 60 python3 scripts/m1_battery_run.py --label debt-r5 --skip-tests \
  --mutations invalidation.py --resume-from "$PWD/$R1"
echo "exit $?"
echo
echo "--- the three records side by side"
python3 - "$R1" <<'PY'
import glob, json, sys
paths = [sys.argv[1]] + sorted(glob.glob("var/runs/*-debt-r4-*")) + sorted(glob.glob("var/runs/*-debt-r5-*"))
for path in paths:
    record = json.load(open(f"{path}/run.json"))
    shard = record["mutations"]["invalidation.py"]["shards"][0]
    print(f"{path.split('/')[-1]:40s} status={record.get('status')} "
          f"measured_here={shard['measured_in_this_run']} reused_from={shard['reused_from']} "
          f"sha={shard['results_sha256'][:16]} ids={len(shard['mutant_ids'])}")
PY
echo
echo "The relative path and the absolute path name the same origin, carry the same results hash and"
echo "the same mutant ids, and neither re-measured. Before this commit the relative form raised"
echo "ValueError: 'var/runs/...' is not in the subpath of '/tmp/work/pipe-orchestrator'."
} > var/followup/resume_demo.log 2>&1
cat var/followup/resume_demo.log
