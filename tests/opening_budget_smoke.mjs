// What a phone downloads and builds to open Today, against fixed limits. A limit that is reached is a decision to take:
// make the page lighter, or raise the number here and say why in the same change. Sizes are gzip, as the site is served.
// Usage: node tests/opening_budget_smoke.mjs [baseUrl]
import {createRequire} from 'node:module';
import {gzipSync} from 'node:zlib';
const require = createRequire(import.meta.url);
let chromium, devices; try { ({chromium, devices} = require('playwright')); } catch { ({chromium, devices} = require('/opt/node-tools/node_modules/playwright/index.js')); }
const base = new URL(process.argv[2] || 'http://localhost:8765/');
const LIMITS = {
  'page, styles and scripts (KB)': 660,
  'map library (KB)': 0, // a phone draws a simple map first and loads the interactive one on request
  'data before the first headline (KB)': 25,
  'data in all (KB)': 1700, // grows with the news, so there is room for a busy day
  'elements on the page': 5500, // pages that are not open are not drawn
};
const DAY = 864e5;
const browser = await chromium.launch();
const context = await browser.newContext({...devices['iPhone 13']});
const page = await context.newPage();
const files = new Map(), reading = [];
let lastData = Date.now(), beforeHeadline = null;
await page.route(u => u.origin !== base.origin, r => r.abort());
page.on('response', response => reading.push((async () => {
  const path = new URL(response.url()).pathname.slice(new URL(base).pathname.length);
  const body = await response.body().catch(() => null);
  lastData = Date.now();
  // A file downloaded twice counts twice.
  if (body && response.ok()) files.set(path || 'index.html', (files.get(path || 'index.html') || 0) + gzipSync(body).length / 1024);
})()));
// The committed first headlines can be days old in a checkout; the page only shows a fresh copy.
const {readFileSync} = await import('node:fs');
const {modules, topStories} = await import('../scripts/top_stories.mjs');
const feed = JSON.parse(readFileSync(new URL('../data/feed.json', import.meta.url), 'utf8'));
const now = Date.parse(feed.lastSuccessfulCheck) + 15 * 60e3;
const top = JSON.stringify(topStories(feed, modules(), now));
await page.clock.install({time: now});
await page.route('**/data/top.json*', r => r.fulfill({contentType: 'application/json', body: top}));
const sum = test => [...files].filter(([path]) => test(path)).reduce((n, [, kb]) => n + kb, 0);
const data = path => /\.(json|geojson)$/.test(path);
let release; const held = new Promise(done => { release = done; });
// Every other data file is held back until the first headline shows, so a headline that waits for one never comes.
await page.route(u => u.origin === base.origin && data(u.pathname) && !u.pathname.endsWith('/data/top.json'), async r => { await held; await r.continue(); });
await page.goto(base.href, {waitUntil: 'commit'});
await page.waitForSelector('#gnChanges li > a', {timeout: 20000});
const early = await page.locator('#gnChanges .is-early').count();
beforeHeadline = sum(data);
release();
await page.waitForSelector('#gnChanges li:not(.is-early) > a', {timeout: 20000});
// Slow files count too: wait until nothing has arrived for four seconds.
for (let i = 0; i < 60 && Date.now() - lastData < 4000; i++) await page.waitForTimeout(500);
await Promise.all(reading);
const found = {
  'page, styles and scripts (KB)': sum(p => /\.(html|css|js)$/.test(p) && !p.startsWith('vendor/')),
  'map library (KB)': sum(p => p.startsWith('vendor/')),
  'data before the first headline (KB)': beforeHeadline,
  'data in all (KB)': sum(data),
  'elements on the page': await page.evaluate(() => document.querySelectorAll('*').length),
};
let failed = 0;
for (const file of ['data/feed.json', 'data/desk.json', 'data/top.json']) if (!files.has(file)) { failed++; console.log(`FAIL ${file} was not downloaded, so the totals below are not the whole page`); }
if (!early) { failed++; console.log('FAIL the first headline waited for the full wire'); }
for (const [name, limit] of Object.entries(LIMITS)) {
  const ok = (limit === 0 || found[name] > 0) && found[name] <= limit; // nothing measured is a broken test, unless nothing is the rule
  if (!ok) failed++;
  console.log(`${ok ? 'PASS' : 'FAIL'} ${name}: ${Math.round(found[name] * 10) / 10} (limit ${limit})`);
}
// The scripts are asked for together. When each waits for the one before, a slow connection adds one trip for every script.
const slow = await context.newPage();
const asked = new Set(); let open; const gate = new Promise(done => { open = done; });
await slow.route(u => u.origin === base.origin && u.pathname.endsWith('.js'), async r => { asked.add(r.request().url()); await gate; await r.continue().catch(() => {}); });
await slow.goto(base.href, {waitUntil: 'commit'});
await slow.waitForTimeout(3000);
const together = asked.size, tags = readFileSync(new URL('../index.html', import.meta.url), 'utf8').match(/<script\b[^>]*\bsrc="[^":]+\.js/g).length;
if (together < tags) failed++;
console.log(`${together < tags ? 'FAIL' : 'PASS'} scripts asked for before the first has arrived: ${together} of ${tags}`);
open();
console.log('INFO largest: ' + [...files].sort((a, b) => b[1] - a[1]).slice(0, 8).map(([p, kb]) => `${p} ${Math.round(kb)}`).join(', '));
await browser.close();
process.exit(failed ? 1 : 0);
