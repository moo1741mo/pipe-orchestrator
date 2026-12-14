"""Derive every M4 seeded-defect plant from the clean control, by one named mutation.

A plant written by hand can differ from its control in ways nobody enumerated, which makes the
"exactly one component fired" claim unverifiable. Deriving the plant makes the diff the evidence:
one section removed or one value replaced, nothing else touched. Regeneration is byte-identical, so a
hand-edited plant shows up as a diff rather than passing as derived.

The control is the stage-1 artifact itself: the PRD the requirements stub produces. Copying it rather
than authoring a second PRD is what makes a green gate a statement about stage output.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLANTS = ROOT / 'fixtures/m4/plants'
CONTROL_SOURCE = ROOT / 'fixtures/stubs/requirements/files/prd.json'
CONTROL = PLANTS / 'clean'

# plant directory -> the single mutation that turns the control into that plant
PLANT_SPECS: dict[str, dict] = {
    # `risks` is required by the schema and read by no gate, so removing it is a schema failure and
    # nothing else. Removing `roles` was the first plant and it tripped G1-06 as well: a PRD with no
    # roles section has no role coverage either. The plant moved rather than the gate.
    'g1_01_missing_section': {'remove': 'risks'},
    'g1_02_untestable_criterion': {
        'set': {'path': ['stories', 0, 'criteria'], 'value': ['Works correctly.']},
    },
    # No digit anywhere in the replacement, so G1-04's numeric check cannot also fire.
    # Vague but not on G1-03's lexical list, so only the numeric check can fire.
    # An open question with an empty answer: the schema is satisfied, the decision is not made.
    'g1_05_unresolved_question': {
        'set': {'path': ['open_questions'],
                'value': [{'id': 'Q1', 'question': 'Which tax regime applies to invoices?',
                           'answer': ''}]},
    },
    # A third story whose role is not in the matrix: the roles section and the schema stay valid, so
    # only the coverage check can fire, and it fires once, at that story's role.
    'g1_06_unknown_role': {
        'append': {'path': ['stories'],
                   'value': {'id': 'S3', 'role': 'support',
                             'story': 'As a support agent I can read the ticket queue.',
                             'criteria': ['Given a support agent, when the queue opens, then 20 '
                                          'tickets are listed per page.']}},
    },
    # A blank retention rule: the field is present and still a string, so the schema is satisfied, and
    # the PII list is untouched, so only the inventory check can fire.
    'g1_07_no_retention': {
        'set': {'path': ['entities', 0, 'retention'], 'value': ''},
    },
    # A pair the registry has never certified, made of two packs that are both `coming_soon`: the
    # stack section stays schema-valid, so the only component that can fire is the stack rule.
    'g1_08_unavailable_stack': {
        'set': {'path': ['stack'], 'value': {'frontend': 'frontend-vue', 'backend': 'backend-php'}},
    },
    # A flag whose decision is the empty string: the field is present and still a string, so the
    # schema passes, and no other gate reads feasibility, so only the decision rule can fire.
    'g1_09_undecided_flag': {
        'set': {'path': ['feasibility', 0, 'decision'], 'value': ''},
    },
    # The deletion-and-export non-goal dropped: every other standard requirement keeps its coverage,
    # so the only finding is the one for the requirement that went missing.
    'g1_10_no_deletion': {
        'drop': {'path': ['non_goals'], 'matching': 'deletion'},
    },
    'g1_04_vague_nfr': {
        'set': {'path': ['nfrs', 'p95_latency_ms'], 'value': 'responsive enough'},
    },
    'g1_03_vague_criterion': {
        'set': {'path': ['stories', 1, 'criteria'],
                'value': ['Given an operator, when the list opens, then the interface is '
                          'user-friendly.']},
    },
}


def _at(document: dict, path: list) -> tuple[dict | list, object]:
    node: object = document
    for step in path[:-1]:
        node = node[step]  # type: ignore[index]
    return node, path[-1]  # type: ignore[return-value]


def derive(control: dict, spec: dict) -> dict:
    document = json.loads(json.dumps(control))
    if 'remove' in spec:
        section = spec['remove']
        if section not in document:
            raise SystemExit(f'{CONTROL}: cannot remove {section!r}, it is not in the control PRD')
        document.pop(section)
        return document
    if 'set' in spec:
        mutation = spec['set']
        node, last = _at(document, mutation['path'])
        node[last] = mutation['value']  # type: ignore[index]
        return document
    if 'drop' in spec:
        mutation = spec['drop']
        node, last = _at(document, mutation['path'])
        items = node[last]  # type: ignore[index]
        kept = [item for item in items
                if not (isinstance(item, str) and mutation['matching'] in item)]
        if len(kept) == len(items):
            raise SystemExit(f'{CONTROL}: cannot drop an item matching {mutation["matching"]!r} from '
                             f'{mutation["path"]}, no item contains it')
        node[last] = kept  # type: ignore[index]
        return document
    if 'append' in spec:
        mutation = spec['append']
        node, last = _at(document, mutation['path'])
        node[last].append(mutation['value'])  # type: ignore[index,union-attr]
        return document
    raise SystemExit(f'{CONTROL}: plant spec names none of a removal, a replacement or an append')


def main() -> None:
    source = CONTROL_SOURCE.read_bytes()
    CONTROL.mkdir(parents=True, exist_ok=True)
    (CONTROL / 'prd.json').write_bytes(source)
    if (CONTROL / 'prd.json').read_bytes() != source:
        raise SystemExit(f'{CONTROL}: the control is not the stage-1 artifact byte for byte')
    control = json.loads(source)
    for plant, spec in PLANT_SPECS.items():
        target = PLANTS / plant
        target.mkdir(parents=True, exist_ok=True)
        (target / 'prd.json').write_text(json.dumps(derive(control, spec), indent=2, sort_keys=True) + '\n',
                                         encoding='utf-8')
        print(f'wrote {target / "prd.json"} from {CONTROL.name} ({spec})')


if __name__ == '__main__':
    main()
