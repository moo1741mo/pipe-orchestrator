"""The hand-written validator declares what it implements and refuses what it does not."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / 'schemas/prd.schema.json'
PRD = ROOT / 'fixtures/stubs/requirements/files/prd.json'

# Field names the schema declares under "properties"; they are not keywords and the declaration
# check must not treat them as undeclared ones.
FIELD_NAMES = {
    'project', 'stack', 'roles', 'permissions', 'stories', 'entities', 'nfrs', 'non_goals',
    'assumptions', 'open_questions', 'feasibility', 'risks', 'name', 'summary', 'frontend',
    'backend', 'actions', 'role', 'entity', 'id', 'story', 'criteria', 'pii', 'retention', 'text',
    'owner', 'question', 'answer', 'flag', 'risk', 'mitigation',
}


def _producer():
    spec = importlib.util.spec_from_file_location('_g1_01', ROOT / 'gates/g1_01_prd_schema.py')
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _schema_keys(node, out: set[str]) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            out.add(key)
            _schema_keys(value, out)
    elif isinstance(node, list):
        for item in node:
            _schema_keys(item, out)


def test_the_committed_schema_uses_only_declared_keywords():
    """The declaration cannot drift from the schema it is supposed to cover."""
    producer = _producer()
    used: set[str] = set()
    _schema_keys(json.loads(SCHEMA.read_text(encoding='utf-8')), used)
    undeclared = {key for key in used if key not in producer.KEYWORDS and key not in FIELD_NAMES}
    assert undeclared == set(), f'committed schema uses undeclared keywords: {sorted(undeclared)}'


def test_a_schema_with_an_unsupported_keyword_is_refused_before_any_instance(tmp_path):
    """End to end through the producer's own CLI: no stdout, nonzero exit, the keyword named."""
    schema = json.loads(SCHEMA.read_text(encoding='utf-8'))
    schema['patternProperties'] = {'^x': {'type': 'string'}}
    bad_schema = tmp_path / 'schema.json'
    bad_schema.write_text(json.dumps(schema), encoding='utf-8')
    prd = tmp_path / 'prd.json'
    prd.write_text(PRD.read_text(encoding='utf-8'), encoding='utf-8')
    result = subprocess.run([sys.executable, str(ROOT / 'gates/g1_01_prd_schema.py'),
                             '--prd', str(prd), '--schema', str(bad_schema)],
                            capture_output=True, text=True, check=False)
    assert result.returncode != 0
    assert result.stdout == ''
    assert 'unsupported schema keyword' in result.stderr
    assert 'patternProperties' in result.stderr


def test_an_unsupported_keyword_in_a_nested_subschema_is_also_refused():
    """A keyword the instance never reaches must still be refused, not left unexercised."""
    schema = {'type': 'object', 'properties': {'roles': {'type': 'array', 'uniqueItems': True}}}
    with pytest.raises(SystemExit, match=r'unsupported schema keyword.*uniqueItems'):
        _producer().check_schema(schema)


def test_the_declaration_lists_every_keyword_the_validator_handles():
    producer = _producer()
    declared = producer.declared_keywords()
    assert declared == sorted(producer.KEYWORDS)
    for keyword in ('required', 'properties', 'enum', 'items', 'minItems', 'additionalProperties'):
        assert keyword in declared
