// When the file with the brief, scenarios and assessments cannot be read, no page may say there are none.
// Usage: node tests/failed_data_smoke.mjs [baseUrl]
import {openRest} from "./lib/today_panels.mjs";
import {createRequire} from 'node:module';
const require = createRequire(import.meta.url);
let chromium; try { ({chromium} = require('playwright')); } catch { ({chromium} = require('/opt/node-tools/node_modules/playwright/index.js')); }
const base = new URL(process.argv[2] || 'http://localhost:8765/');
let failed = 0;
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) failed++; };
const NONE = /No scenario set yet|No briefing published yet|No current assessment summary|No deep dives published|No scorecards yet|No alert rules configured|No matching rules|No chokepoint data yet|0 of 0 breached|(Level 4–5|Level changed, 24h|Worsening) \(0\)/;
const browser = await chromium.launch();
for (const [state, words] of [['has failed', 'could not be loaded right now'], ['is still loading', 'Loading…']]) {
  const page = await browser.newPage({viewport: {width: 1280, height: 900}});
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.route(u => u.origin !== base.origin, r => r.abort());
  // A request that is never answered is a file that is still loading.
  await page.route('**/data/desk.json*', r => state === 'has failed' ? r.fulfill({status: 503, body: ''}) : undefined);
  // With early texts on the page: a failure must replace them at once, and they stay while the file loads.
  const line = {brief: {date: new Date(Date.now() + 4 * 36e5).toISOString().slice(0, 10), title: 'Early title'}, corridors: [{id: 'hormuz', name: 'Hormuz', line: 'Early line.'}]};
  await page.route('**/data/top.json*', r => r.fulfill({json: {version: 1, lastSuccessfulCheck: new Date().toISOString(), rows: [], ...line}}));
  await page.route('**/data/ai-brief.json*', r => state === 'has failed' ? r.fulfill({status: 503, body: ''}) : undefined);
  await page.goto(base.href);
  await page.waitForFunction(text => document.querySelector('#gnNext')?.textContent.includes(text), words, {timeout: 20000});
  await page.waitForTimeout(1500);
  const scores = await page.locator('#gnScale').innerText();
  check(scores.includes(words), `desk.json ${state}: the conflict scores say so (${scores.trim()})`);
  await openRest(page);
  const today = await page.locator('#todayEditorial, #intelBoard').allInnerTexts();
  check(today.length === 2 && today.every(text => state === 'has failed' ? text.includes(words) && !/Early/.test(text) : /Early/.test(text)), `desk.json ${state}: Today ${state === 'has failed' ? 'says so' : 'keeps its early texts'}`);
  for (const view of ['overview', 'theatres', 'scorecards', 'scenarios', 'reports', 'brief', 'alerts', 'markets/chokepoints']) {
    await page.evaluate(v => { location.hash = v; }, view);
    await page.waitForTimeout(500);
    const text = await page.evaluate(() => document.body.innerText);
    const line = text.split('\n').find(part => NONE.test(part));
    check(!line, `desk.json ${state}: ${view} does not claim there is nothing${line ? ': ' + line : ''}`);
    if (['scorecards', 'scenarios', 'alerts'].includes(view)) check(text.includes(words), `desk.json ${state}: ${view} says so`);
  }
  check(await page.evaluate(() => metricVal('theatre:count5')) === null, `desk.json ${state}: an alert on theatres at level 5 is not judged against zero`);
  check(!errors.length, 'no script errors ' + errors.join(' | '));
  await page.close();
}
// Without the wire a country profile does not say that nothing severe happened there.
const quiet = await browser.newPage({viewport: {width: 1280, height: 900}});
await quiet.route(u => u.origin !== base.origin, r => r.abort());
await quiet.route('**/data/feed.json*', r => r.fulfill({status: 503, body: ''}));
await quiet.goto(base.href + '#scorecards');
const pulse = await quiet.waitForFunction(() => { const text = document.querySelector('.sc-wire-pulse')?.textContent; return /could not|No high/i.test(text || '') && text; }, null, {timeout: 20000}).then(h => h.jsonValue(), () => 'no line');
check(/Could not be loaded/.test(pulse), `feed.json has failed: the country profile says so (${pulse.trim()})`);
await browser.close();
process.exit(failed ? 1 : 0);
