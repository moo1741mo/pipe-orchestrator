"""The clean control twice, per rendered gate, on one source: both runs recorded."""
import json
import subprocess

REPO = '/home/sandbox/pipe-orchestrator'
GATES = {
    'G2-01': 'gates/g2_01_axe.cjs',
    'G2-04': 'gates/g2_04_overflow.cjs',
    'G2-05': 'gates/g2_05_keyboard.cjs',
    'G2-06': 'gates/g2_06_touch_targets.cjs',
}
record = {
    'what': 'The clean mockup control for each rendered gate, run twice on the same source, both runs kept.',
    'why': 'A rendered check that passes once may be a flake, and a flake is not a pass.',
    'source': 'design/ at the commit this file was written in, the same tree for both runs',
    'runs': {},
}
for gate, producer in GATES.items():
    runs = []
    for index in (1, 2):
        out = f'/tmp/clean-{gate}-{index}.json'
        subprocess.run(['sh', '/tmp/probe/run-gate.sh', producer, 'design/screens', out],
                       capture_output=True, text=True)
        doc = json.load(open(out))
        runs.append({
            'run': index,
            'findings': len(doc['findings']),
            'checked': doc['checked'],
            'measurements': (doc.get('measurements') or [])[:2],
            'coverage': doc.get('coverage'),
            'viewports': doc.get('viewports'),
        })
    record['runs'][gate] = runs
    print(gate, 'run 1 findings', runs[0]['findings'], '| run 2 findings', runs[1]['findings'])

identical = all(len(set(json.dumps(run['measurements'], sort_keys=True) for run in runs)) == 1
                for runs in record['runs'].values())
record['both_runs_agree'] = identical
print('both runs produced identical measurements:', identical)
json.dump(record, open(f'{REPO}/docs/m4/evidence/g2-clean-control-pairs.json', 'w'), indent=1)
print('written')
