import importlib.util
import json
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('m3_pack_contract', ROOT / 'scripts/m3_pack_contract.py')
pack_contract = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pack_contract)

FIXTURE = Path(__file__).parent / 'fixtures/m3/toy-pack'


def _workspace(root, name, *, exports='["health"]', readme='Toy pack', setting='true'):
    path = root / name
    path.mkdir()
    shutil.copy(FIXTURE / 'tool.py', path / 'tool.py')
    (path / 'app.json').write_text(f'{{"exports":{exports}}}')
    (path / 'README.md').write_text(readme)
    (path / 'config.json').write_text(f'{{"enabled":{setting}}}')
    return path


def test_manifest_refuses_changed_contract_shape(tmp_path):
    manifest = pack_contract.load(FIXTURE / 'manifest.json')
    manifest['contract']['source'] = '../other.json'
    path = tmp_path / 'bad.json'
    path.write_text(json.dumps(manifest))
    with pytest.raises(pack_contract.PackRefused, match='relative basename'):
        pack_contract.load(path)


def test_three_defects_are_detected_and_removing_a_gate_refuses(tmp_path):
    clean = _workspace(tmp_path, 'clean')
    cases = {'contract-check': _workspace(tmp_path, 'wrong-export', exports='[]'),
             'readme-check': _workspace(tmp_path, 'blank-readme', readme=''),
             'config-check': _workspace(tmp_path, 'disabled', setting='false')}
    manifest_file, expected = FIXTURE / 'manifest.json', FIXTURE / 'expected.json'
    result = pack_contract.certify(manifest_file, expected, clean, cases)
    assert set(result['local_certification_cases']) == set(cases)
    assert len({x['fingerprint'] for x in result['local_certification_cases'].values()}) == 3
    manifest = pack_contract.load(manifest_file)
    manifest['gates'].pop()
    missing = tmp_path / 'missing.json'
    missing.write_text(json.dumps(manifest))
    with pytest.raises(pack_contract.PackRefused, match='independent expected gate set'):
        pack_contract.certify(missing, expected, clean, cases)


def test_certification_refuses_when_launcher_is_not_in_runtime_lookup(monkeypatch):
    from pipe import gate_sandbox

    original = shutil.which

    def fake_which(name, *, path=None):
        if name == 'bwrap':
            return '/outside/prefix/bwrap' if path is None else None
        return original(name, path=path)

    monkeypatch.setattr(gate_sandbox.shutil, 'which', fake_which)
    with pytest.raises(pack_contract.PackRefused, match='bubblewrap is required in /usr/bin or /bin'):
        pack_contract.certify(FIXTURE / 'manifest.json', FIXTURE / 'expected.json', FIXTURE, {})
