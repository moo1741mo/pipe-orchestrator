"""Add resume-in-place to the battery: continue an interrupted run directory, never re-running a
measured suite command."""
from pathlib import Path

p = Path('/tmp/work/pipe-orchestrator/scripts/m1_battery_run.py')
s = p.read_text()

# 1. compose a split entry from the steps measured so far
old = '''def run_pytest(run_dir: Path, split: bool = False) -> dict[str, Any]:'''
new = '''def _split_entry(steps: list[dict[str, Any]]) -> dict[str, Any]:
    """The suite record composed from the steps measured so far, each step kept whole."""
    return {
        "command": " ; then ; ".join(step["command"] for step in steps),
        "split": True,
        "commands": steps,
        # the run is red if any command was red, and every code stays in its own step
        "exit_code": next((step["exit_code"] for step in steps if step["exit_code"]), 0),
        "duration_s": round(sum(step["duration_s"] for step in steps), 1),
        "stdout_tail": next((step["stdout_tail"] for step in steps if step["exit_code"]),
                            steps[-1]["stdout_tail"] if steps else ""),
    }


def run_pytest(run_dir: Path, split: bool = False,
               persist: Any = None,
               already: list[dict[str, Any]] | None = None) -> dict[str, Any]:'''
assert old in s
s = s.replace(old, new, 1)

# 2. replace the body of the split branch
old = '''    if not split:
        command = junit_command + coverage_command[3:]
        return _measured(command, run_dir / "pytest.log")
    junit = _measured(junit_command, run_dir / "pytest-junit.log")
    coverage = _measured(coverage_command, run_dir / "pytest-coverage.log")
    return {
        "command": f"{junit['command']} ; then ; {coverage['command']}",
        "split": True,
        "commands": [
            {**junit, "produces": ["junit.xml"]},
            {**coverage, "produces": ["coverage.xml", "coverage.json"]},
        ],
        # the run is red if either command was red, and the record keeps both codes
        "exit_code": junit["exit_code"] or coverage["exit_code"],
        "duration_s": round(junit["duration_s"] + coverage["duration_s"], 1),
        "stdout_tail": (junit if junit["exit_code"] else coverage)["stdout_tail"],
    }
'''
new = '''    if not split:
        entry = _measured(junit_command + coverage_command[3:], run_dir / "pytest.log")
        if persist is not None:
            persist(entry)
        return entry
    steps: list[dict[str, Any]] = list(already or [])
    plan = [(junit_command, ["junit.xml"], "pytest-junit.log"),
            (coverage_command, ["coverage.xml", "coverage.json"], "pytest-coverage.log")]
    for command, produces, log_name in plan:
        # a step already measured in this directory, whose files still hash to what was recorded,
        # is not measured again: that is what lets the suite finish across two invocations
        if any(step.get("produces") == produces for step in steps):
            continue
        entry = _measured(command, run_dir / log_name)
        steps.append({**entry, "produces": produces,
                      "sha256": {name: sha256_file(run_dir / name) for name in produces
                                 if (run_dir / name).is_file()}})
        if persist is not None:
            persist(_split_entry(steps))
    return _split_entry(steps)
'''
assert old in s
s = s.replace(old, new, 1)

# 3. the flag
old = '''    parser.add_argument("--skip-tests", action="store_true",'''
new = '''    parser.add_argument("--resume-run", default=None, metavar="RUN_DIR",
                        help="continue a run directory this battery started and did not finish: "
                             "its record must say interrupted on this same tree, and a suite "
                             "command whose outputs are already recorded and still hash to what was "
                             "recorded is not run again")
    parser.add_argument("--skip-tests", action="store_true",'''
assert old in s
s = s.replace(old, new, 1)

# 4. open the run directory: fresh, or the interrupted one
old = '''    run_dir = run_dir_for(args.label, tree["tree_sha256"])
    run_dir.mkdir(parents=True, exist_ok=False)

    record: dict[str, Any] = {'''
new = '''    resumed = bool(args.resume_run)
    if resumed:
        run_dir = Path(args.resume_run).expanduser().resolve()
        record_path = run_dir / "run.json"
        if not record_path.is_file():
            print(f"REFUSED: --resume-run {args.resume_run} has no run.json, so there is no run to "
                  "continue")
            return 2
        record = json.loads(record_path.read_text(encoding="utf-8"))
        if record.get("status") != "interrupted":
            print(f"REFUSED: --resume-run {args.resume_run} has status "
                  f"{record.get('status')!r}, not 'interrupted'; there is nothing to continue")
            return 2
        if record.get("tree_sha256") != tree["tree_sha256"]:
            print(f"REFUSED: --resume-run {args.resume_run} was measured on tree "
                  f"{record.get('tree_sha256')}, and this tree is {tree['tree_sha256']}; a run is "
                  "continued on the tree it was started on")
            return 2
        if (record.get("tests") or {}).get("split") and not args.split_suite:
            print(f"REFUSED: --resume-run {args.resume_run} was measuring the suite as two "
                  "commands; continue it with --split-suite")
            return 2
        record.setdefault("resumed_at", []).append(
            datetime.now(timezone.utc).isoformat(timespec="seconds"))
        record.setdefault("resumed_argv", []).append(
            [Path(sys.argv[0]).name, *sys.argv[1:]])
        record["status"] = "interrupted"
        (run_dir / "run.json").write_text(json.dumps(record, indent=2) + "\\n", encoding="utf-8")
    else:
        run_dir = run_dir_for(args.label, tree["tree_sha256"])
        run_dir.mkdir(parents=True, exist_ok=False)
        record = {'''
assert old in s
s = s.replace(old, new, 1)

# 5. the fresh record literal is now nested one level deeper
old = '''        "run_id": run_dir.name,
        "label": args.label,
        "tree_sha256": tree["tree_sha256"],
        "tree_definition": tree["definition"],
        "commit": tree["commit"],
        "commit_kind": tree["commit_kind"],
        "working_tree_clean": tree["working_tree_clean"],
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tools": tool_versions(),
        "files": {},
    }
    # The record is written before anything is measured and replaced at the end (D-FOLLOW-2). An
    # attempt killed at the command limit therefore leaves a directory that says what it was and
    # that it was interrupted, instead of a directory with no record at all; the checklist writer
    # refuses such a directory by naming it interrupted, not as another tree's run.
    record["status"] = "interrupted"
    record["argv"] = [Path(sys.argv[0]).name, *sys.argv[1:]]
    (run_dir / "run.json").write_text(json.dumps(record, indent=2) + "\\n", encoding="utf-8")
'''
new = '''            "run_id": run_dir.name,
            "label": args.label,
            "tree_sha256": tree["tree_sha256"],
            "tree_definition": tree["definition"],
            "commit": tree["commit"],
            "commit_kind": tree["commit_kind"],
            "working_tree_clean": tree["working_tree_clean"],
            "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "tools": tool_versions(),
            "files": {},
        }
        # The record is written before anything is measured and replaced at the end (D-FOLLOW-2).
        # An attempt killed at the command limit therefore leaves a directory that says what it was
        # and that it was interrupted, instead of a directory with no record at all; the checklist
        # writer refuses such a directory by naming it interrupted, not as another tree's run.
        record["status"] = "interrupted"
        record["argv"] = [Path(sys.argv[0]).name, *sys.argv[1:]]
        (run_dir / "run.json").write_text(json.dumps(record, indent=2) + "\\n", encoding="utf-8")

    def persist_tests(partial: dict[str, Any]) -> None:
        """Keep what has been measured so far in the record, before the next command starts."""
        record["tests"] = partial
        (run_dir / "run.json").write_text(json.dumps(record, indent=2) + "\\n", encoding="utf-8")
'''
assert old in s
s = s.replace(old, new, 1)

# 6. resume: adopt the steps already measured in this directory
old = '''    else:
        record["tests"] = run_pytest(run_dir, split=args.split_suite)'''
new = '''    else:
        already: list[dict[str, Any]] = []
        if resumed:
            for step in (record.get("tests") or {}).get("commands", []):
                produces = step.get("produces", [])
                recorded = step.get("sha256", {})
                if produces and all((run_dir / name).is_file()
                                    and sha256_file(run_dir / name) == recorded.get(name)
                                    for name in produces):
                    already.append(step)
                else:
                    print(f"note: {produces} no longer match what was recorded, so that command "
                          "runs again")
        record["tests"] = run_pytest(run_dir, split=args.split_suite, persist=persist_tests,
                                     already=already)'''
assert old in s
s = s.replace(old, new, 1)

p.write_text(s)
print("resume-in-place added")
