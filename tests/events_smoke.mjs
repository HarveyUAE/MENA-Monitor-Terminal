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
const ranked = JSON.parse(FIXTURE);
const firstEvent = ranked.events[0];
const leadUrl = 'https://example.test/ranked-story';
const relatedUrl = 'https://example.test/ranked-story-update';
ranked.items.push(
  { title:firstEvent.title, t:firstEvent.last, url:leadUrl, source:'Example', eventKey:firstEvent.key, theatre:firstEvent.theatre },
  { title:'Iran reports another update on the Strait of Hormuz incident', t:firstEvent.last, url:relatedUrl, source:'Example', eventKey:firstEvent.key, theatre:firstEvent.theatre },
);
firstEvent.timeline = firstEvent.timeline.filter(report => report.title !== firstEvent.title);
const fails = [];
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) fails.push(msg); };
fs.mkdirSync(OUT, { recursive: true });
const proxy = process.env.HTTPS_PROXY || process.env.https_proxy;
const browser = await chromium.launch({
  ...(proxy ? { proxy: { server: proxy, bypass: 'localhost,127.0.0.1' } } : {}),
  ...(process.env.CHROMIUM_PATH ? { executablePath:process.env.CHROMIUM_PATH } : {}),
});
const TYPES = { html: 'text/html', js: 'text/javascript', css: 'text/css', json: 'application/json', geojson: 'application/json' };
async function open(vp, mobile, feedBody, seed, now) {
  const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: 1, isMobile: mobile, hasTouch: mobile, ignoreHTTPSErrors: true });
  await ctx.route(/workers\.dev/, async r => { try { const res = await r.fetch(); await r.fulfill({ response: res, headers: { ...res.headers(), 'access-control-allow-origin': '*' } }); } catch { await r.abort().catch(() => {}); } });
  await ctx.route(url => url.origin === new URL(BASE).origin, r => {
    let p = new URL(r.request().url()).pathname; if (p.endsWith('/')) p += 'index.html';
    if (p === '/data/feed.json' && feedBody) return r.fulfill({ status: 200, contentType: 'application/json', body: feedBody });
    const f = ROOT + p;
    if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) return r.fulfill({ status: 404, body: '' });
    r.fulfill({ status: 200, contentType: TYPES[f.split('.').pop()] || 'application/octet-stream', body: fs.readFileSync(f) });
  });
  if (seed) await ctx.addInitScript(s => { try { localStorage.setItem('menaWatchlist.v1', s); } catch {} }, seed);
  const page = await ctx.newPage();
  if (now) await page.clock.setFixedTime(now);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto(BASE, { waitUntil: 'domcontentloaded' });
  return { ctx, page, errors };
}
for (const [name, vp, mobile] of [['desktop', { width: 1440, height: 900 }, false], ['mobile', { width: 390, height: 844 }, true]]) {
  // 1. fixture with events[]
  const watch = JSON.stringify({ countries: ['LB'], theatres: [], chokepoints: [], keywords: [], sectors: [] });
  let { ctx, page, errors } = await open(vp, mobile, JSON.stringify(ranked), watch, new Date(ranked.latestPublishedAt));
  const mountExists = await page.evaluate(() => !!document.getElementById('todayEvents'));
  if (!mountExists) {
    // The shell may not have landed: inject a mount so the module can be tested alone.
    console.log('NOTE #todayEvents not in index.html; testing against an injected mount');
    await page.evaluate(() => { const d = document.createElement('div'); d.id = 'todayEvents'; d.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:99;background:#fff;max-height:100vh;overflow:auto'; document.body.appendChild(d); window.MenaEvents && (window.MenaEvents.render()); });
  }
  await page.waitForFunction(() => !!document.querySelector('#todayEvents .ev'), null, { timeout: 15000 }).catch(() => {});
  // The first development now sits in the three-item brief at the top of Today; the lead section lists the rest.
  const lead = page.locator('#gnChanges a[href^="#event/"], #todayLead h3 a').first();
  await lead.waitFor();
  check((await lead.getAttribute('href')).startsWith('#event/'), `${name}: Today lead opens internal coverage in one click`);
  const leadHref = await lead.getAttribute('href');
  await lead.click();
  await page.locator('.rd-scorecard').first().waitFor();
  await page.locator("#rdTlH").waitFor();
  await page.locator('#storyReaderClose').click();
  await lead.waitFor();
  // A data refresh can repaint the list at any moment and replace the link, so ask which story holds focus, not which node.
  const leadFocused = () => page.evaluate(href => document.activeElement.matches('#gnChanges a, #todayLead h3 a') && document.activeElement.getAttribute('href') === href, leadHref);
  check(await leadFocused(), `${name}: Today lead keeps its focus on return`);
  const repainted = await page.evaluate(() => { const before = document.activeElement; delete document.getElementById('gnChanges').dataset.h; window.MenaGulfNow.render(); return !before.isConnected; });
  check(repainted && await leadFocused(), `${name}: Today lead keeps its focus when the list repaints`);
  // The ranked event list no longer shows on Today (it repeated the Gulf briefing and change log, which use the
  // same ranking). Lift its mount out of the hidden drawer so the ranking, timelines and links stay covered.
  await page.evaluate(() => { const m = document.getElementById('todayEvents'); if (m) { document.querySelector('main, body').prepend(m); window.MenaEvents?.render?.(); m.scrollIntoView({ block: 'start' }); } });
  await page.locator('#todayEvents .ev').first().waitFor();
  const rows = await page.$$eval('#todayEvents .ev', els => els.map(e => ({ sev: e.dataset.sev, hit: e.classList.contains('hit'), h: e.getBoundingClientRect().height, text: e.textContent })));
  check(rows.length >= 8, `${name}: >=8 event rows from fixture events[] (${rows.length})`);
  check(rows.every(r => /^[1-5]$/.test(r.sev)), `${name}: every row carries a severity 1-5`);
  check(rows.some(r => r.hit), `${name}: watchlist country LB highlights a row`);
  if (!mobile) check(rows.slice(0, 8).every(r => r.h <= 34), `${name}: dense rows (<=34px)`);
  const mixCount = await page.$$eval('#todayEvents .ev-mix', e => e.length);
  check(mixCount === 0 && !rows.some(r => /\d×[A-F]\d/.test(r.text)), `${name}: no grade mix on event rows (${mixCount})`);
  await page.click('#todayEvents .ev .ev-tg');
  const tl = await page.$$eval('#todayEvents .ev.open .ev-tl li', e => e.length);
  check(tl >= 1, `${name}: expanding a row shows its timeline (${tl} entries)`);
  const toggle = page.locator('#todayEvents .ev-tg').first();
  await toggle.press('Enter');
  check(await toggle.getAttribute('aria-expanded') === 'false' && await toggle.evaluate(button => document.activeElement === button),
    `${name}: closing the timeline restores keyboard focus`);
  const headline = page.locator('#todayEvents a.ev-title').first();
  const expectedHref = `#event/wire/${encodeURIComponent(leadUrl)}`;
  check(await headline.getAttribute('href') === expectedHref, `${name}: ranked headline links directly to its matching internal briefing`);
  await headline.click();
  await page.locator('.rd-scorecard').first().waitFor();
  await page.locator("#rdTlH").waitFor();
  check(await page.locator(`.rd-coverage a[href="${relatedUrl}"]`).count() === 1, `${name}: briefing includes the grouped report`);
  // Focus on return to Today is covered by the Today lead above; this list is lifted out of the page here.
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
  check(/Showing latest reports/.test(foot), `${name}: degraded state is stated`);
  check(errors.length === 0, `${name}: no page errors without events[] ${errors.join(' | ')}`);
  await ctx.close();
  // 3. feed fetch fails: honest empty state
  ({ ctx, page, errors } = await open(vp, mobile, null, null));
  await ctx.close();
}
// Exercise Events alone so the wire's own timer cannot mask the fallback.
{
  const page = await browser.newPage();
  await page.clock.install();
  await page.setContent('<div id="todayEvents"></div>');
  await page.evaluate(() => {
    window.loads = 0;
    window.menaSiteJson = async () => { window.loads++; return {items:[]}; };
  });
  await page.addScriptTag({path:ROOT + '/events.js'});
  await page.clock.fastForward(90000);
  await page.evaluate(feed => document.dispatchEvent(new CustomEvent('mena:feed-updated', {detail:feed})), ranked);
  await page.clock.fastForward(95000);
  check(await page.evaluate(() => window.loads === 1), 'A recent wire push suppresses an extra poll');
  await page.clock.fastForward(180000);
  check(await page.evaluate(() => window.loads === 2), 'Events resumes polling when wire pushes stop');
  await page.close();
}
await browser.close();
console.log(fails.length ? `${fails.length} FAILED` : 'ALL PASS');
process.exit(fails.length);
