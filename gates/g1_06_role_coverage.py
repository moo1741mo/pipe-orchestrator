"""G1-06, role coverage: three clauses, each one a coverage question a builder would hit.

The definition's sentence is "every story names a role from the matrix; every role has a story; the
matrix gives each role's permission per entity". The three clauses are checked as three separate
findings, so a refusal says which of the three failed rather than only that the section is wrong:

1. a story whose `role` is not a name in `roles` - the builder would have to invent a role;
2. a role in `roles` that no story mentions - a permission model with no story behind it, which is
   either a missing story or a role nobody needs;
3. a (role, entity) pair with no row in `permissions` that grants at least one action - the matrix
   is silent about what that role may do to that entity, and silence reads as "nothing" to whoever
   implements it.

Not checked here, and the row does not claim it: whether `roles[].permissions` agrees with the
`permissions` matrix. That is a consistency question between two sections, and this row's rule is
coverage. A permissions row naming a role or entity that does not exist is also not a coverage gap;
it covers nothing, so it is left to the schema and to review.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _name(value: object) -> str:
    return value.strip() if isinstance(value, str) else ''


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--prd', required=True)
    args = parser.parse_args()
    try:
        document = json.loads(Path(args.prd).read_text(encoding='utf-8'))
    except json.JSONDecodeError as exc:
        print(f'G1-06: input is not valid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}',
              file=sys.stderr)
        return 65
    findings: list[dict[str, str]] = []

    roles = document.get('roles')
    entities = document.get('entities')
    stories = document.get('stories')
    matrix = document.get('permissions')

    role_names: list[str] = []
    if not isinstance(roles, list):
        findings.append(_finding('/roles', 'the PRD has no roles list, so role coverage cannot be '
                                           'shown'))
    else:
        for index, role in enumerate(roles):
            name = _name(role.get('name')) if isinstance(role, dict) else ''
            if not name:
                findings.append(_finding(f'/roles/{index}/name',
                                         f'role #{index} has no name, so nothing can refer to it'))
                continue
            role_names.append(name)

    entity_names: list[str] = []
    if not isinstance(entities, list):
        findings.append(_finding('/entities', 'the PRD has no entities list, so "a permission per '
                                              'entity" cannot be shown'))
    else:
        for index, entity in enumerate(entities):
            name = _name(entity.get('name')) if isinstance(entity, dict) else ''
            if not name:
                findings.append(_finding(f'/entities/{index}/name',
                                         f'entity #{index} has no name, so nothing can refer to it'))
                continue
            entity_names.append(name)

    if not isinstance(stories, list):
        findings.append(_finding('/stories', 'the PRD has no stories list, so no story can name a '
                                             'role'))
    else:
        story_roles: set[str] = set()
        for index, story in enumerate(stories):
            identifier = _name(story.get('id')) if isinstance(story, dict) else ''
            label = identifier or f'#{index}'
            if not isinstance(story, dict):
                findings.append(_finding(f'/stories/{index}', f'story {label} is not an object'))
                continue
            role = _name(story.get('role'))
            if not role:
                findings.append(_finding(f'/stories/{index}/role',
                                         f'story {label} names no role'))
                continue
            story_roles.add(role)
            if role_names and role not in role_names:
                findings.append(_finding(
                    f'/stories/{index}/role',
                    f'story {label} names role {role!r}, which is not in the roles matrix '
                    f'({", ".join(role_names)}); the builder would have to invent that role'))
        for index, name in enumerate(role_names):
            if name not in story_roles:
                findings.append(_finding(
                    f'/roles/{index}',
                    f'role {name!r} has no story: either a story is missing or the role is not '
                    f'needed'))

    if not isinstance(matrix, list):
        findings.append(_finding('/permissions', 'the PRD has no permissions matrix, so no role has '
                                                 'a stated permission per entity'))
    else:
        granted: set[tuple[str, str]] = set()
        for index, row in enumerate(matrix):
            if not isinstance(row, dict):
                findings.append(_finding(f'/permissions/{index}',
                                         f'permission row #{index} is not an object'))
                continue
            actions = row.get('actions')
            if not isinstance(actions, list) or not [a for a in actions if _name(a)]:
                findings.append(_finding(
                    f'/permissions/{index}/actions',
                    f'permission row #{index} for role {_name(row.get("role"))!r} on entity '
                    f'{_name(row.get("entity"))!r} grants no action, which is the same as no row'))
                continue
            granted.add((_name(row.get('role')), _name(row.get('entity'))))
        for role in role_names:
            for entity in entity_names:
                if (role, entity) not in granted:
                    findings.append(_finding(
                        '/permissions',
                        f'role {role!r} has no permission row for entity {entity!r}: the matrix is '
                        f'silent about what that role may do to it'))

    print(json.dumps({'findings': findings}, indent=2, sort_keys=True))
    return 0


def _finding(path: str, message: str) -> dict[str, str]:
    return {'rule_id': 'G1-06', 'location': f'prd.json#{path}', 'message': message,
            'severity': 'blocker'}


if __name__ == '__main__':
    sys.exit(main())
