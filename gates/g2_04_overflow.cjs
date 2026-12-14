/**
 * G2-04, overflow at three viewports: 360, 768 and 1280, measured rather than asserted.
 *
 * The plan asks for three widths, and a run that checked one width fails this case even if it caught the
 * defect, so the viewport list is a constant here and it is printed in the report. The measurement is
 * `documentElement.scrollWidth` against `clientWidth`: a document wider than its viewport is horizontal
 * overflow, and the finding names the widest offending element so a reader can go to it.
 *
 * What it does not do: decide whether a design is good at a width. It reports what the layout measures.
 * A root with no html exits 65 rather than passing on nothing.
 */
const fs = require('fs');
const path = require('path');
const { createRequire } = require('module');

const root = process.env.TC_MODULES || '/toolchain/node_modules/';
const req = createRequire(root.endsWith('/') ? root : root + '/');
const { chromium } = req('playwright');
const VIEWPORTS = [[360, 800], [768, 900], [1280, 900]];

function arg(name) {
  const i = process.argv.indexOf(name);
  return i === -1 ? null : process.argv[i + 1];
}

(async () => {
  const dir = arg('--root');
  if (!dir || !fs.existsSync(dir) || !fs.statSync(dir).isDirectory()) {
    console.error('G2-04: ' + dir + ' is not a directory');
    process.exit(65);
  }
  const screens = fs.readdirSync(dir).filter(f => f.endsWith('.html')).sort();
  if (screens.length === 0) {
    console.error('G2-04: ' + dir + ' holds no html, so a pass would mean nothing');
    process.exit(65);
  }
  const browser = await chromium.launch({ args: ['--disable-dev-shm-usage', '--no-sandbox'] });
  const findings = [];
  const measurements = [];
  try {
    for (const screen of screens) {
      for (const [width, height] of VIEWPORTS) {
        const page = await browser.newPage({ viewport: { width, height } });
        await page.goto('file://' + path.join(path.resolve(dir), screen));
        const shotDir = arg('--shot-dir');
        if (shotDir) {
          fs.mkdirSync(shotDir, { recursive: true });
          await page.screenshot({ path: path.join(shotDir, screen.replace(/\.html$/, '') + '-' + width + '.png') });
        }
        const measured = await page.evaluate(() => {
          const doc = document.documentElement;
          const widest = Array.from(document.querySelectorAll('*'))
            .map(el => ({ el, width: el.getBoundingClientRect().width }))
            .sort((a, b) => b.width - a.width)[0];
          const describe = (el) => {
            if (!el) return 'none';
            const id = el.id ? '#' + el.id : '';
            const cls = el.className && typeof el.className === 'string'
              ? '.' + el.className.trim().split(/\s+/).join('.') : '';
            return el.tagName.toLowerCase() + id + cls;
          };
          // Clipped text. Three mechanisms are measured here, and they are the three that can be read from
          // layout and computed style: a box whose content is larger than it while overflow is hidden or
          // clipped (vertical truncation included), text-overflow: ellipsis on a box whose content is wider
          // than it, and an active -webkit-line-clamp whose content is taller than its box. Mechanisms this
          // producer cannot measure are named in the report's `coverage` block rather than implied away.
          const clipped = Array.from(document.querySelectorAll('*'))
            .filter(el => {
              const style = window.getComputedStyle(el);
              const hidden = ['hidden', 'clip'].includes(style.overflowX) ||
                ['hidden', 'clip'].includes(style.overflowY);
              const overflowX = el.scrollWidth - el.clientWidth;
              const overflowY = el.scrollHeight - el.clientHeight;
              const ellipsis = style.textOverflow === 'ellipsis' && overflowX > 1;
              const clamp = style.webkitLineClamp && style.webkitLineClamp !== 'none' && overflowY > 1;
              return (hidden && (overflowX > 1 || overflowY > 1)) || ellipsis || clamp;
            })
            .map(el => {
              const style = window.getComputedStyle(el);
              const mechanisms = [];
              if (['hidden', 'clip'].includes(style.overflowX) || ['hidden', 'clip'].includes(style.overflowY)) {
                mechanisms.push('overflow ' + style.overflowX + '/' + style.overflowY);
              }
              if (style.textOverflow === 'ellipsis') mechanisms.push('text-overflow ellipsis');
              if (style.webkitLineClamp && style.webkitLineClamp !== 'none') {
                mechanisms.push('line-clamp ' + style.webkitLineClamp);
              }
              return {
                selector: describe(el),
                mechanisms,
                scrollWidth: el.scrollWidth, clientWidth: el.clientWidth,
                scrollHeight: el.scrollHeight, clientHeight: el.clientHeight,
              };
            });
          // The document's own scrollWidth can report no overflow while an element still extends past the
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
            clientWidth: doc.clientWidth,
            bodyScrollWidth: document.body ? document.body.scrollWidth : null,
            widest: widest ? { selector: describe(widest.el), width: Math.round(widest.width) } : null,
            clipped,
          };
        });
        await page.close();
        measurements.push({ screen, viewport: width, ...measured });
        if (measured.scrollWidth > measured.clientWidth) {
          findings.push({
            rule_id: 'G2-04',
            location: screen + '@' + width + 'px',
            message: 'the document is ' + measured.scrollWidth + 'px wide in a ' + measured.clientWidth +
              'px viewport (' + (measured.scrollWidth - measured.clientWidth) + 'px of horizontal ' +
              'overflow); widest element ' + (measured.widest ? measured.widest.selector + ' at ' +
              measured.widest.width + 'px' : 'unknown'),
            severity: 'blocker',
          });
        }
        for (const element of measured.beyond_viewport) {
          findings.push({
            rule_id: 'G2-04',
            location: screen + '@' + width + 'px ' + element.selector,
            message: 'horizontal overflow: the element is ' + element.width + 'px wide and its right edge ' +
              'sits ' + element.past_viewport_by + 'px past the ' + width + 'px viewport, so its content is ' +
              'cut off or forces a scrollbar',
            severity: 'blocker',
          });
        }
        for (const element of measured.clipped) {
          findings.push({
            rule_id: 'G2-04',
            location: screen + '@' + width + 'px ' + element.selector,
            message: 'clipped text: content is ' + element.scrollWidth + 'x' + element.scrollHeight +
              ' inside a ' + element.clientWidth + 'x' + element.clientHeight + ' box whose overflow is ' +
              'hidden, so ' + (element.scrollWidth - element.clientWidth) + 'px wide and ' +
              (element.scrollHeight - element.clientHeight) + 'px tall of it is not shown',
            severity: 'blocker',
          });
        }
      }
    }
  } finally {
    await browser.close();
  }
  console.error('G2-04: ' + screens.length + ' screen(s) x ' + VIEWPORTS.length + ' viewport(s), ' +
    findings.length + ' overflow finding(s)');
  console.log(JSON.stringify({
    findings,
    checked: screens.map(s => s + '@' + VIEWPORTS.map(v => v[0]).join('/')),
    measurements,
    viewports: VIEWPORTS.map(v => v[0]),
    coverage: {
      measured: [
        'horizontal overflow of the document: documentElement.scrollWidth against clientWidth',
        'any element whose right edge sits past the viewport width, measured from its bounding rect rather than from the document scrollWidth',
        'content larger than a box whose overflow is hidden or clip, horizontally or vertically',
        'text-overflow: ellipsis on a box whose content is wider than the box',
        'an active -webkit-line-clamp whose content is taller than the box',
      ],
      not_measured: [
        'text hidden behind another element by stacking or overlap, which needs occlusion analysis',
        'clipping by clip-path, mask or contain: paint, which layout metrics do not report',
        'text drawn into a canvas or an SVG text node, which has no client box to compare',
        'text lost by a font substitution that changes metrics after the measurement',
        'text truncated by a character limit in the markup rather than by CSS',
      ],
      note: 'The rule says no clipped text. This producer measures the four mechanisms listed under ' +
        'measured and cannot see the five under not_measured; a pass here means the first four are clean ' +
        'at the three viewports, not that nothing anywhere is clipped.',
    },
  }, null, 1));
  process.exit(0);
})().catch(err => {
  console.error('G2-04: the measurement could not run: ' + String(err).slice(0, 800));
  process.exit(70);
});
