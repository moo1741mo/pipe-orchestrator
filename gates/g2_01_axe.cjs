/**
 * G2-01, accessibility scan: axe-core in a real browser, blocking at serious and critical.
 *
 * The tool is axe-core running inside chromium under playwright, both from the pinned toolchain mounted
 * read-only at /toolchain. Nothing is approximated statically: the rules that need a rendered tree, computed
 * contrast and layout all need the engine, which is why this gate exists at all.
 *
 * What blocks: a violation whose impact is `serious` or `critical`. `minor` and `moderate` violations are
 * reported in `measurements` so a reader sees them, and do not fail the gate, which is the threshold the
 * definition states and the one M4 is certified against.
 *
 * What it does not do: judge taste, copy or flows. And it does not claim a pass when it scanned nothing: a
 * root with no html exits 65 rather than reporting zero findings.
 */
const fs = require('fs');
const path = require('path');
const { createRequire } = require('module');

const root = process.env.TC_MODULES || '/toolchain/node_modules/';
const req = createRequire(root.endsWith('/') ? root : root + '/');
const { chromium } = req('playwright');
const AXE = path.join(root, 'axe-core', 'axe.min.js');
const VIEWPORTS = [[360, 800], [768, 900], [1280, 900]];
const BLOCKING = new Set(['serious', 'critical']);

function arg(name) {
  const i = process.argv.indexOf(name);
  return i === -1 ? null : process.argv[i + 1];
}

(async () => {
  const dir = arg('--root');
  if (!dir || !fs.existsSync(dir) || !fs.statSync(dir).isDirectory()) {
    console.error('G2-01: ' + dir + ' is not a directory');
    process.exit(65);
  }
  const screens = fs.readdirSync(dir).filter(f => f.endsWith('.html')).sort();
  if (screens.length === 0) {
    console.error('G2-01: ' + dir + ' holds no html, so a pass would mean nothing');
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
        await page.addScriptTag({ path: AXE });
        const violations = await page.evaluate(async () => {
          const result = await axe.run(document, { resultTypes: ['violations'] });
          return result.violations.map(v => ({
            id: v.id, impact: v.impact, help: v.help,
            targets: v.nodes.slice(0, 3).map(n => n.target.join(' ')),
            nodes: v.nodes.length,
          }));
        });
        await page.close();
        const counts = { serious: 0, critical: 0, moderate: 0, minor: 0 };
        for (const v of violations) {
          const impact = v.impact || 'minor';
          counts[impact] = (counts[impact] || 0) + 1;
          if (!BLOCKING.has(impact)) continue;
          findings.push({
            rule_id: 'G2-01',
            location: screen + '@' + width + 'px ' + (v.targets[0] || 'document'),
            message: v.id + ' (' + impact + '): ' + v.help + ' on ' + v.nodes + ' node(s)',
            severity: impact,
          });
        }
        measurements.push({ screen, viewport: width, violations_by_impact: counts });
      }
    }
  } finally {
    await browser.close();
  }
  const checked = screens.map(s => s + '@' + VIEWPORTS.map(v => v[0]).join('/'));
  console.error('G2-01: ' + screens.length + ' screen(s) x ' + VIEWPORTS.length + ' viewport(s), ' +
    findings.length + ' blocking finding(s)');
  console.log(JSON.stringify({
    findings, checked, measurements,
    viewports: VIEWPORTS.map(v => v[0]),
    blocking_impacts: ['serious', 'critical'],
  }, null, 1));
  process.exit(0);
})().catch(err => {
  console.error('G2-01: the scan could not run: ' + String(err).slice(0, 800));
  process.exit(70);
});
