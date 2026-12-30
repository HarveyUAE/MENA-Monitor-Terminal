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
  ['theatres', '#theatres/hormuz', '[aria-label="Hormuz transits by source"] tbody tr', 3], // the same rows as a table in Markets
  ['scenarios', '#scenarios', '#scCases .case', 2],
  ['brief', '#brief', '#bBody .bl', 1],
  ['alerts', '#alerts', '#alertList > li', 1],
  ['method', '#sources', '#srcs .card', 3],
  ['method', '#method', '#anchorT tr', 3],
  ['markets', '#markets/calendar', '#evAll > li', 1],
  ['markets', '#markets/indices', '#mkIdx [data-equity-chart]', 3],
  ['markets', '#markets/commodities', '#mkCom [data-commodity-chart]', 5],
  ['markets', '#markets/chokepoints', '#cpLadder .cprow', 3],
  ['markets', '#markets/breakevens', '#mkBreakeven .fiscal-country', 5],
  ['reports', '#reports', '#rfeed > li.item', 5],
  ['method', '#method/freshness', '#dataUpdateRows tr', 10],
  ['tv', '#tv', '#tvTable tbody tr', 5],
  ['tv', '#tv', '#tvDir tbody tr', 5],
];
const browser = await chromium.launch();
const page = await browser.newPage({viewport: {width: 1280, height: 900}});
// A returning reader: a first visit shows no unread counts.
await page.addInitScript(() => { localStorage.menaLastVisit ??= JSON.stringify(Date.now() - 12 * 3600e3); });
const errors = [];
page.on('pageerror', e => errors.push(e.message));
await page.route(u => u.origin !== base.origin, r => r.abort());
await page.goto(base.href);
await page.waitForSelector('#gnChanges li > a');
await page.waitForSelector('#mtabs [data-nav-badge="news"]:not([hidden])', {timeout: 15000})
  .then(() => check(true, 'News is marked as holding unread stories although its list is not drawn'), () => check(false, 'News is marked as holding unread stories although its list is not drawn'));
await page.waitForTimeout(1500);
const count = sel => page.locator(sel).count();
for (const [, , sel] of PAGES) check(await count(sel) === 0, `Today does not build ${sel}`);
const hidden = await page.evaluate(() => [...document.querySelectorAll('.view[hidden]')].reduce((n, v) => n + v.querySelectorAll('*').length, 0));
check(hidden < 2800, `pages that are not open hold ${hidden} elements (limit 2800)`);

for (const [view, hash, sel, least] of PAGES) {
  await page.evaluate(h => { location.hash = h; }, hash);
  const full = await page.waitForFunction(([s, n]) => document.querySelectorAll(s).length >= n, [sel, least], {timeout: 8000}).then(() => true, () => false);
  check(full && await page.locator(`.view[data-view="${view}"]`).isVisible(), `${hash} opens with ${sel} (${await count(sel)})`);
}
// Data that changes while a page is hidden.
await page.evaluate(() => { location.hash = '#overview'; });
await page.waitForSelector('#gnChanges li > a');
const other = 'Morocco';
await page.evaluate(() => { location.hash = '#scorecards/MA'; });
await page.waitForTimeout(300);
check((await page.locator('#profT').textContent()).startsWith(other + ', '), `and shows the change (${other}) when it opens`);
// An alert chosen in the command palette opens on the first visit to Alerts.
const open = async (setup = async () => {}) => {
  const p = await browser.newPage({viewport: {width: 1280, height: 900}});
  p.on('pageerror', e => errors.push(e.message));
  await p.route(u => u.origin !== base.origin, r => r.abort());
  await setup(p);
  await p.goto(base.href);
  return p;
};
// The rule is breached by its own limit here, not by how the region happens to stand on the day of the test.
const breached = await (await fetch(new URL('data/desk.json', base))).json();
breached.cols.alerts[0][1].rules.find(r => r.id === 'lvl5').value = -1;
const palette = await open(p => p.route(/\/data\/desk\.json/, r => r.fulfill({json: breached})));
await palette.waitForSelector('#gnChanges li > a');
await palette.keyboard.press('Control+k');
await palette.keyboard.type('three theatres at level');
await palette.waitForTimeout(300);
await palette.keyboard.press('Enter');
check(await palette.waitForSelector('#alertList details[open]', {timeout: 5000}).then(() => true, () => false), 'an alert chosen in the palette opens');
await palette.close();

// With no wire at all, News says so instead of loading for ever.
const empty = await open(p => p.route(/\/data\/(news|feed|wire-archive|feed-stamp|summaries|top)\.json/, r => r.abort()));
await empty.waitForSelector('#lwElse li > a', {state: 'attached'});
await empty.waitForTimeout(1500);
await empty.evaluate(() => { location.hash = '#wires'; });
check(await empty.waitForFunction(() => /next refresh/.test(document.querySelector('#feed').textContent), null, {timeout: 8000}).then(() => true, () => false),
  'News opened with no wire says when it will fill');
await empty.close();

// A drawing that fails leaves the rest of its page, and the route, working, and is tried again on the next visit.
const broken = await open();
await broken.waitForSelector('#lwElse li > a', {state: 'attached'});
await broken.waitForTimeout(1000);
await broken.evaluate(() => {
  const real = document.querySelector('#countryNews');
  Object.defineProperty(real, 'innerHTML', {configurable: true, set() { throw new Error('test: cannot draw'); }});
  location.hash = '#scorecards';
});
await broken.waitForTimeout(500);
check(await broken.locator('#heat tbody tr').count() >= 10 && /^(\(\d+\) )?Country scores/.test(await broken.title()), 'one failed drawing leaves the rest of the page and its title in place');
await broken.evaluate(() => { delete document.querySelector('#countryNews').innerHTML; location.hash = '#overview'; });
await broken.waitForTimeout(300);
await broken.evaluate(() => { location.hash = '#scorecards'; });
check(await broken.waitForSelector('#countryNews .sc', {timeout: 5000}).then(() => true, () => false), 'and it is drawn on the next visit');
await broken.close();
// With no database the message stays where the data would be, and pages that need no database still fill.
const bare = await open(p => p.addInitScript(() => { window.claude = {use: async () => null}; }));
await bare.waitForFunction(() => /temporarily unavailable/.test(document.querySelector('#countryNews').textContent), null, {timeout: 15000});
for (const [hash, sel] of [['#theatres', '#thGrid tbody tr'], ['#tv', '#tvTable tbody tr'], ['#sources', '#srcs .card']]) {
  await bare.evaluate(h => { location.hash = h; }, hash);
  check(await bare.waitForSelector(sel, {state: 'attached', timeout: 5000}).then(() => true, () => false), `${hash} fills without a database`);
}
for (const [hash, sel] of [['#scorecards', '#countryNews'], ['#markets', '#tape'], ['#wires', '#feed']]) {
  await bare.evaluate(h => { location.hash = h; }, hash);
  await bare.waitForTimeout(300);
  check(/temporarily unavailable/.test(await bare.locator(sel).textContent()), `${hash} keeps the unavailable message`);
}
await bare.close();
check(!errors.length, 'no script errors' + (errors.length ? ': ' + errors.join(' | ') : ''));
await browser.close();
process.exit(failed ? 1 : 0);
