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


def test_parser_receipt_hashes_catalog_and_refuses_declared_sarif(tmp_path, monkeypatch):
    import hashlib
    import json

    from pipe import pack_gates, pack_manifest, paths

    source = paths.fixtures_dir() / 'catalog.json'
    receipt = pack_gates.catalog_parser_receipt()
    assert receipt == {'catalog_sha256': hashlib.sha256(source.read_bytes()).hexdigest(), 'SARIF': 'fixture-only'}
    plant = json.loads(source.read_bytes())
    gate = plant['gates'][0]
    gate['parser'] = 'sarif'
    (tmp_path / 'catalog.json').write_text(json.dumps(plant))
    monkeypatch.setattr(paths, 'fixtures_dir', lambda: tmp_path)
    with pytest.raises(pack_manifest.PackRefused, match='native producer evidence required'):
        pack_gates.catalog_parser_receipt()


@pytest.mark.parametrize(('kind', 'relative', 'severity'), [
    ('sarif', 'example.sarif', 'minor'), ('junit', 'parsers/example.xml', 'major'),
    ('json', 'parsers/example.json', 'minor'),
])
def test_parser_fixture_cardinality_and_malformed_evidence(kind, relative, severity, m3_evidence, monkeypatch):
    import hashlib
    import json
    import xml.etree.ElementTree as e_tree

    data = (Path(__file__).parent / 'fixtures/m3' / relative).read_bytes()
    text = data.decode()
    if kind == 'sarif':
        expected = sum(len(r['results']) for r in json.loads(text)['runs'])
    elif kind == 'junit':
        expected = len(e_tree.fromstring(text).findall('.//failure'))
    else:
        expected = len(json.loads(text)['findings'])
    checked = gate_parsers.parse_report(kind, text).findings
    assert len(checked) == expected == 1
    assert all(x['severity'] == severity and len(x['fingerprint']) == 32 for x in checked)
    with pytest.raises(gate_parsers.ParseError) as refusal:
        gate_parsers.parse_report(kind, text[:len(text) // 2])

    def assert_no_drop():
        output = gate_parsers.parse_report(kind, text)
        if len(output.findings) != expected:
            raise ValueError('fixture findings were silently dropped')

    assert_no_drop()
    with monkeypatch.context() as m:
        m.setattr(gate_parsers, 'parse_report', lambda *_: gate_parsers.Parsed([]))
        with pytest.raises(ValueError, match='silently dropped'):
            assert_no_drop()
    m3_evidence('parsers', {'format': kind, 'fixture_sha256': hashlib.sha256(data).hexdigest(),
                           'findings_in': expected, 'findings_out': checked, 'malformed': str(refusal.value),
                           'coverage': 'fixture-only' if kind == 'sarif' else 'fixture plus named producer test'})
