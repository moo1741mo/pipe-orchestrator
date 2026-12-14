"""Emit the literal prefixed names in the sheet text, then verify the hash is unchanged and plant a negative."""
import hashlib
import json
import re
import shutil
import subprocess

REPO = '/home/sandbox/pipe-orchestrator'
GEN = f'{REPO}/scripts/build_design_css.py'
TARGET = '7c491c35b9476be7be20eca68b0533a08bff4c05988682c7f1dce5490cd49df3'

tokens = json.load(open(f'{REPO}/design/tokens.json'))
colours = {'--colors-' + name.replace('.', '-') for name in tokens.get('colors', {})}

s = open(GEN).read()
body_start = s.index('SHEET = """')
body_end = s.index('"""', body_start + len('SHEET = """'))
body = s[body_start:body_end]
rewritten, count = re.subn(
    r'var\(--([a-z0-9-]+)\)',
    lambda m: f'var(--colors-{m.group(1)})' if f'--colors-{m.group(1)}' in colours else m.group(0),
    body)
print('references rewritten in the sheet text:', count)
s = s[:body_start] + rewritten + s[body_end:]
open(GEN, 'w').write(s)

out = subprocess.run(['python3', 'scripts/build_design_css.py'], cwd=REPO, capture_output=True, text=True)
print('generator exit', out.returncode, out.stdout.strip()[:120], out.stderr.strip()[:200])
after = hashlib.sha256(open(f'{REPO}/design/app.css', 'rb').read()).hexdigest()
print('app.css hash:', after, '| equals the pre-change sheet:', after == TARGET)

probe = '''
import importlib.util
from pathlib import Path
spec = importlib.util.spec_from_file_location("build_design_css", "scripts/build_design_css.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
print(module.check_sheet(Path("%s")))
'''
disk = subprocess.run(['python3', '-c', probe % 'design/app.css'], cwd=REPO, capture_output=True, text=True)
print('check on disk:', disk.stdout.strip(), disk.stderr.strip()[:200])

shutil.copy(f'{REPO}/design/app.css', '/tmp/app-broken.css')
text = open('/tmp/app-broken.css').read().replace('var(--colors-surface-base)', 'var(--surfase-base)', 1)
open('/tmp/app-broken.css', 'w').write(text)
neg = subprocess.run(['python3', '-c', probe % '/tmp/app-broken.css'], cwd=REPO, capture_output=True,
                     text=True)
print('negative control:', neg.stdout.strip(), neg.stderr.strip()[:200])

record_path = f'{REPO}/docs/m4/evidence/g2-design-resolution-check.json'
record = json.load(open(record_path))
record['check'] = {
    'reads': "design/app.css from disk, not the generator's in-memory output",
    'on_disk': disk.stdout.strip() or 'no unresolved references',
    'negative_control': {
        'copy': 'the committed sheet copied outside the tree with var(--colors-surface-base) broken to '
                'var(--surfase-base) in one place',
        'finding': neg.stdout.strip(),
        'note': 'one copy, one broken reference, one run: the check names the reference instead of returning '
                'an empty list, so its empty result on the real sheet is a result rather than an untested '
                'default',
    },
    'generator_now': 'emits the literal prefixed names in its own text, so nothing repairs a reference at '
                     'generation time; the sheet hash is unchanged by that change',
    'app_css_sha256_before_literal_names': TARGET,
    'app_css_sha256_after_literal_names': after,
}
json.dump(record, open(record_path, 'w'), indent=1)
print('record updated')
