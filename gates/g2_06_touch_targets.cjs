/**
 * G2-06, touch targets: every interactive element measured against the WCAG 2.2 minimum, at three viewports.
 *
 * The number is SC 2.5.8's 24 by 24 CSS pixels, stated here rather than referenced, and the report prints the
 * measured size of every target so a reader can check the arithmetic instead of trusting a verdict. The
 * measurement is the element's border box in CSS pixels at the given viewport, taken from the rendered page.
 *
 * What it does not do: decide whether a control is comfortable to hit, or judge spacing between targets
 * beyond the minimum. A root with no html exits 65 rather than passing on nothing.
 */
const fs = require('fs');
const path = require('path');
const { createRequire } = require('module');

const root = process.env.TC_MODULES || '/toolchain/node_modules/';
const req = createRequire(root.endsWith('/') ? root : root + '/');
const { chromium } = req('playwright');
const VIEWPORTS = [[360, 800], [768, 900], [1280, 900]];
const MINIMUM_CSS_PX = 24;

function arg(name) {
  const i = process.argv.indexOf(name);
  return i === -1 ? null : process.argv[i + 1];
}

(async () => {
  const dir = arg('--root');
  if (!dir || !fs.existsSync(dir) || !fs.statSync(dir).isDirectory()) {
    console.error('G2-06: ' + dir + ' is not a directory');
    process.exit(65);
  }
  const screens = fs.readdirSync(dir).filter(f => f.endsWith('.html')).sort();
  if (screens.length === 0) {
    console.error('G2-06: ' + dir + ' holds no html, so a pass would mean nothing');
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
        const targets = await page.evaluate(() => {
          const describe = (el, index) => {
            const id = el.id ? '#' + el.id : '';
            const cls = el.className && typeof el.className === 'string'
              ? '.' + el.className.trim().split(/\s+/).join('.') : '';
            return el.tagName.toLowerCase() + id + cls + '[' + index + ']';
          };
          return Array.from(document.querySelectorAll(
            'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), ' +
            'select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'))
            .map((el, index) => {
              const rect = el.getBoundingClientRect();
              return {
                element: describe(el, index),
                width: Math.round(rect.width * 100) / 100,
                height: Math.round(rect.height * 100) / 100,
              };
            });
        });
        await page.close();
        const undersized = targets.filter(t => t.width < MINIMUM_CSS_PX || t.height < MINIMUM_CSS_PX);
        for (const target of undersized) {
          findings.push({
            rule_id: 'G2-06',
            location: screen + '@' + width + 'px ' + target.element,
            message: 'touch target is ' + target.width + 'x' + target.height + ' CSS px, under the WCAG 2.2 ' +
              'minimum of ' + MINIMUM_CSS_PX + 'x' + MINIMUM_CSS_PX,
            severity: 'blocker',
          });
        }
        measurements.push({
          screen, viewport: width, targets: targets.length, undersized: undersized.length,
          sizes: targets,
        });
      }
    }
  } finally {
    await browser.close();
  }
  console.error('G2-06: ' + screens.length + ' screen(s) x ' + VIEWPORTS.length + ' viewport(s), ' +
    findings.length + ' undersized target(s)');
  console.log(JSON.stringify({
    findings,
    checked: screens.map(s => s + '@' + VIEWPORTS.map(v => v[0]).join('/')),
    measurements,
    minimum_css_px: MINIMUM_CSS_PX,
    viewports: VIEWPORTS.map(v => v[0]),
  }, null, 1));
  process.exit(0);
})().catch(err => {
  console.error('G2-06: the measurement could not run: ' + String(err).slice(0, 800));
  process.exit(70);
});
