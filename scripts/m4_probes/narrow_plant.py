"""The overflow plant mutated two properties: an inline style is also what the token lint refuses.
Narrow the plant to extent alone, with content that cannot fit rather than a style attribute."""
import subprocess

REPO = '/home/sandbox/pipe-orchestrator'
GEN = f'{REPO}/scripts/make_m4_design_plants.py'
s = open(GEN).read()
old = ("    'overflow_360': {'screen_insert': {\n"
       "        'screen': 'orders-list', 'needle': '</main>',\n"
       "        'value': '  <div class=\"summary-strip\" style=\"width: 600px\"></div>\\n  </main>'}},")
assert s.count(old) == 1, s.count(old)
new = ("    # The G2-04 plant: one unbroken token wider than the 360px viewport, which is horizontal extent\n"
       "    # and nothing else. The first version of this plant used an inline style attribute and tripped the\n"
       "    # token lint as well, because an inline style is exactly what that gate refuses; a plant that\n"
       "    # mutates two properties is not evidence about either of them.\n"
       "    'overflow_360': {'screen_insert': {\n"
       "        'screen': 'orders-list', 'needle': '</main>',\n"
       "        'value': '  <p class=\"summary-note\">' + 'REF' * 60 + '</p>\\n  </main>'}},")
s = s.replace(old, new)
open(GEN, 'w').write(s)
print('plant spec narrowed')

out = subprocess.run(['python3', 'scripts/make_m4_design_plants.py'], cwd=REPO, capture_output=True, text=True)
print('generator exit', out.returncode, out.stderr.strip()[:200])
text = open(f'{REPO}/fixtures/m4/design/overflow_360/screens/orders-list.html').read()
print('inline style left in the plant:', 'style="width' in text)
print('long token present:', 'REF' * 60 in text)

disc = subprocess.run(['python3', '/tmp/probe/discriminate2.py'], cwd=REPO, capture_output=True, text=True)
print(disc.stdout[-700:])
