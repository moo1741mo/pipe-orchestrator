"""Every plant for this leg, against the code as it now stands: each must make its test red.

The plants differ in content but not always in size, so a bytecode cache keyed by (mtime, size) can
hand pytest the previous plant; the cache is cleared and no bytecode is written, so each plant is
measured as it stands.
"""
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path('/tmp/work/pipe-orchestrator')
BAT = ROOT / 'scripts/m1_battery_run.py'
EVI = ROOT / 'scripts/m1_checklist_evidence.py'
T = "tests/test_battery_run.py::"
S = "tests/test_battery_split_suite.py::"

PLANTS = [
    ("A1 D-FOLLOW-1: the resume path is used as given, not resolved", BAT,
     [("    prior_dirs = [Path(raw).expanduser().resolve() for raw in (resume_from or [])]",
       "    prior_dirs = list(resume_from or [])"),
      ('        for candidate in sorted(prior.glob(f"mutation-{module}-shard-*")):',
       '        for candidate in sorted(Path(prior).glob(f"mutation-{module}-shard-*")):')],
     T + "test_a_relative_resume_path_reuses_the_same_shards_as_the_absolute_one"),
    ("A2 a resume path outside the repository is not refused", BAT,
     [('        if path != ROOT and ROOT not in path.parents:\n'
       '            print(f"REFUSED: --resume-from {raw} resolves to {path}, which is outside the "\n'
       '                  f"repository at {ROOT}; a prior run is named inside the repository, and the "\n'
       '                  "shard records this run writes are named the same way")\n'
       '            return 2\n', '')],
     T + "test_a_resume_path_outside_the_repository_is_refused_before_anything_is_measured"),
    ("A3 a resume path that is not a directory is not refused", BAT,
     [('        if not path.is_dir():\n'
       '            print(f"REFUSED: --resume-from {raw} is not a directory ({path})")\n'
       '            return 2\n', '')],
     T + "test_a_resume_path_that_is_not_a_directory_is_refused"),
    ("B1 D-FOLLOW-2: no record written before measuring", BAT,
     [('        record["status"] = "interrupted"\n'
       '        record["argv"] = [Path(sys.argv[0]).name, *sys.argv[1:]]\n'
       '        record["invocations"] = [{\n'
       '            "started_at": record["started_at"],\n'
       '            "argv": record["argv"],\n'
       '            "commands": [],\n'
       '        }]\n'
       '        (run_dir / "run.json").write_text(json.dumps(record, indent=2) + "\\n", encoding="utf-8")\n',
       '')],
     T + "test_a_killed_attempt_leaves_a_record_that_says_it_was_interrupted"),
    ("B2 D-FOLLOW-2: the finished record keeps saying interrupted", BAT,
     [('    record["status"] = "complete"', '    record["status"] = "interrupted"')],
     T + "test_a_finished_attempt_replaces_the_interrupted_record_with_a_complete_one"),
    ("B3 D-FOLLOW-2: the writer does not name an interrupted attempt", EVI,
     [('    if record.get("status") == "interrupted":\n'
       '        raise RunRefused(\n'
       '            f"the run at {run_dir.name} was interrupted before it finished: its record says "\n'
       '            f"status \'interrupted\' and it started at {record.get(\'started_at\')}. It measured "\n'
       '            "nothing to completion, so none of its numbers are quoted")\n', '')],
     T + "test_the_writer_names_an_interrupted_attempt_as_interrupted"),
    ("C1 the coverage command loses its coverage flags (reduced coverage)", BAT,
     [('        "--cov=pipe",\n        f"--cov-report=xml:{run_dir / \'coverage.xml\'}",\n'
       '        f"--cov-report=json:{run_dir / \'coverage.json\'}",\n'
       '        "--cov-report=term-missing",\n', '')],
     S + "test_the_split_suite_records_both_commands_and_which_file_each_produced"),
    ("C2 the split record summarises the exit code from the first command only", BAT,
     [('        "exit_code": next((step["exit_code"] for step in steps if step["exit_code"]), 0),',
       '        "exit_code": steps[0]["exit_code"] if steps else 0,')],
     S + "test_a_red_second_command_makes_the_split_suite_red_and_names_it"),
    ("C3 a marker filter added to one suite command", BAT,
     [('        sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",\n'
       '        f"--junitxml={run_dir / \'junit.xml\'}",\n',
       '        sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-m", "not slow",\n'
       '        f"--junitxml={run_dir / \'junit.xml\'}",\n')],
     S + "test_both_commands_select_exactly_the_same_tests"),
]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


originals = {path: path.read_text() for path in (BAT, EVI)}
before = {path: sha(path) for path in originals}
print("PLANT-PROOF LOG, the whole leg, against the code as it stands, 2026-12-08")
for path in originals:
    print(f"  {path.name} sha256 {before[path][:16]}")
print()
bad = 0
for title, path, swaps, test in PLANTS:
    text = originals[path]
    for old, new in swaps:
        assert old in text, (title, old[:70])
        text = text.replace(old, new)
    path.write_text(text)
    shutil.rmtree(ROOT / "scripts" / "__pycache__", ignore_errors=True)
    run = subprocess.run([sys.executable, "-m", "pytest", test, "-q"], cwd=ROOT,
                         capture_output=True, text=True,
                         env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    lines = [line for line in (run.stdout + run.stderr).splitlines()
             if line.startswith(("E ", "FAILED", "1 failed", "1 passed"))]
    print(title)
    print(f"  test: {test.split('::')[1]}")
    print(f"  exit: {run.returncode}")
    for line in lines[:3]:
        print(f"  {line.strip()[:170]}")
    path.write_text(originals[path])
    restored = sha(path) == before[path]
    print(f"  reverted, sha256 back to {sha(path)[:16]}: {restored}")
    ok = run.returncode == 1 and restored
    print(f"  verdict: {'RED as required' if ok else 'NOT PROVEN'}\n")
    bad += 0 if ok else 1
print("plants that did not bite:", bad)
sys.exit(1 if bad else 0)
