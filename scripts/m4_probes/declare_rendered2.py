"""Declare the four rendered gates in the catalogue, preserving the file's own formatting."""
import json
import subprocess

PATH = '/home/sandbox/pipe-orchestrator/fixtures/catalog.json'
subprocess.run(['git', '-C', '/home/sandbox/pipe-orchestrator', 'checkout', '--', 'fixtures/catalog.json'],
               check=True)
d = json.load(open(PATH))

LIMITS = {
    "address_bytes": 0,
    "cpu_seconds": 60,
    "data_bytes": 1073741824,
    "output_bytes": 1048576,
    "wall_seconds": 120,
}

ENTRIES = {
    'G2-01': ('Accessibility scan',
              'axe blocking at serious and critical over the rendered screens at 360, 768 and 1280',
              '/work/gates/g2_01_axe.cjs',
              'M4: the placeholder is replaced by a real producer. v1 named axe, which was not in this image; '
              'v2 runs axe-core 4.14.1 inside chromium 160.0.8195.19 under playwright 1.66.0, mounted '
              'read-only from the pinned toolchain, at three viewports, and blocks on serious and critical '
              'only, which is the threshold the definition states.'),
    'G2-04': ('Responsive',
              'no horizontal overflow at 360, 768 and 1280 CSS pixels, measured on the rendered document',
              '/work/gates/g2_04_overflow.cjs',
              'M4: the placeholder is replaced by a real producer. v1 named Playwright at three viewports; v2 '
              'measures documentElement scrollWidth against clientWidth in a real browser at 360, 768 and '
              '1280 and prints the widest offending element, so a run that only checked one width cannot '
              'pass this case.'),
    'G2-05': ('Keyboard',
              'a scripted tab-through reaches every interactive element, with visible focus and no trap',
              '/work/gates/g2_05_keyboard.cjs',
              'M4: the placeholder is replaced by a real producer. v1 named a keyboard test with no tool; v2 '
              'presses Tab on the rendered page, reports every element reached, measures the focus indicator '
              'from computed style, and detects a trap when focus returns to a visited element while others '
              'remain unreached.'),
    'G2-06': ('Touch targets',
              'every interactive element measures at least 24x24 CSS pixels, the WCAG 2.2 minimum',
              '/work/gates/g2_06_touch_targets.cjs',
              'M4: the placeholder is replaced by a real producer. v1 named measured touch targets with no '
              'number; v2 measures the border box of every interactive element at three viewports against '
              'the WCAG 2.2 minimum of 24 by 24 CSS pixels and prints each measured size.'),
}

for index, gate in enumerate(d['gates']):
    if gate.get('id') not in ENTRIES:
        continue
    name, rule, producer, reason = ENTRIES[gate['id']]
    updated = dict(gate)
    updated['command'] = ['/usr/bin/node', producer, '--root', '/work/design/screens']
    updated['limits'] = dict(LIMITS)
    updated['name'] = name
    updated['parser'] = 'json'
    updated['rule'] = rule
    updated['toolchain'] = 'var/toolchain'
    updated['version'] = 2
    updated['version_reason'] = reason
    d['gates'][index] = {key: updated[key] for key in sorted(updated)}

with open(PATH, 'w') as handle:
    json.dump(d, handle, indent=2)
    handle.write('\n')
print(subprocess.run(['git', '-C', '/home/sandbox/pipe-orchestrator', 'diff', '--numstat', '--',
                      'fixtures/catalog.json'], capture_output=True, text=True).stdout.strip())
