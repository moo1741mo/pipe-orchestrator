from pathlib import Path

p = Path('/tmp/work/pipe-orchestrator/tests/test_battery_resume_run.py')
s = p.read_text()
old = '''    record: dict[str, Any] = {"run_id": "run", "label": "x", "tree_sha256": tree,
                             "tree_definition": "v2-workflows", "commit": "test",
                             "started_at": "2026-12-08T12:00:00+00:00", "status": status,
                             "files": {}}'''
new = '''    record: dict[str, Any] = {"run_id": "run", "label": "x", "tree_sha256": tree,
                             "tree_definition": "v2-workflows", "commit": "test",
                             "started_at": "2026-12-08T12:00:00+00:00", "status": status,
                             "files": {},
                             "invocations": [{"started_at": "2026-12-08T12:00:00+00:00",
                                              "argv": ["m1_battery_run.py"], "commands": []}]}'''
assert old in s
s = s.replace(old, new, 1)
old = '''    (run / "run.json").write_text(json.dumps(record, indent=2) + "\\n", encoding="utf-8")
    return run'''
new = '''    if split and with_junit:
        record["invocations"][0]["commands"] = ["pytest --junitxml=junit.xml"]
    (run / "run.json").write_text(json.dumps(record, indent=2) + "\\n", encoding="utf-8")
    return run'''
assert old in s
s = s.replace(old, new, 1)
p.write_text(s)
print("fixture updated")
