"""The generator's focus rules named a variable the sheet never defines; fix it and re-measure."""
import hashlib
import json
import subprocess

REPO = '/home/sandbox/pipe-orchestrator'
GEN = f'{REPO}/scripts/build_design_css.py'
s = open(GEN).read()
wrong = "FOCUS_RING = 'outline: 3px solid var(--focus-ring); outline-offset: 2px;'"
right = "FOCUS_RING = 'outline: 3px solid var(--colors-focus-ring); outline-offset: 2px;'"
assert s.count(wrong) == 1
s = s.replace(wrong, right)
open(GEN, 'w').write(s)
print('constant now references the variable the sheet defines')

out = subprocess.run(['python3', 'scripts/build_design_css.py'], cwd=REPO, capture_output=True, text=True)
print('generator exit', out.returncode, out.stdout.strip()[:120])
css = open(f'{REPO}/design/app.css').read()
print('undefined var references left:', css.count('var(--focus-ring)'))
print('defined var references:', css.count('var(--colors-focus-ring)'))

record = json.load(open(f'{REPO}/docs/m4/evidence/g2-05-focus-ring.json'))
record['variable_name_defect'] = {
    'found_by': 'the after-measurement of this change, not by reading the sheet',
    'what': 'every focus rule in the generated sheet referenced var(--focus-ring) while the :root block '
            'defines --colors-focus-ring, so the declaration was invalid at computed-value time and no '
            'focus rule rendered: the computed outline was style none with width 3px. That includes the '
            'three specimen rules that predate this change, so [data-state="focus"] never drew a ring '
            'either.',
    'measured_before_fix': record['after']['observed']['focus_indicators'][:1],
    'fix': 'the FOCUS_RING constant now references var(--colors-focus-ring), the name the sheet defines; '
           'the token file is untouched',
}
json.dump(record, open(f'{REPO}/docs/m4/evidence/g2-05-focus-ring.json', 'w'), indent=1)
print('record annotated')
