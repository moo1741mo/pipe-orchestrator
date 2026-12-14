import glob
import json

total = 0
design = []
for path in sorted(glob.glob('/home/sandbox/pipe-orchestrator/docs/m4/evidence/*.json')):
    doc = json.load(open(path))
    if 'argv' not in doc:
        continue
    total += 1
    argv = doc.get('argv') or []
    if any(str(a).startswith('/work/design') for a in argv):
        design.append(path.rsplit('/', 1)[-1])
print('capture records:', total)
print('records with a design input:', len(design))
for name in design:
    print('  ', name)
