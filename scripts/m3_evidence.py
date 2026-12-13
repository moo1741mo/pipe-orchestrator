"""Assemble unsigned M3 toy-drive evidence from this run; refuse missing or stale inputs."""
from __future__ import annotations

import argparse
import hashlib
import json
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

from pipe import paths, selfbundle

REQUIRED = {'cert-defects': 4, 'cert-gateset': 3, 'crash': 6, 'fingerprint': 1, 'sandbox-network': 1,
            'sandbox-limits': 1, 'parsers': 3, 'pack-manifest': 4, 'pack-contract': 1}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dir', required=True, type=Path)
    parser.add_argument('--junit', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--source-tree-sha256', required=True)
    parser.add_argument('--hosted-run-id')
    parser.add_argument('--hosted-run-attempt')
    args = parser.parse_args()
    tree = selfbundle.source_tree(paths.ROOT)
    if (tree['commit'], tree['tree_sha256']) != (args.source_commit, args.source_tree_sha256):
        raise SystemExit('M3 evidence tree changed during the drive')
    xml = args.junit.read_bytes()
    cases = list(ET.fromstring(xml).iter('testcase'))
    failures = sum(any(child.tag in ('failure', 'error') for child in case) for case in cases)
    skips = sum(any(child.tag == 'skipped' and child.get('type') != 'pytest.xfail'
                    for child in case) for case in cases)
    if not cases or failures or skips:
        raise SystemExit('M3 evidence requires an actual successful pytest run')
    files = []
    counts: Counter[str] = Counter()
    seen = set()
    junit_keys = {(case.get('classname'), case.get('name')) for case in cases}
    clean = []
    for file in sorted(args.dir.glob('*.json')):
        raw = file.read_bytes()
        item = json.loads(raw)
        kind, test, observations = item['kind'], item['test'], item['observations']
        if kind not in REQUIRED or test in seen:
            raise SystemExit(f'M3 evidence sidecar is unexpected or duplicated: {file.name}')
        module, _, test_name = test.partition('::')
        qualified = module.removesuffix('.py').replace('/', '.')
        if (qualified, test_name) not in junit_keys:
            raise SystemExit(f'M3 evidence sidecar has no matching executed test: {file.name}')
        seen.add(test)
        counts[kind] += 1
        if kind == 'cert-defects':
            if not all(r['source_tree_hash'] == args.source_tree_sha256 for r in observations['rows']):
                raise SystemExit(f'M3 evidence refers to a different source tree: {file.name}')
            if observations['planted'] is None:
                clean.append(observations)
        files.append({'name': file.name, 'sha256': hashlib.sha256(raw).hexdigest(), 'test': test, 'kind': kind})
    if dict(counts) != REQUIRED or len(clean) != 1:
        raise SystemExit(f'M3 evidence is incomplete: {dict(counts)}')
    example = clean[0]
    definition = (paths.ROOT / 'docs/m3/01-gate-definitions.md').read_bytes()
    regeneration = {'workflow_path': '.github/workflows/ci.yml', 'job_id': 'fast-gates',
                    'artifact_name': 'm3-toy-evidence-${{ github.run_id }}-${{ github.run_attempt }}',
                    'binds_to': 'source_commit', 'produces': '24 hashed observation sidecars and matching JUnit',
                    'status': 'wired'}
    if args.hosted_run_id or args.hosted_run_attempt:
        if not (args.hosted_run_id and args.hosted_run_id.isdecimal()
                and args.hosted_run_attempt and args.hosted_run_attempt.isdecimal()):
            raise SystemExit('M3 hosted receipt requires a numeric run ID and attempt')
        regeneration.update(status='regenerated', run_id=args.hosted_run_id,
                            artifact_name=f'm3-toy-evidence-{args.hosted_run_id}-{args.hosted_run_attempt}')
    receipt = {'status': (f"{regeneration['status']}: unsigned toy mechanism evidence, "
                          'not ordinary pipeline certification'), 'regeneration': regeneration,
               'source_commit': args.source_commit, 'source_tree_sha256': args.source_tree_sha256,
               'definition_sha256': hashlib.sha256(definition).hexdigest(),
               'junit_sha256': hashlib.sha256(xml).hexdigest(), 'junit_tests': len(cases),
               'scope': example['scope']['scope'],
               'placeholders_by_stage': example['scope']['placeholders_by_stage'],
               'manifest_sha256': example['manifest_sha256'], 'expected_sha256': example['expected_sha256'],
               'parser_evidence': example['parser_evidence'], 'sidecars': files}
    args.out.write_text(json.dumps(receipt, indent=2, sort_keys=True) + '\n')
    print(f'M3 evidence staged for review: {len(files)} sidecars, {len(cases)} pytest cases')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
