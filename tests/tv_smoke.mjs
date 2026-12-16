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
const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH,proxy:proxy ? {server:proxy,bypass:"localhost,127.0.0.1"} : undefined});

// Saved state written before the catalogue change must be migrated, never shown as an empty slot.
async function migrationChecks(name, vp, mobile) {
  const seeds = [
    ['menaTv.v1 renamed', { 'menaTv.v1': { mode: 'youtube', autoScope: true, slots: ['Al Jazeera English', 'Al Arabiya', 'Bloomberg TV', 'France 24 English'] } }, ['Al Jazeera English', 'CNBC Arabia', 'Bloomberg TV', 'Asharq Bloomberg']],
    ['menaTv.v1 duplicates', { 'menaTv.v1': { mode: 'youtube', autoScope: true, slots: ['Asharq News', 'France 24 English', 'Bloomberg TV', 'Al Jazeera English'] } }, null],
    ['legacy menaTvSel indices', { menaTvSel: [0, 2, 4, 7, 12] }, 'sel'],
    ['legacy menaTvWall only', { menaTvWall: ['Al Jazeera English', 'Al Arabiya', 'Sky News Arabia', 'Al Jazeera Arabic'] }, ['Al Jazeera English', 'CNBC Arabia', 'Sky News Arabia', 'Al Jazeera Arabic']],
  ];
  for (const [label, seed, expect] of seeds) {
    const ctx = await browser.newContext({ viewport: vp, isMobile: mobile, hasTouch: mobile, ignoreHTTPSErrors: true });
    await ctx.route(/workers\.dev/, r => r.abort());
    if (ROOT) await ctx.route(/^http:\/\/localhost:8765\//, r => { let p = new URL(r.request().url()).pathname; if (p.endsWith('/')) p += 'index.html'; const f = ROOT + p;
      if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) return r.fulfill({ status: 404, body: '' });
      r.fulfill({ status: 200, contentType: { html: 'text/html', js: 'text/javascript', css: 'text/css', json: 'application/json', geojson: 'application/json' }[f.split('.').pop()] || 'application/octet-stream', body: fs.readFileSync(f) }); });
    await ctx.addInitScript(s => { if (sessionStorage.getItem('tvSeeded')) return; sessionStorage.setItem('tvSeeded', '1'); localStorage.clear(); for (const [k, v] of Object.entries(s)) localStorage.setItem(k, JSON.stringify(v)); }, seed);
    const pg = await ctx.newPage();
    await pg.goto(BASE, { waitUntil: 'domcontentloaded' });
    await pg.waitForTimeout(3000);
    if (!await pg.evaluate(() => !!window.MenaTV)) { await pg.addScriptTag({ url: 'tv.js' }); await pg.waitForTimeout(1500); }
    if (expect === 'sel') {
      const sel = await pg.evaluate(() => ({ sel: JSON.parse(localStorage.getItem('menaTvSel')), v: JSON.parse(localStorage.getItem('menaTvSelV')) }));
      check(JSON.stringify(sel) === JSON.stringify({ sel: [0, 10, 3], v: 2 }), `${name}: migration "${label}" converts old CH indices (${JSON.stringify(sel)})`);
      await ctx.close(); continue;
    }
    const slots = await pg.evaluate(() => window.MenaTV.state().slots);
    const stored = await pg.evaluate(() => JSON.parse(localStorage.getItem('menaTv.v1') || 'null')?.slots);
    if (expect) check(JSON.stringify(slots) === JSON.stringify(expect), `${name}: migration "${label}" -> ${slots.join(', ')}`);
    else check(new Set(slots).size === 4 && !slots.some(n => ['Asharq News', 'France 24 English', 'Al Arabiya'].includes(n)) && slots.includes('Asharq Bloomberg'), `${name}: migration "${label}" is de-duplicated (${slots.join(', ')})`);
    check(JSON.stringify(stored) === JSON.stringify(slots), `${name}: migration "${label}" is saved back`);
    await ctx.close();
  }
}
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

  // The Today player card was retired; Live TV lives under News (#tv), and #overview/live-tv redirects there.
  await page.evaluate(() => { location.hash = 'overview/live-tv'; });
  await page.waitForSelector('#tvWallMount .tv-slot');
  check(await page.evaluate(() => location.hash === '#tv'), `${name}: #overview/live-tv redirects to #tv`);

  // Wall + directory.
  check(await page.evaluate(() => document.querySelectorAll('#tvWallMount .tv-slot').length) === 4, `${name}: wall has 4 slots`);
  const rows = await page.evaluate(() => [...document.querySelectorAll('#tvDir tbody tr')].map(r => [r.querySelector('th').firstChild.textContent, r.querySelector('[data-tv-funding]')?.textContent]));
  check(rows.length >= 10 && rows.every(r => r[1]), `${name}: directory lists ${rows.length} channels, each with an ownership label`);
  check(rows.length === 15, `${name}: directory lists 15 channels (${rows.length})`);
  check(!rows.some(r => ['France 24 English', 'Al Arabiya', 'Asharq News'].includes(r[0])), `${name}: directory has no France 24 English, Al Arabiya or Asharq News`);
  check(rows.some(r => r[0] === 'Asharq Bloomberg') && rows.some(r => r[0] === 'CNBC Arabia' && /franchise/.test(r[1])), `${name}: directory has Asharq Bloomberg and CNBC Arabia (franchise label)`);
  check(JSON.stringify(await page.evaluate(() => window.MenaTV.state().slots)) === JSON.stringify(['Al Jazeera English', 'CNBC Arabia', 'Bloomberg TV', 'Asharq Bloomberg']), `${name}: default wall is AJE, CNBC Arabia, Bloomberg TV, Asharq Bloomberg`);
  check(await page.evaluate(() => !/Channel list not available/.test(document.getElementById('tvWallMount').textContent)), `${name}: no empty "Channel list not available" slot`);
  check(rows.some(r => r[0] === 'Al Jazeera English' && /Qatar-funded/.test(r[1])), `${name}: directory marks AJE Qatar-funded`);
  await page.click('[data-tv-slotplay="0"]');
  await page.waitForTimeout(500);
  const w = await page.evaluate(() => document.querySelector('[data-tv-slotstage="0"] iframe')?.src || '');
  check(/youtube-nocookie\.com\/embed\/.*mute=1/.test(w), `${name}: wall slot plays muted nocookie embed`);
  await page.screenshot({ path: `${OUT}${name}-wall.png` });
  await page.screenshot({ path: `${OUT}${name}-wall-full.png`, fullPage: true });
  // No non-allowlisted hls in tv.json.
  const hls = await page.evaluate(async () => { const t = await (await fetch('data/tv.json')).json(); return Object.entries(t.channels).filter(([, c]) => c.hls).map(([n]) => n).sort(); });
  check(JSON.stringify(hls) === JSON.stringify(['Al Jazeera Arabic', 'Al Jazeera English', 'DW News']), `${name}: tv.json hls only for allowlist (${hls.join(', ')})`);
  check(await page.evaluate(() => /Opt-in\. Direct streams are offered only for/.test(document.querySelector('[data-tv-mode="direct"]')?.title || '')), `${name}: direct-stream tooltip is built from the allowlist`);
  await ctx.close();
  await migrationChecks(name, vp, mobile);
  check(errors.length === 0, `${name}: no page errors ${errors.slice(0, 2).join(' | ')}`);
}
await browser.close();
console.log(fails.length ? `\n${fails.length} FAILED` : '\nALL PASSED');
process.exit(fails.length);
