"""G1-01, PRD schema: validate prd.json against the committed schema.

A JSON-Schema subset engine, because the sandbox image carries no schema library and
has no network. It supports exactly the keywords the committed schema uses, and it
refuses a schema containing a keyword it does not implement rather than passing it
silently: an unknown keyword would make the gate accept a document it cannot check.

Every finding names the instance location (prd.json#/roles) and the section it belongs
to, so a refusal says which field failed rather than that the document failed.
"""
from __future__ import annotations

import argparse
import json
import sys

KEYWORDS = {'$schema', 'title', 'type', 'additionalProperties', 'required', 'properties',
            'enum', 'items', 'minItems', 'minProperties'}
TYPES = {'object': dict, 'array': list, 'string': str}


def declared_keywords() -> list[str]:
    """The schema keywords this validator implements, for the evidence line and the check below."""
    return sorted(KEYWORDS)


def check_schema(schema: object, path: str = '') -> None:
    """Refuse a schema containing a keyword this validator does not implement.

    Checked over the whole schema before any instance is validated, so an unsupported keyword in a
    branch the instance happens not to reach cannot pass as an unexercised feature. A validator that
    silently ignores half its input is the same hole as a gate that rejects everything.
    """
    if not isinstance(schema, dict):
        return
    unknown = set(schema) - KEYWORDS
    if unknown:
        raise SystemExit(f'G1-01 producer: unsupported schema keyword(s) {sorted(unknown)} at '
                         f'{path or "/"}; declared keywords are {declared_keywords()}')
    for name, sub in (schema.get('properties') or {}).items():
        check_schema(sub, f'{path}/properties/{name}')
    if isinstance(schema.get('items'), dict):
        check_schema(schema['items'], f'{path}/items')


def _type_ok(value: object, kind: str) -> bool:
    expected = TYPES[kind]
    return isinstance(value, expected) and not (kind != 'object' and isinstance(value, bool))


def _validate(instance: object, schema: dict, path: str, out: list[dict[str, str]]) -> None:
    unknown = set(schema) - KEYWORDS
    if unknown:
        raise SystemExit(f'G1-01 producer: unsupported schema keyword(s) {sorted(unknown)} at {path}')
    if 'type' in schema and not _type_ok(instance, schema['type']):
        out.append(_finding(path, f'expected {schema["type"]}, found {type(instance).__name__}'))
        return
    if 'enum' in schema and instance not in schema['enum']:
        out.append(_finding(path, f'value {instance!r} is not one of {sorted(schema["enum"])}'))
    if isinstance(instance, dict):
        for key in schema.get('required', []):
            if key not in instance:
                out.append(_finding(f'{path}/{key}',
                                    f'required section {key!r} is missing from the PRD'))
        properties = schema.get('properties', {})
        if schema.get('additionalProperties') is False:
            for key in sorted(set(instance) - set(properties)):
                out.append(_finding(f'{path}/{key}', f'unexpected section {key!r} is not in the PRD schema'))
        for key, sub in properties.items():
            if key in instance:
                _validate(instance[key], sub, f'{path}/{key}', out)
    if isinstance(instance, list):
        if len(instance) < schema.get('minItems', 0):
            out.append(_finding(path, f'needs at least {schema["minItems"]} item(s), found {len(instance)}'))
        items = schema.get('items')
        if items is not None:
            for index, item in enumerate(instance):
                _validate(item, items, f'{path}/{index}', out)
    if isinstance(instance, dict) and len(instance) < schema.get('minProperties', 0):
        out.append(_finding(path, f'needs at least {schema["minProperties"]} key(s), found {len(instance)}'))


def _finding(location: str, message: str) -> dict[str, str]:
    return {'rule_id': 'G1-01', 'location': f'prd.json#{location}', 'message': message,
            'severity': 'blocker'}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--prd', required=True)
    parser.add_argument('--schema', required=True)
    args = parser.parse_args()
    try:
        with open(args.prd, encoding='utf-8') as handle:
            document = json.loads(handle.read())
        with open(args.schema, encoding='utf-8') as handle:
            schema = json.loads(handle.read())
    except json.JSONDecodeError as exc:
        # A malformed PRD is an error, not a fail and never a pass: no finding is emitted and the exit
        # code is outside every declared diagnosis set, so gate_execution records `error`. A finding
        # here would say the schema judged the document, which it never got to do.
        print(f'G1-01: input is not valid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}',
              file=sys.stderr)
        return 65
    findings: list[dict[str, str]] = []
    check_schema(schema)
    _validate(document, schema, '', findings)
    print(json.dumps({'findings': findings}, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
