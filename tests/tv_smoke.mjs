// Live TV smoke (package E).
// Usage: ROOT=<repo> node tests/tv_smoke.mjs [baseUrl] [outDir]
// With ROOT set, the repo is served through Playwright page routes at http://localhost:8765/ (no http server).
import { createRequire } from 'node:module';
import fs from 'node:fs';
const require = createRequire(import.meta.url);
let chromium; try { ({ chromium } = require('playwright')); } catch { ({ chromium } = require('/opt/node-tools/node_modules/playwright/index.js')); }
const BASE = process.argv[2] || 'http://localhost:8765/';
const OUT = (process.argv[3] || '/tmp/tv') + '/';
const ROOT = process.env.ROOT;
const fails = [];
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) fails.push(msg); };
fs.mkdirSync(OUT, { recursive: true });
const proxy = process.env.HTTPS_PROXY || process.env.https_proxy;
const browser = await chromium.launch(proxy ? { proxy: { server: proxy, bypass: 'localhost,127.0.0.1' } } : {});
for (const [name, vp, mobile] of [['desktop', { width: 1440, height: 900 }, false], ['mobile', { width: 390, height: 844 }, true]]) {
  const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: 1, isMobile: mobile, hasTouch: mobile, ignoreHTTPSErrors: true });
  await ctx.route(/workers\.dev/, async r => { try { const res = await r.fetch(); await r.fulfill({ response: res, headers: { ...res.headers(), 'access-control-allow-origin': '*' } }); } catch { await r.abort(); } });
  if (ROOT) await ctx.route(/^http:\/\/localhost:8765\//, r => { let p = new URL(r.request().url()).pathname; if (p.endsWith('/')) p += 'index.html'; const f = ROOT + p;
    if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) return r.fulfill({ status: 404, body: '' });
    r.fulfill({ status: 200, contentType: { html: 'text/html', js: 'text/javascript', css: 'text/css', json: 'application/json', geojson: 'application/json' }[f.split('.').pop()] || 'application/octet-stream', body: fs.readFileSync(f) }); });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto(BASE, { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(3000);
  // The shell may not load tv.js yet; add it when absent (it no-ops if already present).
  if (!await page.evaluate(() => !!window.MenaTV)) { await page.addScriptTag({ url: 'tv.js' }); await page.waitForTimeout(1500); }
  check(await page.evaluate(() => !!window.MenaTV), `${name}: window.MenaTV present`);

  // The Live TV card lives inside the collapsed <details id="todayDesk"> ("Desk panels"). Playwright cannot click a
  // hidden element, so open the panel first, as #overview/live-tv does for a person (index.html opens it for that route).
  await page.evaluate(() => { const d = document.getElementById('todayDesk'); if (d) d.open = true; });
  await page.waitForTimeout(300);
  // Card: default AJE, muted YouTube nocookie embed after play.
  await page.evaluate(() => document.getElementById('watchBroadcastCard')?.scrollIntoView());
  check(await page.evaluate(() => !document.querySelector('#watchBroadcastCard iframe')), `${name}: no YouTube iframe before play (click to load)`);
  const own = await page.evaluate(() => document.querySelector('#watchBroadcastCard [data-tv-funding]')?.textContent);
  check(/Qatar-funded/.test(own || ''), `${name}: AJE card shows "Qatar-funded" (${own})`);
  await page.click('#watchBroadcastCard [data-tv-cardplay]');
  await page.waitForTimeout(800);
  const src = await page.evaluate(() => document.querySelector('#watchBroadcastCard iframe')?.src || '');
  check(/^https:\/\/www\.youtube-nocookie\.com\/embed\/[\w-]{11}\?.*mute=1/.test(src), `${name}: card iframe is youtube-nocookie with mute=1 (${src.slice(0, 80)})`);
  await page.evaluate(() => document.getElementById('watchBroadcastCard').scrollIntoView()); await page.screenshot({ path: `${OUT}${name}-card-playing.png` });

  // Scope switch changes channel.
  const before = await page.evaluate(() => window.MenaTV.state().channel);
  await page.click('[data-watch-scope="redsea"]');
  await page.waitForTimeout(600);
  const red = await page.evaluate(() => window.MenaTV.state());
  check(before === 'Al Jazeera English' && red.channel === 'Al Hadath', `${name}: scope Red Sea selects Al Hadath (${before} -> ${red.channel})`);
  check(await page.evaluate(() => !document.querySelector('#watchBroadcastCard iframe')), `${name}: scope change stops the previous player`);
  await page.click('[data-watch-scope="sanctions"]');
  await page.waitForTimeout(400);
  check(await page.evaluate(() => window.MenaTV.state().channel) === 'Bloomberg TV', `${name}: scope Gulf sanctions selects Bloomberg TV`);
  const heads = await page.evaluate(() => document.querySelectorAll('#tvCardHeads li').length);
  check(heads >= 1 && heads <= 3, `${name}: scope headlines shown (${heads})`);
  await page.click('[data-watch-scope="all"]');
  await page.waitForTimeout(400);

  // Manual pick turns Follow scope off.
  await page.click('#watchBroadcastCard [data-tv-pick]');
  await page.click('[data-watch-scope="redsea"]');
  await page.waitForTimeout(300);
  check(await page.evaluate(() => window.MenaTV.state().channel) !== 'Al Hadath', `${name}: manual pick pauses follow-scope`);
  await page.evaluate(() => window.MenaTV.setScope('all'));
  await page.evaluate(() => document.getElementById('watchBroadcastCard').scrollIntoView()); await page.screenshot({ path: `${OUT}${name}-card.png` });

  // Stops when the view is hidden.
  await page.evaluate(() => window.MenaTV.select('Al Jazeera English'));
  await page.click('#watchBroadcastCard [data-tv-cardplay]');
  await page.waitForTimeout(300);
  await page.evaluate(() => { location.hash = 'tv'; });
  await page.waitForTimeout(800);
  check(await page.evaluate(() => !document.querySelector('#watchBroadcastCard iframe')), `${name}: card player stops when the view is hidden`);

  // Wall + directory.
  check(await page.evaluate(() => document.querySelectorAll('#tvWallMount .tv-slot').length) === 4, `${name}: wall has 4 slots`);
  const rows = await page.evaluate(() => [...document.querySelectorAll('#tvDir tbody tr')].map(r => [r.querySelector('th').firstChild.textContent, r.querySelector('[data-tv-funding]')?.textContent]));
  check(rows.length >= 10 && rows.every(r => r[1]), `${name}: directory lists ${rows.length} channels, each with an ownership label`);
  check(rows.some(r => r[0] === 'Al Jazeera English' && /Qatar-funded/.test(r[1])), `${name}: directory marks AJE Qatar-funded`);
  await page.click('[data-tv-slotplay="0"]');
  await page.waitForTimeout(500);
  const w = await page.evaluate(() => document.querySelector('[data-tv-slotstage="0"] iframe')?.src || '');
  check(/youtube-nocookie\.com\/embed\/.*mute=1/.test(w), `${name}: wall slot plays muted nocookie embed`);
  await page.screenshot({ path: `${OUT}${name}-wall.png` });
  await page.screenshot({ path: `${OUT}${name}-wall-full.png`, fullPage: true });
  // No non-allowlisted hls in tv.json.
  const hls = await page.evaluate(async () => { const t = await (await fetch('data/tv.json')).json(); return Object.entries(t.channels).filter(([, c]) => c.hls).map(([n]) => n).sort(); });
  check(JSON.stringify(hls) === JSON.stringify(['Al Jazeera Arabic', 'Al Jazeera English', 'DW News', 'France 24 English']), `${name}: tv.json hls only for allowlist (${hls.join(', ')})`);
  check(errors.length === 0, `${name}: no page errors ${errors.slice(0, 2).join(' | ')}`);
  await ctx.close();
}
await browser.close();
console.log(fails.length ? `\n${fails.length} FAILED` : '\nALL PASSED');
process.exit(fails.length);
