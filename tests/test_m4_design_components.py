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


def test_every_screen_renders_its_declared_states_and_maps_to_a_requirement():
    manifest = json.loads((DESIGN / 'screens.json').read_text(encoding='utf-8'))
    assert [screen['id'] for screen in manifest['screens']] == ['orders-list', 'order-create']
    for screen in manifest['screens']:
        render = (ROOT / screen['render']).read_text(encoding='utf-8')
        for state in screen['states']:
            assert f'data-screen-state="{state}"' in render, f'{screen["id"]} does not render {state}'
        assert screen['requirements'], screen['id']


def test_a_screen_missing_its_error_state_is_a_finding(tmp_path):
    design = _copy(tmp_path)
    path = design / 'screens/orders-list.html'
    kept = [line for line in path.read_text(encoding='utf-8').splitlines(keepends=True)
            if 'data-screen-state="error"' not in line]
    path.write_text(''.join(kept), encoding='utf-8')
    findings = _module().check(design)
    assert [f for f in findings if 'declared but not rendered: error' in f['message']], findings


def test_the_stylesheet_is_generated_from_the_tokens(tmp_path):
    import subprocess
    out = tmp_path / 'app.css'
    result = subprocess.run(['python3', 'scripts/build_design_css.py', '--out', str(out)],
                            cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert out.read_text(encoding='utf-8') == (DESIGN / 'app.css').read_text(encoding='utf-8'), \
        'design/app.css is stale: regenerate it from the tokens'


def test_the_screens_carry_no_colour_of_their_own():
    """The clean control for G2-02 is clean by construction: colours live in the generated sheet."""
    import re
    for path in sorted((DESIGN / 'screens').glob('*.html')):
        text = path.read_text(encoding='utf-8')
        assert not re.search(r'#[0-9a-fA-F]{3,8}\b', text), path.name
        assert 'style=' not in text, path.name
        assert 'app.css' in text, path.name
