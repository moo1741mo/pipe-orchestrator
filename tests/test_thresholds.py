"""The threshold checker fails below its threshold (round-3 gate gap).

A threshold gate that cannot fail is not a gate. These tests drive
``scripts/check_threshold.py`` directly: the same command the two coverage gates run.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "scripts" / "check_threshold.py"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(CHECKER), *args], capture_output=True, text=True)


def test_the_threshold_checker_fails_at_89_percent():
    done = run("--percent", "89", "--min", "90")
    assert done.returncode == 1, done.stdout
    assert "FAIL" in done.stdout and "below the 90% threshold" in done.stdout


def test_the_threshold_checker_passes_at_the_threshold():
    done = run("--percent", "90", "--min", "90")
    assert done.returncode == 0, done.stdout
    assert "PASS" in done.stdout


def test_a_module_with_no_measurement_fails():
    done = run("--coverage-xml", "/nonexistent/coverage.xml", "--module", "state.py", "--min", "90")
    assert done.returncode == 1
    assert "no coverage" in (done.stdout + done.stderr)


def test_the_checker_reads_a_real_coverage_report(tmp_path):
    report = tmp_path / "coverage.xml"
    report.write_text(
        '<?xml version="1.0" ?><coverage><packages><package><classes>'
        '<class name="pipe.state" filename="src/pipe/state.py" line-rate="0.89" branch-rate="1"/>'
        '<class name="pipe.invalidation" filename="src/pipe/invalidation.py" line-rate="0.96" branch-rate="1"/>'
        '</classes></package></packages></coverage>\n'
    )
    below = run("--coverage-xml", str(report), "--module", "state.py", "--min", "90")
    above = run("--coverage-xml", str(report), "--module", "invalidation.py", "--min", "90")
    assert below.returncode == 1 and "89%" in below.stdout
    assert above.returncode == 0 and "96%" in above.stdout
