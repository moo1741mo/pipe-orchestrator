"""G2-04: a document-level scrollWidth misses an element that extends past the viewport when the root
reports no overflow. Add the per-element extent measure, which is what "no horizontal overflow" means."""
import json
import subprocess

PRODUCER = '/home/sandbox/pipe-orchestrator/gates/g2_04_overflow.cjs'
s = open(PRODUCER).read()

old_measure = """          return {
            scrollWidth: doc.scrollWidth,
            clientWidth: doc.clientWidth,"""
new_measure = """          // The document's own scrollWidth can report no overflow while an element still extends past the
          // viewport, so the extent of every element is measured too: this is the quantity the rule names.
          const beyond = Array.from(document.querySelectorAll('*'))
            .map(el => ({ el, rect: el.getBoundingClientRect() }))
            .filter(entry => entry.rect.width > 0 && entry.rect.right > window.innerWidth + 1)
            .map(entry => ({
              selector: describe(entry.el),
              right: Math.round(entry.rect.right * 100) / 100,
              width: Math.round(entry.rect.width * 100) / 100,
              past_viewport_by: Math.round((entry.rect.right - window.innerWidth) * 100) / 100,
            }));
          return {
            beyond_viewport: beyond,
            scrollWidth: doc.scrollWidth,
            clientWidth: doc.clientWidth,"""
assert s.count(old_measure) == 1
s = s.replace(old_measure, new_measure)

old_finding = """        for (const element of measured.clipped) {"""
new_finding = """        for (const element of measured.beyond_viewport) {
          findings.push({
            rule_id: 'G2-04',
            location: screen + '@' + width + 'px ' + element.selector,
            message: 'horizontal overflow: the element is ' + element.width + 'px wide and its right edge ' +
              'sits ' + element.past_viewport_by + 'px past the ' + width + 'px viewport, so its content is ' +
              'cut off or forces a scrollbar',
            severity: 'blocker',
          });
        }
        for (const element of measured.clipped) {"""
assert s.count(old_finding) == 1
s = s.replace(old_finding, new_finding)

old_cov = "        'horizontal overflow of the document: documentElement.scrollWidth against clientWidth',"
new_cov = ("        'horizontal overflow of the document: documentElement.scrollWidth against clientWidth',\n"
           "        'any element whose right edge sits past the viewport width, measured from its bounding "
           "rect rather than from the document scrollWidth',")
assert s.count(old_cov) == 1
s = s.replace(old_cov, new_cov)
open(PRODUCER, 'w').write(s)
print('producer updated')

out = subprocess.run(['python3', '/tmp/probe/discriminate2.py'], capture_output=True, text=True,
                     cwd='/home/sandbox/pipe-orchestrator')
print(out.stdout[-900:])
print(out.stderr[-300:])
