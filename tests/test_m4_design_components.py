"""The component manifest is checked against the rendered components, and the check bites.

M4-DESIGN-SYSTEM's empty-pass boundary says a component set whose states are declared in a manifest that
nothing checks against the rendered component is a claim. These tests are the check's own evidence: the
committed design directory passes, and three separate mutations of it each produce the finding they
should, so a green run is not a run over a manifest nobody compared to anything.
"""
from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / 'design'


def _module():
    spec = importlib.util.spec_from_file_location('check_design_manifest',
                                                  ROOT / 'scripts/check_design_manifest.py')
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _copy(tmp_path: Path) -> Path:
    target = tmp_path / 'design'
    shutil.copytree(DESIGN, target)
    return target


def test_the_committed_design_passes():
    assert _module().check(DESIGN) == []


def test_every_component_declares_states_and_renders_them():
    manifest = json.loads((DESIGN / 'components.json').read_text(encoding='utf-8'))
    assert len(manifest['components']) == 7
    for entry in manifest['components']:
        render = (ROOT / entry['render']).read_text(encoding='utf-8')
        rendered = sorted(set(entry['states']))
        assert rendered, entry['id']
        for state in entry['states']:
            assert f'data-state="{state}"' in render, f'{entry["id"]} does not render {state}'


def test_a_state_declared_but_not_rendered_is_a_finding(tmp_path):
    design = _copy(tmp_path)
    path = design / 'components/table.html'
    kept = [line for line in path.read_text(encoding='utf-8').splitlines(keepends=True)
            if 'data-state="error"' not in line]
    path.write_text(''.join(kept), encoding='utf-8')
    findings = _module().check(design)
    assert [f for f in findings if 'declared but not rendered: error' in f['message']], findings


def test_a_colour_literal_in_a_render_is_a_finding(tmp_path):
    design = _copy(tmp_path)
    path = design / 'components/alert.html'
    path.write_text(path.read_text(encoding='utf-8').replace('class="alert alert-danger"',
                                                             'class="alert alert-danger" style="color: #B42318"'),
                    encoding='utf-8')
    messages = ' '.join(f['message'] for f in _module().check(design))
    assert '#B42318' in messages and 'inline style' in messages


def test_a_pair_nothing_uses_is_a_finding(tmp_path):
    design = _copy(tmp_path)
    path = design / 'tokens.json'
    tokens = json.loads(path.read_text(encoding='utf-8'))
    tokens['pairs'][0]['used_by'] = []
    path.write_text(json.dumps(tokens, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    findings = _module().check(design)
    assert [f for f in findings if 'no component or screen uses this pair' in f['message']], findings
