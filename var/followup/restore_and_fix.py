"""Restore the file the killed plant left modified, and make the refusal tests fail fast."""
import hashlib
from pathlib import Path

ROOT = Path('/tmp/work/pipe-orchestrator')
bat = ROOT / 'scripts/m1_battery_run.py'
s = bat.read_text()
planted = '        if False and record.get("tree_sha256") != tree["tree_sha256"]:'
restored = '        if record.get("tree_sha256") != tree["tree_sha256"]:'
assert planted in s, "the expected plant is not in the file; check by hand before touching it"
bat.write_text(s.replace(planted, restored))
print("battery restored, sha256", hashlib.sha256(bat.read_bytes()).hexdigest()[:16])
assert "if False and" not in bat.read_text()

t = ROOT / 'tests/test_battery_resume_run.py'
s = t.read_text()
for name in ("test_a_run_from_another_tree_is_not_resumed",
             "test_a_resumed_run_at_another_commit_is_refused",
             "test_a_resumed_run_on_a_dirty_worktree_is_refused"):
    marker = f"def {name}("
    start = s.index(marker)
    body = s.index("    monkeypatch.setattr(battery, \"source_tree\"", start)
    line_end = s.index("\n", s.index("monkeypatch.setattr(battery.sys, \"argv\"", body))
    # insert the fake suite right after the source_tree line's statement
    src_end = s.index("\n", body)
    s = s[:src_end + 1] + "    monkeypatch.setattr(battery.subprocess, \"run\", fake_pytest([]))\n" + s[src_end + 1:]
t.write_text(s)
print("refusal tests now fail fast")
