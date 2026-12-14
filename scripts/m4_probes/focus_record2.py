"""One record: the sheet before, the sheet after, and the trap plant, all measured by the same producer."""
import hashlib
import json
import subprocess

REPO = '/home/sandbox/pipe-orchestrator'
GEN = f'{REPO}/scripts/build_design_css.py'
OUT = f'{REPO}/docs/m4/evidence/g2-05-focus-ring.json'


def sh(cmd, **kwargs):
    return subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True, text=True, **kwargs)


def sha(path):
    return hashlib.sha256(open(path, 'rb').read()).hexdigest()


def run_producer(root):
    sh(['sh', '/tmp/probe/run-gate.sh', 'gates/g2_05_keyboard.cjs', root, '/tmp/g205.json'])
    return json.load(open('/tmp/g205.json'))


def summarise(doc):
    rows = []
    for m in doc['measurements']:
        for i in m['focus_indicators']:
            rows.append({'screen': m['screen'], 'element': i['element'],
                         'outline_style': i['outline_style'], 'outline_width': i['outline_width'],
                         'box_shadow': i['box_shadow'], 'visible': i['visible']})
    return {'findings': doc['findings'],
            'interactive_counts': {m['screen']: m['interactive_elements'] for m in doc['measurements']},
            'focus_indicators': rows,
            'traps': [m['trap'] for m in doc['measurements'] if m['trap']]}


sh(['git', '-C', REPO, 'checkout', '--', 'scripts/build_design_css.py', 'design/app.css'])
head = sh(['git', '-C', REPO, 'rev-parse', '--short', 'HEAD']).stdout.strip()
before_css = sha(f'{REPO}/design/app.css')
tokens_before = sha(f'{REPO}/design/tokens.json')
before = run_producer('design/screens')

print('focus_rule:', sh(['python3', '/tmp/probe/focus_rule.py']).returncode)
print('fix_var:', sh(['python3', '/tmp/probe/fix_focus_var.py']).returncode)
after_css = sha(f'{REPO}/design/app.css')
after = run_producer('design/screens')
trap = run_producer('fixtures/m4/design/keyboard_trap/screens')
test = sh(['python3', '-m', 'pytest', 'tests/test_m4_design_components.py', '-q'], cwd=REPO)

record = {
    'what': 'G2-05: the design system focus ring, before and after it is wired to the live focus state, '
            'with the keyboard-trap plant measured in the same record so the pair discriminates at both ends.',
    'why': 'The row (v1.9) refuses a state the stylesheet implements only for the specimen data-state '
           'attribute. Before this change the tab-through measured the browser default on every element, so '
           'the clean control would have passed with the design system deleted.',
    'producer': 'gates/g2_05_keyboard.cjs: real Tab key presses, same two screens, same sandbox limits, '
                'computed styles read per focused element',
    'before': {'commit': head, 'app_css_sha256': before_css, 'observed': summarise(before)},
    'after': {'app_css_sha256': after_css, 'observed': summarise(after),
              'tokens_json_unchanged': tokens_before == sha(f'{REPO}/design/tokens.json')},
    'trap_plant': {'path': 'fixtures/m4/design/keyboard_trap/screens', 'observed': summarise(trap)},
    'pinned_test': {'command': 'python3 -m pytest tests/test_m4_design_components.py -q',
                    'exit': test.returncode, 'tail': test.stdout.strip().splitlines()[-2:]},
    'generator_change': {
        'file': 'scripts/build_design_css.py',
        'change': 'FOCUS_RING hoisted to one constant, referenced by the three specimen rules and by a new '
                  ':focus-visible rule; values unchanged at 3px solid with a 2px offset',
        'variable_name_defect': (
            'every focus rule in the sheet referenced var(--focus-ring) while the :root block defines '
            '--colors-focus-ring, so the declaration was invalid at computed-value time and no focus rule '
            'rendered: computed outline was style none with width 3px. That includes the three specimen '
            'rules that predate this change. The constant now references var(--colors-focus-ring); the token '
            'file is untouched.'),
    },
}
json.dump(record, open(OUT, 'w'), indent=1)
print('before:', [(r['outline_style'], r['outline_width'], r['visible']) for r in
                  record['before']['observed']['focus_indicators']])
print('after: ', [(r['outline_style'], r['outline_width'], r['visible']) for r in
                  record['after']['observed']['focus_indicators']])
print('after findings:', len(record['after']['observed']['findings']),
      '| trap findings:', len(record['trap_plant']['observed']['findings']),
      '| trap:', record['trap_plant']['observed']['traps'][:1])
print('pinned test exit', test.returncode)
