"""Each plant must trip exactly its own gate, run against a full copy of the design tree."""
import json
import shutil
import subprocess
from pathlib import Path

REPO = Path('/home/sandbox/pipe-orchestrator')
BASE = REPO / 'var/disc'
PRODUCERS = {
    'G2-01': 'gates/g2_01_axe.cjs',
    'G2-04': 'gates/g2_04_overflow.cjs',
    'G2-05': 'gates/g2_05_keyboard.cjs',
    'G2-06': 'gates/g2_06_touch_targets.cjs',
}
PLANTS = {
    'clean': None,
    'overflow_360': ('fixtures/m4/design/overflow_360/screens/orders-list.html',
                     'screens/orders-list.html'),
    'keyboard_trap': ('fixtures/m4/design/keyboard_trap/screens/order-create.html',
                      'screens/order-create.html'),
}

if BASE.exists():
    shutil.rmtree(BASE)
matrix = {}
for name, plant in PLANTS.items():
    tree = BASE / name / 'design'
    shutil.copytree(REPO / 'design', tree)
    if plant is not None:
        source, target = plant
        (tree / target).write_bytes((REPO / source).read_bytes())
    root = f'var/disc/{name}/design/screens'
    row = {}
    for gate, producer in PRODUCERS.items():
        out = f'/tmp/disc2-{name}-{gate}.json'
        subprocess.run(['sh', '/tmp/probe/run-gate.sh', producer, root, out],
                       capture_output=True, text=True)
        try:
            doc = json.load(open(out))
        except json.JSONDecodeError:
            row[gate] = {'findings': None, 'first': 'producer produced no json'}
            continue
        row[gate] = {'findings': len(doc['findings']),
                     'first': doc['findings'][0]['message'][:140] if doc['findings'] else None}
    matrix[name] = row
    print(name, {g: row[g]['findings'] for g in row})
    for gate in row:
        if row[gate]['findings']:
            print('   ', gate, '->', row[gate]['first'])

json.dump(matrix, open(f'{REPO}/docs/m4/evidence/g2-plant-discrimination.json', 'w'), indent=1)
print()
for name, row in matrix.items():
    firing = [g for g in row if row[g]['findings']]
    print(name + ': gates firing = ' + (', '.join(firing) if firing else 'none'))
