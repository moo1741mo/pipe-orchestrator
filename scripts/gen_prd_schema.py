"""Generate the PRD JSON schema, with the stack enum taken from the pack registry.

The enum is derived, never typed: M4-PRD-SCHEMA requires a regeneration that is
byte-identical to the committed file, so a hand-edited enum would show up as a diff.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'schemas/prd.schema.json'

REQUIRED = ['project', 'stack', 'roles', 'permissions', 'stories', 'entities', 'nfrs',
            'non_goals', 'assumptions', 'open_questions', 'feasibility', 'risks']


def build(registry: dict) -> dict:
    packs = registry['packs']
    frontend = sorted(p['id'] for p in packs if p['kind'] == 'frontend')
    backend = sorted(p['id'] for p in packs if p['kind'] == 'backend')
    return {
        '$schema': 'https://json-schema.org/draft/2020-12/schema',
        'title': 'PRD (stage 1)',
        'type': 'object',
        'additionalProperties': False,
        'required': REQUIRED,
        'properties': {
            'project': {'type': 'object', 'required': ['name', 'summary'],
                        'properties': {'name': {'type': 'string'}, 'summary': {'type': 'string'}}},
            'stack': {'type': 'object', 'required': ['frontend', 'backend'],
                      'properties': {'frontend': {'enum': frontend}, 'backend': {'enum': backend}}},
            'roles': {'type': 'array', 'minItems': 1,
                      'items': {'type': 'object', 'required': ['name', 'permissions'],
                                'properties': {'name': {'type': 'string'},
                                               'permissions': {'type': 'array', 'minItems': 1,
                                                               'items': {'type': 'string'}}}}},
            'permissions': {'type': 'array', 'minItems': 1,
                            'items': {'type': 'object', 'required': ['role', 'entity', 'actions'],
                                      'properties': {'role': {'type': 'string'},
                                                     'entity': {'type': 'string'},
                                                     'actions': {'type': 'array', 'minItems': 1,
                                                                 'items': {'enum': ['read', 'create',
                                                                                    'update', 'delete']}}}}},
            'stories': {'type': 'array', 'minItems': 1,
                        'items': {'type': 'object', 'required': ['id', 'role', 'story', 'criteria'],
                                  'properties': {'id': {'type': 'string'}, 'role': {'type': 'string'},
                                                 'story': {'type': 'string'},
                                                 'criteria': {'type': 'array', 'minItems': 1,
                                                              'items': {'type': 'string'}}}}},
            'entities': {'type': 'array', 'minItems': 1,
                         'items': {'type': 'object', 'required': ['name', 'pii', 'retention'],
                                   'properties': {'name': {'type': 'string'},
                                                  'pii': {'type': 'array', 'items': {'type': 'string'}},
                                                  'retention': {'type': 'string'}}}},
            'nfrs': {'type': 'object', 'minProperties': 1},
            'non_goals': {'type': 'array', 'minItems': 1, 'items': {'type': 'string'}},
            'assumptions': {'type': 'array',
                            'items': {'type': 'object', 'required': ['text', 'owner'],
                                      'properties': {'text': {'type': 'string'},
                                                     'owner': {'type': 'string'}}}},
            'open_questions': {'type': 'array',
                               'items': {'type': 'object', 'required': ['id', 'question', 'answer'],
                                         'properties': {'id': {'type': 'string'},
                                                        'question': {'type': 'string'},
                                                        'answer': {'type': 'string'}}}},
            'feasibility': {'type': 'array',
                            'items': {'type': 'object', 'required': ['id', 'flag'],
                                      'properties': {'id': {'type': 'string'},
                                                     'flag': {'type': 'string'}}}},
            'risks': {'type': 'array',
                      'items': {'type': 'object', 'required': ['id', 'risk', 'mitigation'],
                                'properties': {'id': {'type': 'string'}, 'risk': {'type': 'string'},
                                               'mitigation': {'type': 'string'}}}},
        },
    }


def main() -> None:
    registry = json.loads((ROOT / 'fixtures/registry.json').read_text(encoding='utf-8'))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(build(registry), indent=2, sort_keys=True) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
