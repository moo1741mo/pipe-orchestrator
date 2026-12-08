#!/bin/bash
# Live demonstration of D-FOLLOW-2 on the real killed attempt, no source planted.
set -u
cd /tmp/work/pipe-orchestrator
K=var/runs/20261208T124709Z-debt-a-24b98165
rm -rf /tmp/killed-copy
cp -a "$K" /tmp/killed-copy
rm /tmp/killed-copy/run.json
TREE=$(python3 -c "import sys;sys.path.insert(0,'src')
from pathlib import Path
from pipe.selfbundle import source_tree
print(source_tree(Path('.'))['tree_sha256'])")
{
echo "LIVE DEMONSTRATION OF D-FOLLOW-2, 2026-12-08, commit $(git rev-parse --short HEAD), tree $TREE"
echo
echo "A real attempt was killed at the command limit at 12:47:09Z: the shell that started it was ended,"
echo "so the battery never reached its final write. Its directory is $K."
python3 -c "import json;r=json.load(open('$K/run.json'));print('its record now says:', {k:r[k] for k in ('status','started_at','tree_sha256','argv')})"
echo
echo "--- BEFORE the fix, that directory had no run.json at all. Shown on a copy of the same directory"
echo "    with the record removed, so nothing is planted in the source: this is exactly what every"
echo "    killed attempt looked like until this commit."
python3 scripts/m1_checklist_evidence.py --run /tmp/killed-copy; echo "exit $?"
echo "    Nothing in that message says the attempt was interrupted. A reader cannot tell it from a run"
echo "    that failed, which is the defect D-FOLLOW-2 names."
echo
echo "--- AFTER the fix, the same killed attempt, read as it stands:"
python3 scripts/m1_checklist_evidence.py --run "$K"; echo "exit $?"
echo
echo "No number from it is quoted anywhere: the refusal happens before any file of the run is read."
} > var/followup/debt_live.log 2>&1
cat var/followup/debt_live.log
git status --porcelain | head -3
