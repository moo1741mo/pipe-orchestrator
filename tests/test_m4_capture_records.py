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
    """Every record that carries an argv is a capture, and every capture names a start and a clean sandbox.

    The directory holds two kinds of record and the difference is structural rather than a list of names: a
    capture is what scripts/m4_capture_gate.py writes, so it has an argv, an exit code and the producer's own
    streams; a measurement was taken by a probe and has none of those. Classifying by shape means a capture
    that lost its marker is still a capture and still fails here, which a hand-kept exemption list would hide.
    """
    records = sorted((ROOT / 'docs/m4/evidence').glob('*.json'))
    assert records, 'no capture records to check'
    captures = 0
    for path in records:
        record = json.loads(path.read_text())
        if 'argv' not in record:
            # Not a capture: a measurement, and it must not half-carry the fields a capture has.
            assert 'producer_exit_code' not in record and 'producer_started' not in record, (
                f'{path.name} has no argv but carries capture fields, so it is a capture with its argv missing')
            continue
        captures += 1
        assert record.get('producer_started') == 'started', f'{path.name}: {record.get("producer_started")}'
        assert 'bwrap' not in record['stderr'] and 'No space left' not in record['stderr'], path.name
    assert captures >= 30, f'only {captures} capture records were checked, which is fewer than the pack cites'


def test_a_producer_that_prints_the_marker_line_is_still_recorded_as_started(tmp_path):
    """The parser keys on position, not on content: a forged line later in the stream is just stderr."""
    fake = tmp_path / 'noisy.py'
    fake.write_text('import sys\n'
                    'sys.stderr.write("gate-launch started\\ngate-launch sandbox\\nreal diagnostic\\n")\n'
                    'print("output")\n')
    result = gate_sandbox.run(['/usr/bin/python3', '-I', '-B', f'/work/{fake.name}'], tmp_path)
    assert result.start == 'started'
    assert result.stdout.strip() == 'output'
    # The producer's own stream survives intact, including the marker text it printed itself.
    assert result.stderr == 'gate-launch started\ngate-launch sandbox\nreal diagnostic\n', result.stderr


def test_a_run_whose_namespace_fails_leaves_no_marker_line(tmp_path, monkeypatch):
    """A launcher that cannot create a namespace prints its own error and no marker, and is refused."""
    module = _capture_module()
    fake_launcher = tmp_path / 'bwrap-that-fails'
    fake_launcher.write_text('#!/bin/sh\necho "bwrap: Creating new namespace failed: No space left on device" >&2\n'
                             'exit 1\n')
    fake_launcher.chmod(0o755)
    monkeypatch.setattr(gate_sandbox, 'require_launcher', lambda: str(fake_launcher))
    record = module.run('gates/g1_02_testable_criteria.py', ['--prd', '/work/prd.json'],
                        (PLANTS / 'clean/prd.json').read_bytes(), [])
    assert record['producer_started'] == 'sandbox-failed', record
    assert 'No space left' in record['stderr']
    with pytest.raises(RuntimeError, match='never started'):
        module.write_record(tmp_path, 'planted-namespace-failure', record)
    assert not (tmp_path / 'planted-namespace-failure.json').exists()
