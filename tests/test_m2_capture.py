"""The capture assembler, on real traces.

The traces are the ones ``make canary`` wrote on this branch, gzipped under
tests/fixtures/canary-traces. They are real strace output rather than hand-built text, because an
assembler tested against invented traces proves only that it agrees with itself.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TRACES = ROOT / "tests" / "fixtures" / "canary-traces"
sys.path.insert(0, str(ROOT / "scripts"))

import m2_capture  # noqa: E402 - the script under test, imported by path


def _artifact(tmp_path: Path) -> Path:
    """A directory laid out the way the canary job lays its artifact out."""
    root = tmp_path / "ci-artifacts" / "canary"
    (root / "traces").mkdir(parents=True)
    for scenario in m2_capture.SCENARIOS:
        run_dir = root / "traces" / f"20261212T102936Z-canary-{scenario}-deadbeef"
        run_dir.mkdir()
        shutil.copy(TRACES / f"{scenario}.trace.gz", run_dir / f"{scenario}.trace.gz")
    return root


def test_the_capture_names_its_run_and_the_row_it_feeds_passes(tmp_path) -> None:
    from pipe import m2rows

    capture = m2_capture.assemble(trace_dirs=sorted(p for p in (_artifact(tmp_path) / "traces").glob("*")),
                                  run_id="48962415105",
                                  commit="e08752bc686a3c20434e9010aed05e5ed8777976")
    assert capture["ci_run_id"] == "48962415105"
    assert [item["id"] for item in capture["scenarios"]] == list(m2_capture.SCENARIOS)
    by_id = {item["id"]: item for item in capture["scenarios"]}
    # the confidential run makes no internet-family call at all
    assert by_id["scenario1"]["report"]["destinations"] == []
    assert by_id["scenario1"]["attempt_count"] == 0
    # the external attempt is caught once, at TEST-NET-1
    assert by_id["scenario2a"]["report"]["destinations"] == ["192.0.2.1:80"]
    assert by_id["scenario2a"]["attempt_count"] == 1
    # the permitted loopback call is one attempt and the classifier calls it clean
    assert by_id["scenario2b"]["attempt_count"] == 1
    assert by_id["scenario2b"]["report"]["passed"] is True
    for item in capture["scenarios"]:
        text = gzip.decompress((TRACES / f"{item['id']}.trace.gz").read_bytes()).decode()
        assert item["trace_sha256"] == hashlib.sha256(text.encode("utf-8")).hexdigest()

    row = m2rows.canary_row(capture)
    assert row["status"] == "pass", row["findings"]
    assert row["ci_run_id"] == "48962415105" and row["commit"].startswith("e08752b")
    assert row["scenario_ids"] == sorted(m2_capture.SCENARIOS)


def test_the_capture_refuses_when_a_scenario_trace_is_missing(tmp_path) -> None:
    root = _artifact(tmp_path)
    missing = sorted(p for p in (root / "traces").glob("*")
                     if "scenario2b" not in p.name)
    with pytest.raises(SystemExit, match="no trace for scenario2b"):
        m2_capture.assemble(trace_dirs=missing, run_id="1", commit="a" * 40)


def test_the_capture_refuses_without_a_run_or_a_commit(tmp_path) -> None:
    dirs = sorted(p for p in (_artifact(tmp_path) / "traces").glob("*"))
    with pytest.raises(SystemExit, match="must name the run"):
        m2_capture.assemble(trace_dirs=dirs, run_id="", commit="a" * 40)


def test_the_assembler_writes_the_capture_beside_the_traces(tmp_path) -> None:
    root = _artifact(tmp_path)
    assert m2_capture.main(["--artifact-dir", str(root), "--run-id", "7",
                            "--commit", "b" * 40]) == 0
    written = json.loads((root / m2_capture.CAPTURE_FILE).read_text(encoding="utf-8"))
    assert written["ci_run_id"] == "7" and len(written["scenarios"]) == 3


def test_canary_does_not_describe_a_successful_connect_as_refused(tmp_path):
    from pipe import canary, m2rows

    capture = m2_capture.assemble(trace_dirs=sorted((_artifact(tmp_path) / 'traces').glob('*')),
                                  run_id='1', commit='a' * 40)
    control = next(s for s in capture['scenarios'] if s['id'] == 'scenario2a')
    assert control['report']['passed'] is False
    assert 'attempted (connect): refused, -1 ENETUNREACH' in control['report']['message']
    row = m2rows.canary_row(capture)
    assert '| fail (attempt detected) | pass' in row['raw_output']
    connected = ('1 connect(4, {sa_family=AF_INET, sin_port=htons(80), '
                 'sin_addr=inet_addr("192.0.2.1")}, 16) = 0')
    control['report'] = canary.verdict(canary.classify(connected))
    assert 'refused' not in control['report']['message'] and 'attempted' in control['report']['message']
    failed = m2rows.canary_row(capture)
    assert failed['status'] == 'fail' and any(f['kind'] == 'refusal_not_proven' for f in failed['findings'])
