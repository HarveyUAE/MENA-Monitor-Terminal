// Pages are drawn when they are opened: a first visit to Today must not build the others, every page must be full once
// opened, and a change that arrives while a page is hidden must be there when it opens.
// Usage: node tests/lazy_views_smoke.mjs [baseUrl]
import {createRequire} from 'node:module';
const require = createRequire(import.meta.url);
let chromium; try { ({chromium} = require('playwright')); } catch { ({chromium} = require('/opt/node-tools/node_modules/playwright/index.js')); }
const base = new URL(process.argv[2] || 'http://localhost:8765/');
let failed = 0;
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) failed++; };

// Page, its address, something it draws, and the least it should hold.
const PAGES = [
  ['wires', '#wires', '#feed .sc', 5],
  ['scorecards', '#scorecards', '#heat tbody tr', 10],
  ['scorecards', '#scorecards', '#dimt tbody tr', 3],
  ['scorecards', '#scorecards', '#countryNews .sc', 1],
  ['countries', '#countries', '#cty tr', 10],
  ['theatres', '#theatres', '#thGrid tbody tr', 8],
  ['scenarios', '#scenarios', '#scCases .case', 2],
  ['brief', '#brief', '#bBody .bl', 1],
  ['alerts', '#alerts', '#alertList > li', 1],
  ['method', '#sources', '#srcs .card', 3],
  ['method', '#method', '#anchorT tr', 3],
  ['markets', '#markets/calendar', '#evAll > li', 1],
  ['tv', '#tv', '#tvTable tbody tr', 5],
];
const browser = await chromium.launch();
const page = await browser.newPage({viewport: {width: 1280, height: 900}});
const errors = [];
page.on('pageerror', e => errors.push(e.message));
await page.route(u => u.origin !== base.origin, r => r.abort());
await page.goto(base.href);
await page.waitForSelector('#g60List a');
await page.waitForSelector('#mtabs [data-nav-badge="news"]:not([hidden])', {timeout: 15000})
  .then(() => check(true, 'News is marked as holding unread stories although its list is not drawn'), () => check(false, 'News is marked as holding unread stories although its list is not drawn'));
await page.waitForTimeout(1500);
const count = sel => page.locator(sel).count();
for (const [, , sel] of PAGES) check(await count(sel) === 0, `Today does not build ${sel}`);
const hidden = await page.evaluate(() => [...document.querySelectorAll('.view[hidden]')].reduce((n, v) => n + v.querySelectorAll('*').length, 0));
check(hidden < 6000, `pages that are not open hold ${hidden} elements (limit 6000)`);

for (const [view, hash, sel, least] of PAGES) {
  await page.evaluate(h => { location.hash = h; }, hash);
  const full = await page.waitForFunction(([s, n]) => document.querySelectorAll(s).length >= n, [sel, least], {timeout: 8000}).then(() => true, () => false);
  check(full && await page.locator(`.view[data-view="${view}"]`).isVisible(), `${hash} opens with ${sel} (${await count(sel)})`);
}
// Data that changes while a page is hidden.
await page.evaluate(() => { location.hash = '#overview'; });
await page.waitForSelector('#g60List a');
const other = await page.evaluate(() => {
  const row = [...document.querySelectorAll('#rankMini [data-c]')].at(-1);
  row.click();
  return row.querySelector('span').textContent;
});
check(await page.locator('#profT').textContent() !== other, 'a hidden page is left alone when its data changes');
await page.evaluate(() => { location.hash = '#scorecards'; });
await page.waitForTimeout(300);
check(await page.locator('#profT').textContent() === other, `and shows the change (${other}) when it opens`);
check(!errors.length, 'no script errors' + (errors.length ? ': ' + errors.join(' | ') : ''));
await browser.close();
process.exit(failed ? 1 : 0);
