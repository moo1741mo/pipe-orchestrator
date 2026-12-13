from pathlib import Path

import pytest

from pipe import gate_parsers


def test_sarif_is_fixture_only_and_line_motion_keeps_fingerprint():
    text = (Path(__file__).parent / 'fixtures/m3/example.sarif').read_text(encoding='utf-8')
    first, = gate_parsers.parse('sarif', text)
    moved, = gate_parsers.parse('sarif', text.replace('"startLine":8', '"startLine":27'))
    assert first['location'] == 'example.py:8:2'
    assert moved['location'] == 'example.py:27:2'
    assert first['severity'] == 'minor' and moved['fingerprint'] == first['fingerprint']


def test_junit_and_json_severity_mapping_and_skip_handling():
    rows = gate_parsers.parse('junit', '<testsuite><testcase name="broken"><error message="crash"/>'
                              '</testcase><testcase name="skip"><skipped/></testcase></testsuite>')
    assert [(r['severity'], r['location']) for r in rows] == [('blocker', 'broken')]
    skipped = gate_parsers.parse_report('junit', '<testsuite><testcase name="skip"><skipped/>'
                                                 '</testcase></testsuite>')
    assert skipped.findings == [] and skipped.skipped == 1 and skipped.executed == 0
    item, = gate_parsers.parse('json', '{"findings":[{"rule_id":"R","location":"file.py:4",'
                              '"severity":"warning","message":"example"}]}')
    assert item['severity'] == 'minor' and len(item['fingerprint']) == 32


@pytest.mark.parametrize(('kind', 'text'), [('sarif', '{"version":"2.1.0","runs":[]}'), ('json', '{}'),
                                            ('junit', '<testsuites/>'), ('junit', '<!DOCTYPE testsuite>')])
def test_malformed_or_ambiguous_output_is_not_zero_findings(kind, text):
    with pytest.raises(gate_parsers.ParseError):
        gate_parsers.parse(kind, text)


def test_real_pytest_producer_emits_junit_that_normalizes(tmp_path):
    import subprocess
    import sys

    (tmp_path / 'test_probe.py').write_text(
        'import pytest\n'
        'def test_control():\n    assert False, "planted diagnostic"\n'
        '@pytest.mark.xfail(reason="expected")\ndef test_expected():\n    assert False\n'
        '@pytest.mark.skip(reason="skipped")\ndef test_skipped():\n    pass\n')
    result = subprocess.run([sys.executable, '-m', 'pytest', '-q', '--junitxml', 'out.xml', 'test_probe.py'],
                            cwd=tmp_path, capture_output=True, check=False)
    assert result.returncode == 1, result.stderr
    report = gate_parsers.parse_report('junit', (tmp_path / 'out.xml').read_text())
    assert (report.executed, report.skipped, report.xfail) == (2, 1, 1)
    finding, = report.findings
    assert finding['rule_id'] == 'junit.failure' and 'planted diagnostic' in finding['message']


def test_sarif_fixture_only_refuses_the_moment_the_catalog_declares_a_producer():
    from pipe import pack_gates, pack_manifest

    assert pack_gates.sarif_evidence_mode({'junit-check': 'junit'}, set()) == 'fixture-only'
    with pytest.raises(pack_manifest.PackRefused, match='native producer evidence required for code-check'):
        pack_gates.sarif_evidence_mode({'code-check': 'sarif'}, set())
