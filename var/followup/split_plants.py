"""Plant-prove the split-suite tests: each plant must make its test red, then be reverted byte for byte."""
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path('/tmp/work/pipe-orchestrator')
BAT = ROOT / 'scripts/m1_battery_run.py'

PLANTS = [
    ("P7 the coverage command loses its coverage flags (reduced coverage)",
     [('        "--cov=pipe",\n        f"--cov-report=xml:{run_dir / \'coverage.xml\'}",\n'
       '        f"--cov-report=json:{run_dir / \'coverage.json\'}",\n'
       '        "--cov-report=term-missing",\n', '')],
     "tests/test_battery_split_suite.py::test_the_split_suite_records_both_commands_and_which_file_each_produced"),
    ("P8 the split record summarises one command's exit code from the other",
     [('        "exit_code": junit["exit_code"] or coverage["exit_code"],',
       '        "exit_code": junit["exit_code"],')],
     "tests/test_battery_split_suite.py::test_a_red_second_command_makes_the_split_suite_red_and_names_it"),
    ("P9 both commands get a test selection (a marker filter added to one of them)",
     [('        sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",\n'
       '        f"--junitxml={run_dir / \'junit.xml\'}",\n',
       '        sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-m", "not slow",\n'
       '        f"--junitxml={run_dir / \'junit.xml\'}",\n')],
     "tests/test_battery_split_suite.py::test_both_commands_select_exactly_the_same_tests"),
]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


original = BAT.read_text()
before = sha(BAT)
print("PLANT-PROOF LOG, the split suite, 2026-12-08")
print(f"sha256 before the plants: {before[:16]}\n")
bad = 0
for title, swaps, test in PLANTS:
    text = original
    for old, new in swaps:
        assert old in text, (title, old[:70])
        text = text.replace(old, new)
    BAT.write_text(text)
    run = subprocess.run([sys.executable, "-m", "pytest", test, "-q"], cwd=ROOT,
                         capture_output=True, text=True)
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
