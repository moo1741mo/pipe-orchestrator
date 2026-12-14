"""Keep the catalogue's own rule text; declare coverage in version_reason instead of narrowing the rule."""
import json

PATH = '/home/sandbox/pipe-orchestrator/fixtures/catalog.json'
ORIGINAL = {
    'G2-01': 'axe-core on every mockup in every state; serious and critical block, moderate is reported',
    'G2-04': 'Playwright screenshots at 360, 768 and 1280 px; no horizontal overflow, no clipped text',
    'G2-05': 'Scripted tab-through reaches every interactive element, visible focus, no trap',
    'G2-06': 'Interactive targets meet the WCAG 2.2 minimum target size',
}
EXTRA = {
    'G2-01': ' The rule text is unchanged from v1 and the producer scans the whole document at 360, 768 and '
             '1280, so every state section the mockup renders is in the tree axe judges.',
    'G2-04': ' The rule text is unchanged from v1: the producer measures horizontal overflow and clipped '
             'text (an element whose scrollWidth or scrollHeight exceeds its clientWidth or clientHeight '
             'while its overflow is hidden) at all three viewports, and it takes measurements rather than '
             'screenshots, which is recorded here because v1 named screenshots and no screenshot is '
             'produced by this producer.',
    'G2-05': ' The rule text is unchanged from v1.',
    'G2-06': ' The rule text is unchanged from v1; the minimum is stated as the number 24 by 24 CSS pixels, '
             'which is WCAG 2.2 SC 2.5.8 at AA.',
}

d = json.load(open(PATH))
for index, gate in enumerate(d['gates']):
    gate_id = gate.get('id')
    if gate_id not in ORIGINAL:
        continue
    updated = dict(gate)
    updated['rule'] = ORIGINAL[gate_id]
    updated['version_reason'] = updated['version_reason'].rstrip() + EXTRA[gate_id]
    d['gates'][index] = {key: updated[key] for key in sorted(updated)}

with open(PATH, 'w') as handle:
    json.dump(d, handle, indent=2)
    handle.write('\n')
for gate in d['gates']:
    if gate['id'] in ORIGINAL:
        print(gate['id'], '|', gate['rule'])
