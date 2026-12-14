"""The G1 controls are stage-1 artifacts, and the sibling feasibility view is derived, not rival."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STUB_PRD = ROOT / 'fixtures/stubs/requirements/files/prd.json'
STUB_VIEW = ROOT / 'fixtures/stubs/requirements/files/feasibility.json'
CONTROL = ROOT / 'fixtures/m4/plants/clean/prd.json'
PLANT = ROOT / 'fixtures/m4/plants/g1_01_missing_section/prd.json'
PLANT_2 = ROOT / 'fixtures/m4/plants/g1_02_untestable_criterion/prd.json'


def _module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_the_clean_control_is_the_stage_one_artifact_byte_for_byte():
    """A green G1-01 must be a statement about stage output, not about a bespoke fixture."""
    assert CONTROL.read_bytes() == STUB_PRD.read_bytes()


def test_the_plant_differs_from_the_control_by_exactly_one_section():
    control = json.loads(CONTROL.read_text(encoding='utf-8'))
    plant = json.loads(PLANT.read_text(encoding='utf-8'))
    assert sorted(set(control) - set(plant)) == ['risks']
    assert sorted(set(plant) - set(control)) == []
    assert all(control[key] == plant[key] for key in set(control) & set(plant))


def test_the_second_plant_changes_exactly_one_value():
    control = json.loads(CONTROL.read_text(encoding='utf-8'))
    plant = json.loads(PLANT_2.read_text(encoding='utf-8'))
    assert sorted(control) == sorted(plant), 'the G1-02 plant must not add or drop a section'
    assert plant['stories'][0]['criteria'] == ['Works correctly.']
    assert control['stories'][0]['criteria'] != plant['stories'][0]['criteria']
    assert {k: v for k, v in plant.items() if k != 'stories'} == {k: v for k, v in control.items() if k != 'stories'}
    assert plant['stories'][1:] == control['stories'][1:]


def test_regenerating_the_plants_is_byte_identical():
    """A hand-edited plant shows up as a diff instead of passing as derived."""
    before = {path: path.read_bytes() for path in (CONTROL, PLANT, PLANT_2)}
    _module('_make_m4_plants', ROOT / 'scripts/make_m4_plants.py').main()
    assert {path: path.read_bytes() for path in (CONTROL, PLANT, PLANT_2)} == before


def test_the_feasibility_view_is_generated_from_the_prd():
    before = STUB_VIEW.read_bytes()
    prd = json.loads(STUB_PRD.read_text(encoding='utf-8'))
    assert json.loads(before)['flags'] == prd['feasibility']
    _module('_gen_feasibility_view', ROOT / 'scripts/gen_feasibility_view.py').main()
    assert STUB_VIEW.read_bytes() == before


def test_the_stage_one_artifact_carries_every_section_the_schema_requires():
    schema = json.loads((ROOT / 'schemas/prd.schema.json').read_text(encoding='utf-8'))
    prd = json.loads(STUB_PRD.read_text(encoding='utf-8'))
    missing = [section for section in schema['required'] if section not in prd]
    assert missing == []
