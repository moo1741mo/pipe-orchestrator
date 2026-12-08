"""Tighten resume-in-place: tree identity across invocations, and an invocation record."""
from pathlib import Path

p = Path('/tmp/work/pipe-orchestrator/scripts/m1_battery_run.py')
s = p.read_text()

# 1. run_pytest tags each measured step with the invocation that measured it
old = '''def run_pytest(run_dir: Path, split: bool = False,
               persist: Any = None,
               already: list[dict[str, Any]] | None = None) -> dict[str, Any]:'''
new = '''def run_pytest(run_dir: Path, split: bool = False,
               persist: Any = None,
               already: list[dict[str, Any]] | None = None,
               invocation: int = 0) -> dict[str, Any]:'''
assert old in s
s = s.replace(old, new, 1)

old = '''        steps.append({**entry, "produces": produces,
                      "sha256": {name: sha256_file(run_dir / name) for name in produces
                                 if (run_dir / name).is_file()}})'''
new = '''        steps.append({**entry, "produces": produces, "invocation": invocation,
                      "sha256": {name: sha256_file(run_dir / name) for name in produces
                                 if (run_dir / name).is_file()}})'''
assert old in s
s = s.replace(old, new, 1)

# 2. tree identity across invocations, by name
old = '''        if record.get("tree_sha256") != tree["tree_sha256"]:
            print(f"REFUSED: --resume-run {args.resume_run} was measured on tree "
                  f"{record.get('tree_sha256')}, and this tree is {tree['tree_sha256']}; a run is "
                  "continued on the tree it was started on")
            return 2'''
new = '''        if record.get("tree_sha256") != tree["tree_sha256"]:
            print(f"REFUSED: --resume-run {args.resume_run} was measured on tree "
                  f"{record.get('tree_sha256')}, and this tree is {tree['tree_sha256']}; a run is "
                  "continued on the tree it was started on")
            return 2
        if record.get("commit") != tree["commit"]:
            print(f"REFUSED: --resume-run {args.resume_run} was started at commit "
                  f"{record.get('commit')}, and this tree is at {tree['commit']}; a run is "
                  "continued on the commit it was started on")
            return 2
        if not tree["working_tree_clean"]:
            print("REFUSED: this tree has uncommitted changes, so it is not the tree the run "
                  "started on whatever its hash says; commit or discard them first")
            return 2'''
assert old in s
s = s.replace(old, new, 1)

# 3. the invocation record
old = '''        record.setdefault("resumed_at", []).append(
            datetime.now(timezone.utc).isoformat(timespec="seconds"))
        record.setdefault("resumed_argv", []).append(
            [Path(sys.argv[0]).name, *sys.argv[1:]])
        record["status"] = "interrupted"'''
new = '''        # every invocation is named: when it started, what it was asked to do, and (written when it
        # ends) when it finished; the steps it measured are tagged with its index
        record.setdefault("invocations", []).append({
            "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "argv": [Path(sys.argv[0]).name, *sys.argv[1:]],
            "commands": [],
        })
        record["status"] = "interrupted"'''
assert old in s
s = s.replace(old, new, 1)

old = '''        record["status"] = "interrupted"
        record["argv"] = [Path(sys.argv[0]).name, *sys.argv[1:]]
        (run_dir / "run.json").write_text(json.dumps(record, indent=2) + "\\n", encoding="utf-8")

    def persist_tests(partial: dict[str, Any]) -> None:
        """Keep what has been measured so far in the record, before the next command starts."""
        record["tests"] = partial
        (run_dir / "run.json").write_text(json.dumps(record, indent=2) + "\\n", encoding="utf-8")'''
new = '''        record["status"] = "interrupted"
        record["argv"] = [Path(sys.argv[0]).name, *sys.argv[1:]]
        record["invocations"] = [{
            "started_at": record["started_at"],
            "argv": record["argv"],
            "commands": [],
        }]
        (run_dir / "run.json").write_text(json.dumps(record, indent=2) + "\\n", encoding="utf-8")

    invocation_index = len(record.get("invocations", [])) - 1

    def persist_tests(partial: dict[str, Any]) -> None:
        """Keep what has been measured so far in the record, before the next command starts."""
        record["tests"] = partial
        steps = partial.get("commands")
        record["invocations"][invocation_index]["commands"] = (
            [step["command"] for step in steps
             if step.get("invocation") == invocation_index] if steps else [partial.get("command")])
        (run_dir / "run.json").write_text(json.dumps(record, indent=2) + "\\n", encoding="utf-8")'''
assert old in s
s = s.replace(old, new, 1)

old = '''        record["tests"] = run_pytest(run_dir, split=args.split_suite, persist=persist_tests,
                                     already=already)'''
new = '''        record["tests"] = run_pytest(run_dir, split=args.split_suite, persist=persist_tests,
                                     already=already, invocation=invocation_index)'''
assert old in s
s = s.replace(old, new, 1)

# 4. close the invocation when the run finishes
old = '''    record["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    record["status"] = "complete"'''
new = '''    record["finished_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    record["invocations"][-1]["finished_at"] = record["finished_at"]
    record["status"] = "complete"'''
assert old in s
s = s.replace(old, new, 1)

p.write_text(s)
print("tree identity and invocation record added")
