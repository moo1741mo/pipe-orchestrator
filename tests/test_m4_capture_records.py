"""A capture record is only written when the producer actually started.

Thirty-one records in docs/m4/evidence were captures of bwrap failing to create a namespace, filed as
producer evidence: exit 1 from a tool that never launched and exit 1 from a tool that ran and failed are the
same number. The launch marker is set from the launch, and the writer refuses a record without it, so the
failure lands where the record is made rather than where it is read.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from pipe import gate_sandbox

ROOT = Path(__file__).resolve().parents[1]
PLANTS = ROOT / 'fixtures/m4/plants'


def _capture_module():
    path = ROOT / 'scripts' / 'm4_capture_gate.py'
    spec = importlib.util.spec_from_file_location('m4_capture_gate_under_test', path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_planted_launcher_failure_is_refused_rather_than_filed(tmp_path, monkeypatch):
    """The launcher cannot start at all, which is the shape the thirty-one records had."""
    module = _capture_module()
    monkeypatch.setattr(gate_sandbox, 'require_launcher', lambda: '/nonexistent/bwrap')
    record = module.run('gates/g1_02_testable_criteria.py', ['--prd', '/work/prd.json'],
                        (PLANTS / 'clean/prd.json').read_bytes(), [])
    assert record['producer_started'] == 'sandbox-failed'
    assert record['producer_exit_code'] is None
    with pytest.raises(RuntimeError, match='never started'):
        module.write_record(tmp_path, 'planted-launcher-failure', record)
    assert not (tmp_path / 'planted-launcher-failure.json').exists()


def test_a_missing_producer_is_refused_rather_than_filed(tmp_path):
    """The sandbox starts but the tool it was told to run is not there."""
    module = _capture_module()
    result = gate_sandbox.run(['/usr/bin/not-a-real-tool'], ROOT)
    assert result.start == 'producer-missing'
    record = {'argv': ['/usr/bin/not-a-real-tool'], 'producer_started': result.start,
              'producer_exit_code': result.exit_code, 'timed_out': result.timed_out,
              'stdout': result.stdout, 'stdout_bytes': 0, 'stderr': result.stderr}
    with pytest.raises(RuntimeError, match='never started'):
        module.write_record(tmp_path, 'planted-missing-producer', record)
    assert not (tmp_path / 'planted-missing-producer.json').exists()


def test_a_producer_that_ran_and_failed_is_a_record_not_a_launch_failure(tmp_path):
    """Exit 1 from a producer that started is evidence; the same number without a start is not."""
    module = _capture_module()
    record = module.run('gates/g1_02_testable_criteria.py', ['--prd', '/work/prd.json'],
                        (PLANTS / 'g1_02_untestable_criterion/prd.json').read_bytes(), [])
    assert record['producer_started'] == 'started'
    assert record['producer_exit_code'] == 0, record
    path = module.write_record(tmp_path, 'planted-defect', record)
    written = json.loads(path.read_text())
    assert written['producer_started'] == 'started' and written['stdout_bytes'] > 0


def test_every_committed_capture_carries_a_launch_marker() -> None:
    """The records in the tree all name a start, and none of them is a sandbox failure."""
    records = sorted((ROOT / 'docs/m4/evidence').glob('*.json'))
    assert records, 'no capture records to check'
    for path in records:
        record = json.loads(path.read_text())
        assert record.get('producer_started') == 'started', f'{path.name}: {record.get("producer_started")}'
        assert 'bwrap' not in record['stderr'] and 'No space left' not in record['stderr'], path.name


def test_the_marker_directory_is_private_to_one_run_and_leaves_nothing_behind(tmp_path):
    """The marker mount is a fresh 0700 directory per run, deleted when the run ends."""
    probe = tmp_path / 'probe.py'
    probe.write_text('import json, os, pathlib\n'
                     'print(json.dumps({"mode": oct(os.stat("/marker").st_mode & 0o777),\n'
                     '                  "names": sorted(p.name for p in pathlib.Path("/marker").iterdir())}))\n')
    result = gate_sandbox.run(['/usr/bin/python3', '-I', '-B', f'/work/{probe.name}'], tmp_path)
    assert result.start == 'started' and result.exit_code == 0
    seen = json.loads(result.stdout)
    assert seen['mode'] == '0o700', seen
    assert seen['names'] == ['sandbox', 'started'], seen
    leftovers = list(Path('/tmp').glob('gate-launch-*'))
    assert not [path for path in leftovers if path.is_dir()], leftovers


def test_a_producer_cannot_manufacture_a_started_marker(tmp_path):
    """A producer that removes the guard's markers cannot make the record claim a start it did not earn.

    The guard writes `started` before it execs, so the only process that can create it is the guard. A
    producer that clears the directory can only make the record more conservative: the run is reported as a
    sandbox failure and refused, never filed as a producer result.
    """
    module = _capture_module()
    tamper = tmp_path / 'tamper.py'
    tamper.write_text('import pathlib\n'
                      'for path in pathlib.Path("/marker").iterdir():\n'
                      '    path.unlink()\n'
                      'print("tampered")\n')
    result = gate_sandbox.run(['/usr/bin/python3', '-I', '-B', f'/work/{tamper.name}'], tmp_path)
    assert result.exit_code == 0 and result.stdout.strip() == 'tampered', 'the producer must have run'
    assert result.start == 'sandbox-failed', result.start
    record = {'argv': [], 'producer_started': result.start, 'producer_exit_code': result.exit_code,
              'timed_out': False, 'stdout': result.stdout, 'stdout_bytes': 0, 'stderr': result.stderr}
    with pytest.raises(RuntimeError, match='never started'):
        module.write_record(tmp_path, 'tampered-markers', record)
