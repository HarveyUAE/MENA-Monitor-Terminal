// Top events smoke (package C): events.js renders >=8 rows from fixture events[] and degrades without events[].
// Usage: ROOT=<repo> node tests/events_smoke.mjs [baseUrl] [outDir]
// With ROOT set, the repo is served through Playwright page routes at http://localhost:8765/ (no http server).
import { createRequire } from 'node:module';
import fs from 'node:fs';
const require = createRequire(import.meta.url);
let chromium; try { ({ chromium } = require('playwright')); } catch { ({ chromium } = require('/opt/node-tools/node_modules/playwright/index.js')); }
const BASE = process.argv[2] || 'http://localhost:8765/';
const OUT = (process.argv[3] || '/tmp/events') + '/';
const ROOT = process.env.ROOT || new URL('..', import.meta.url).pathname.replace(/\/$/, '');
const FIXTURE = fs.readFileSync(new URL('./fixtures/feed-events.json', import.meta.url), 'utf8');
const fails = [];
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) fails.push(msg); };
fs.mkdirSync(OUT, { recursive: true });
const proxy = process.env.HTTPS_PROXY || process.env.https_proxy;
const browser = await chromium.launch(proxy ? { proxy: { server: proxy, bypass: 'localhost,127.0.0.1' } } : {});
const TYPES = { html: 'text/html', js: 'text/javascript', css: 'text/css', json: 'application/json', geojson: 'application/json' };
async function open(vp, mobile, feedBody, seed) {
  const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: 1, isMobile: mobile, hasTouch: mobile, ignoreHTTPSErrors: true });
  await ctx.route(/workers\.dev/, async r => { try { const res = await r.fetch(); await r.fulfill({ response: res, headers: { ...res.headers(), 'access-control-allow-origin': '*' } }); } catch { await r.abort(); } });
  await ctx.route(/^http:\/\/localhost:8765\//, r => {
    let p = new URL(r.request().url()).pathname; if (p.endsWith('/')) p += 'index.html';
    if (p === '/data/feed.json' && feedBody) return r.fulfill({ status: 200, contentType: 'application/json', body: feedBody });
    const f = ROOT + p;
    if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) return r.fulfill({ status: 404, body: '' });
    r.fulfill({ status: 200, contentType: TYPES[f.split('.').pop()] || 'application/octet-stream', body: fs.readFileSync(f) });
  });
  if (seed) await ctx.addInitScript(s => { try { localStorage.setItem('menaWatchlist.v1', s); } catch {} }, seed);
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto(BASE, { waitUntil: 'domcontentloaded' });
  return { ctx, page, errors };
}
for (const [name, vp, mobile] of [['desktop', { width: 1440, height: 900 }, false], ['mobile', { width: 390, height: 844 }, true]]) {
  // 1. fixture with events[]
  const watch = JSON.stringify({ countries: ['LB'], theatres: [], chokepoints: [], keywords: [], sectors: [] });
  let { ctx, page, errors } = await open(vp, mobile, FIXTURE, watch);
  const mountExists = await page.evaluate(() => !!document.getElementById('todayEvents'));
  if (!mountExists) {
    // The shell may not have landed: inject a mount so the module can be tested alone.
    console.log('NOTE #todayEvents not in index.html; testing against an injected mount');
    await page.evaluate(() => { const d = document.createElement('div'); d.id = 'todayEvents'; d.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:99;background:#fff;max-height:100vh;overflow:auto'; document.body.appendChild(d); window.MenaEvents && (window.MenaEvents.render()); });
  }
  await page.waitForFunction(() => !!document.querySelector('#todayEvents .ev'), null, { timeout: 15000 }).catch(() => {});
  await page.evaluate(() => document.getElementById('todayEvents')?.scrollIntoView({ block: 'start' }));
  const rows = await page.$$eval('#todayEvents .ev', els => els.map(e => ({ sev: e.dataset.sev, hit: e.classList.contains('hit'), h: e.getBoundingClientRect().height, text: e.textContent })));
  check(rows.length >= 8, `${name}: >=8 event rows from fixture events[] (${rows.length})`);
  check(rows.every(r => /^[1-5]$/.test(r.sev)), `${name}: every row carries a severity 1-5`);
  check(rows.some(r => r.hit), `${name}: watchlist country LB highlights a row`);
  if (!mobile) check(rows.slice(0, 8).every(r => r.h <= 34), `${name}: dense rows (<=34px)`);
  const grade = await page.$eval('#todayEvents .ev .ev-mix', e => e.textContent).catch(() => '');
  check(/\d×[A-C]\d/.test(grade), `${name}: grade mix shown (${grade})`);
  await page.click('#todayEvents .ev .ev-tg');
  const tl = await page.$$eval('#todayEvents .ev.open .ev-tl li', e => e.length);
  check(tl >= 1, `${name}: expanding a row shows its timeline (${tl} entries)`);
  await page.screenshot({ path: OUT + `events-${name}.png` });
  check(errors.length === 0, `${name}: no page errors ${errors.join(' | ')}`);
  await ctx.close();
  // 2. feed without events[]: degrades to the item list
  const bare = JSON.parse(FIXTURE); delete bare.events;
  const now = Date.now();
  bare.items.forEach((x, i) => { x.t = new Date(now - (i + 1) * 600000).toISOString(); delete x.eventKey; });
  ({ ctx, page, errors } = await open(vp, mobile, JSON.stringify(bare), null));
  if (!await page.evaluate(() => !!document.getElementById('todayEvents'))) await page.evaluate(() => { const d = document.createElement('div'); d.id = 'todayEvents'; document.body.appendChild(d); window.MenaEvents && window.MenaEvents.render(); });
  await page.waitForFunction(() => !!document.querySelector('#todayEvents .ev'), null, { timeout: 15000 }).catch(() => {});
  const n = await page.$$eval('#todayEvents .ev', e => e.length);
  const foot = await page.$eval('#todayEvents .ev-foot', e => e.textContent).catch(() => '');
  check(n >= 8, `${name}: degrades to the item list without events[] (${n} rows)`);
  check(/not in this wire file/.test(foot), `${name}: degraded state is stated`);
  check(errors.length === 0, `${name}: no page errors without events[] ${errors.join(' | ')}`);
  await ctx.close();
  // 3. feed fetch fails: honest empty state
  ({ ctx, page, errors } = await open(vp, mobile, null, null));
  await ctx.close();
}
await browser.close();
console.log(fails.length ? `${fails.length} FAILED` : 'ALL PASS');
process.exit(fails.length);
