// When the file with the brief, scenarios and assessments cannot be read, no page may say there are none.
// Usage: node tests/failed_data_smoke.mjs [baseUrl]
import {createRequire} from 'node:module';
const require = createRequire(import.meta.url);
let chromium; try { ({chromium} = require('playwright')); } catch { ({chromium} = require('/opt/node-tools/node_modules/playwright/index.js')); }
const base = new URL(process.argv[2] || 'http://localhost:8765/');
let failed = 0;
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) failed++; };
const NONE = /No scenario set yet|No briefing published yet|No current assessment summary|No deep dives published/;
const browser = await chromium.launch();
const page = await browser.newPage({viewport: {width: 1280, height: 900}});
const errors = [];
page.on('pageerror', e => errors.push(e.message));
await page.route(u => u.origin !== base.origin, r => r.abort());
await page.route('**/data/desk.json*', r => r.fulfill({status: 503, body: ''}));
await page.goto(base.href);
await page.waitForFunction(() => /could not be loaded right now/.test(document.body.innerText), null, {timeout: 20000});
for (const view of ['overview', 'theatres', 'scorecards', 'reports', 'brief']) {
  await page.evaluate(v => { location.hash = v; }, view);
  await page.waitForTimeout(500);
  const line = (await page.evaluate(() => document.body.innerText)).split('\n').find(text => NONE.test(text));
  check(!line, `${view} does not claim there is nothing${line ? ': ' + line : ''}`);
}
check(!errors.length, 'no script errors ' + errors.join(' | '));
await browser.close();
process.exit(failed ? 1 : 0);
