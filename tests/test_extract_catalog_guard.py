"""The extractor must never downgrade a gate the repository has since implemented."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _extractor():
    spec = importlib.util.spec_from_file_location('_extract_catalog', ROOT / 'scripts/extract_catalog.py')
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_a_planted_downgrade_is_refused_and_the_file_is_untouched(tmp_path):
    """The plant: Appendix B extracts G1-01 at v1 while the catalogue carries v2."""
    path = tmp_path / 'catalog.json'
    path.write_text(json.dumps({'gates': [{'id': 'G1-01', 'version': 2},
                                          {'id': 'G1-02', 'version': 1}]}), encoding='utf-8')
    before = path.read_bytes()
    extracted = [{'id': 'G1-01', 'version': 1}, {'id': 'G1-02', 'version': 1}]
    with pytest.raises(SystemExit, match=r'G1-01 \(catalogue v2 > extracted v1\)'):
        _extractor().refuse_downgrades(path, extracted)
    assert path.read_bytes() == before


def test_the_real_catalogue_refuses_the_g1_01_downgrade_the_extractor_would_perform():
    """Against the committed catalogue: G1-01 is v2 and Appendix B still says v1."""
    catalog = json.loads((ROOT / 'fixtures/catalog.json').read_text(encoding='utf-8'))
    gates = [dict(gate) for gate in catalog['gates']]
    for gate in gates:
        if gate['id'] == 'G1-01':
            gate['version'] = 1
    with pytest.raises(SystemExit, match='G1-01'):
        _extractor().refuse_downgrades(ROOT / 'fixtures/catalog.json', gates)


def test_a_same_or_higher_extraction_is_allowed(tmp_path):
    path = tmp_path / 'catalog.json'
    path.write_text(json.dumps({'gates': [{'id': 'G1-01', 'version': 2}]}), encoding='utf-8')
    _extractor().refuse_downgrades(path, [{'id': 'G1-01', 'version': 2}])
    _extractor().refuse_downgrades(path, [{'id': 'G1-01', 'version': 3}])
    _extractor().refuse_downgrades(path, [{'id': 'G9-99', 'version': 1}])
