/**
 * G2-05, keyboard: a scripted tab-through that must reach every interactive element, show visible focus,
 * and never trap.
 *
 * The traversal is real keyboard input: `page.keyboard.press('Tab')` on a rendered page, so what it tests is
 * the browser's own sequential focus navigation and the CSS that applies to it, not a list of tabindex
 * attributes read out of the markup.
 *
 * Three findings, each separate because they fail for different reasons:
 * 1. an element that is interactive but never reached by Tab;
 * 2. an element that is reached with no visible focus indicator, measured as outline style/width or a
 *    box-shadow on the focused element;
 * 3. a trap, detected when focus returns to an element already visited while other interactive elements
 *    have still not been reached.
 *
 * A screen with no interactive elements is reported with its measured count of zero rather than passing
 * silently, so a reader can see that nothing was traversed. A root with no html exits 65.
 */
const fs = require('fs');
const path = require('path');
const { createRequire } = require('module');

const root = process.env.TC_MODULES || '/toolchain/node_modules/';
const req = createRequire(root.endsWith('/') ? root : root + '/');
const { chromium } = req('playwright');
const VIEWPORT = { width: 1280, height: 900 };

function arg(name) {
  const i = process.argv.indexOf(name);
  return i === -1 ? null : process.argv[i + 1];
}

(async () => {
  const dir = arg('--root');
  if (!dir || !fs.existsSync(dir) || !fs.statSync(dir).isDirectory()) {
    console.error('G2-05: ' + dir + ' is not a directory');
    process.exit(65);
  }
  const screens = fs.readdirSync(dir).filter(f => f.endsWith('.html')).sort();
  if (screens.length === 0) {
    console.error('G2-05: ' + dir + ' holds no html, so a pass would mean nothing');
    process.exit(65);
  }
  const browser = await chromium.launch({ args: ['--disable-dev-shm-usage', '--no-sandbox'] });
  const findings = [];
  const measurements = [];
  try {
    for (const screen of screens) {
      const page = await browser.newPage({ viewport: VIEWPORT });
      await page.goto('file://' + path.join(path.resolve(dir), screen));
      const expected = await page.evaluate(() => {
        const describe = (el, index) => {
          const id = el.id ? '#' + el.id : '';
          const cls = el.className && typeof el.className === 'string'
            ? '.' + el.className.trim().split(/\s+/).join('.') : '';
          return el.tagName.toLowerCase() + id + cls + '[' + index + ']';
        };
        return Array.from(document.querySelectorAll(
          'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), ' +
          'select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'))
          .map((el, index) => describe(el, index));
      });
      const visited = [];
      const indicators = [];
      let trap = null;
      if (expected.length > 0) {
        await page.evaluate(() => { document.body.focus(); if (document.activeElement.blur) document.activeElement.blur(); });
        const limit = expected.length * 2 + 4;
        for (let press = 0; press < limit; press++) {
          await page.keyboard.press('Tab');
          const state = await page.evaluate(() => {
            const el = document.activeElement;
            if (!el || el === document.body || el === document.documentElement) {
              return { descriptor: null, indicator: null };
            }
            const describe = (node) => {
              const id = node.id ? '#' + node.id : '';
              const cls = node.className && typeof node.className === 'string'
                ? '.' + node.className.trim().split(/\s+/).join('.') : '';
              return node.tagName.toLowerCase() + id + cls;
            };
            const style = window.getComputedStyle(el);
            const outlineWidth = parseFloat(style.outlineWidth) || 0;
            const hasOutline = style.outlineStyle !== 'none' && outlineWidth > 0;
            const hasShadow = style.boxShadow !== 'none' && style.boxShadow !== '';
            const siblings = Array.from(document.querySelectorAll(
              'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), ' +
              'select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'));
            return {
              descriptor: describe(el) + '[' + siblings.indexOf(el) + ']',
              indicator: {
                outline_style: style.outlineStyle,
                outline_width: outlineWidth,
                box_shadow: style.boxShadow,
                visible: hasOutline || hasShadow,
              },
            };
          });
          if (state.descriptor === null) {
            if (visited.length > 0) break;  // the tab order wrapped past the end
            continue;
          }
          if (visited.includes(state.descriptor)) {
            const missing = expected.filter(e => !visited.includes(e));
            if (missing.length > 0) {
              trap = { returned_to: state.descriptor, never_reached: missing };
              break;
            }
            break;
          }
          visited.push(state.descriptor);
          indicators.push({ element: state.descriptor, ...state.indicator });
        }
      }
      const unreachable = expected.filter(e => !visited.includes(e));
      for (const element of unreachable) {
        findings.push({
          rule_id: 'G2-05',
          location: screen + ' ' + element,
          message: 'interactive element is never reached by Tab from the top of the document',
          severity: 'blocker',
        });
      }
      for (const entry of indicators.filter(i => !i.visible)) {
        findings.push({
          rule_id: 'G2-05',
          location: screen + ' ' + entry.element,
          message: 'reached by Tab with no visible focus indicator: outline-style ' + entry.outline_style +
            ', outline-width ' + entry.outline_width + 'px, box-shadow ' + entry.box_shadow,
          severity: 'blocker',
        });
      }
      if (trap) {
        findings.push({
          rule_id: 'G2-05',
          location: screen + ' ' + trap.returned_to,
          message: 'keyboard trap: focus returned to ' + trap.returned_to + ' before reaching ' +
            trap.never_reached.join(', '),
          severity: 'blocker',
        });
      }
      measurements.push({
        screen,
        interactive_elements: expected.length,
        reached: visited.length,
        order: visited,
        focus_indicators: indicators,
        trap,
      });
      await page.close();
    }
  } finally {
    await browser.close();
  }
  console.error('G2-05: ' + screens.length + ' screen(s), ' +
    measurements.reduce((n, m) => n + m.interactive_elements, 0) + ' interactive element(s), ' +
    findings.length + ' finding(s)');
  console.log(JSON.stringify({
    findings,
    checked: screens,
    measurements,
    traversal: 'real Tab key presses from the top of the document, viewport ' +
      VIEWPORT.width + 'x' + VIEWPORT.height,
  }, null, 1));
  process.exit(0);
})().catch(err => {
  console.error('G2-05: the traversal could not run: ' + String(err).slice(0, 800));
  process.exit(70);
});
