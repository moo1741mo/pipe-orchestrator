"""Apply the colour-reference resolution to the whole sheet, inside build(), where the tokens are known."""
import json
import re
import subprocess

REPO = '/home/sandbox/pipe-orchestrator'
GEN = f'{REPO}/scripts/build_design_css.py'
s = open(GEN).read()

old = "    return '\\n'.join(lines) + '\\n' + SHEET"
new = ("    return _resolve_colour_references('\\n'.join(lines) + '\\n' + SHEET)")
assert s.count(old) == 1
s = s.replace(old, new)
open(GEN, 'w').write(s)
print('build() now resolves references against the definitions it just wrote')

out = subprocess.run(['python3', 'scripts/build_design_css.py'], cwd=REPO, capture_output=True, text=True)
print('generator exit', out.returncode, out.stdout.strip()[:140], out.stderr.strip()[:300])

css = open(f'{REPO}/design/app.css').read()
referenced = set(re.findall(r'var\((--[a-z0-9-]+)\)', css))
defined = set(re.findall(r'^\s*(--[a-z0-9-]+)\s*:', css, re.MULTILINE))
undefined = sorted(referenced - defined)
print('after fix: bytes', len(css), '| referenced', len(referenced), '| defined', len(defined),
      '| undefined', len(undefined), '|', undefined or 'none')

for gate in ('g2_01_axe.cjs', 'g2_04_overflow.cjs', 'g2_05_keyboard.cjs', 'g2_06_touch_targets.cjs'):
    path = f'/tmp/recheck-{gate}.json'
    subprocess.run(['sh', '/tmp/probe/run-gate.sh', f'gates/{gate}', 'design/screens', path],
                   capture_output=True, text=True)
    doc = json.load(open(path))
    print(gate, 'findings', len(doc['findings']),
          '|', (doc['findings'][0]['message'][:160] if doc['findings'] else 'none'))
