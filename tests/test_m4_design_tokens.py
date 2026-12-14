"""The design tokens' contrast is computed, and the matrix on disk is the computation's own output.

The empty-pass boundary in M4-DESIGN-SYSTEM says a contrast table that lists pairs without computed
ratios is a claim rather than evidence, and so is a state manifest nothing checks. These tests cover the
first half: the ratios are computed from the token file by `scripts/contrast_matrix.py`, the committed
matrix is byte-identical to a fresh computation, and a single token change moves a ratio across its
threshold and is named with its measured value.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOKENS = ROOT / 'design/tokens.json'
MATRIX = ROOT / 'design/contrast-matrix.json'
PLANT = ROOT / 'fixtures/m4/design/contrast_below/tokens.json'


def _module():
    spec = importlib.util.spec_from_file_location('contrast_matrix', ROOT / 'scripts/contrast_matrix.py')
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_formula_is_wcag_22():
    """Black on white is 21:1 and a colour against itself is 1:1, by the formula rather than by a table."""
    module = _module()
    assert round(module.ratio('#000000', '#FFFFFF'), 2) == 21.0
    assert round(module.ratio('#1A56DB', '#1A56DB'), 2) == 1.0


def test_the_committed_matrix_is_what_the_tokens_compute_to():
    module = _module()
    tokens = json.loads(TOKENS.read_text(encoding='utf-8'))
    computed, failures = module.build(tokens)
    committed = json.loads(MATRIX.read_text(encoding='utf-8'))
    assert computed == committed, 'design/contrast-matrix.json is stale: regenerate it from the tokens'
    assert failures == []


def test_every_pair_meets_its_threshold_and_says_which_components_use_it():
    matrix = json.loads(MATRIX.read_text(encoding='utf-8'))
    assert len(matrix['pairs']) == 15
    assert [row['id'] for row in matrix['pairs'] if not row['passes']] == []
    assert all(row['used_by'] for row in matrix['pairs']), 'a pair nothing uses is a pair to delete'
    assert {row['usage'] for row in matrix['pairs']} == {'body', 'large', 'ui'}


def test_one_token_change_puts_a_named_pair_below_its_threshold():
    """The plant: a computed ratio, the pair it belongs to, and the threshold it misses."""
    module = _module()
    tokens = json.loads(PLANT.read_text(encoding='utf-8'))
    matrix, failures = module.build(tokens)
    assert [row['id'] for row in failures] == ['secondary-on-base']
    failure = failures[0]
    assert failure['ratio'] == 3.11, failure
    assert failure['threshold'] == 4.5
    assert failure['usage'] == 'body'
    assert matrix['failures'] == ['secondary-on-base']
    # Every other pair is the control's, so the plant isolates the one change.
    control = json.loads((ROOT / 'fixtures/m4/design/clean/tokens.json').read_text(encoding='utf-8'))
    assert control == json.loads(TOKENS.read_text(encoding='utf-8'))


def test_the_plant_is_the_control_with_one_colour_changed():
    control = json.loads(TOKENS.read_text(encoding='utf-8'))
    plant = json.loads(PLANT.read_text(encoding='utf-8'))
    changed = [key for key in control['colors'] if control['colors'][key] != plant['colors'][key]]
    assert changed == ['text.secondary']
    assert control['pairs'] == plant['pairs']
    assert control['thresholds'] == plant['thresholds']
