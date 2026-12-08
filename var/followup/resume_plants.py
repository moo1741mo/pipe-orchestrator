"""Plant-prove the resume-in-place protections."""
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path('/tmp/work/pipe-orchestrator')
BAT = ROOT / 'scripts/m1_battery_run.py'
T = "tests/test_battery_resume_run.py::"

PLANTS = [
    ("P10 resume does not check the tree hash",
     [('        if record.get("tree_sha256") != tree["tree_sha256"]:',
       '        if False and record.get("tree_sha256") != tree["tree_sha256"]:')],
     T + "test_a_run_from_another_tree_is_not_resumed"),
    ("P11 resume does not check the commit",
     [('        if record.get("commit") != tree["commit"]:',
       '        if False and record.get("commit") != tree["commit"]:')],
     T + "test_a_resumed_run_at_another_commit_is_refused"),
    ("P12 resume does not check that the worktree is clean",
     [('        if not tree["working_tree_clean"]:',
       '        if False and not tree["working_tree_clean"]:')],
     T + "test_a_resumed_run_on_a_dirty_worktree_is_refused"),
    ("P13 a command already measured is measured again",
     [('        if any(step.get("produces") == produces for step in steps):\n            continue\n',
       '')],
     T + "test_a_command_already_measured_is_not_run_again"),
    ("P14 the invocation record does not say what it measured",
     [('        record["invocations"][invocation_index]["commands"] = (\n'
       '            [step["command"] for step in steps\n'
       '             if step.get("invocation") == invocation_index] if steps else [partial.get("command")])\n',
       '')],
     T + "test_a_command_already_measured_is_not_run_again"),
]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


original = BAT.read_text()
before = sha(BAT)
print("PLANT-PROOF LOG, resume-in-place, 2026-12-08")
print(f"sha256 before the plants: {before[:16]}\n")
bad = 0
for title, swaps, test in PLANTS:
    text = original
    for old, new in swaps:
        assert old in text, (title, old[:70])
        text = text.replace(old, new)
    BAT.write_text(text)
    # the plants differ in content but not always in size, and a bytecode cache keyed by (mtime,
    # size) can then hand pytest the previous plant: clear it and write none, so every plant is
    # measured as it stands
    shutil.rmtree(ROOT / "scripts" / "__pycache__", ignore_errors=True)
    environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    run = subprocess.run([sys.executable, "-m", "pytest", test, "-q"], cwd=ROOT,
                         capture_output=True, text=True, env=environment)
    lines = [line for line in (run.stdout + run.stderr).splitlines()
             if line.startswith(("E ", "FAILED", "1 failed", "1 passed"))]
    print(title)
    print(f"  test: {test.split('::')[1]}")
    print(f"  exit: {run.returncode}")
    for line in lines[:3]:
        print(f"  {line.strip()[:170]}")
    BAT.write_text(original)
    restored = sha(BAT) == before
    print(f"  reverted, sha256 back to {sha(BAT)[:16]}: {restored}")
    ok = run.returncode == 1 and restored
    print(f"  verdict: {'RED as required' if ok else 'NOT PROVEN'}\n")
    bad += 0 if ok else 1
print("plants that did not bite:", bad)
sys.exit(1 if bad else 0)
