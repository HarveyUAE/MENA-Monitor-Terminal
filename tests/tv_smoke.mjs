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
  // Supply a local video track so an empty src cannot fail before the injected error.
  // External playback itself is controlled by the broadcaster.
  await ctx.addInitScript(() => {
    const canPlay=HTMLMediaElement.prototype.canPlayType;
    HTMLMediaElement.prototype.canPlayType=function(type){
      return type==="application/vnd.apple.mpegurl"?"":canPlay.call(this,type);
    };
    window.Hls = class {
      static isSupported() { return true; }
      static Events = { ERROR: "error" };
      on() {}
      loadSource() {}
      attachMedia(video) {
        const canvas=document.createElement("canvas");
        const ctx=canvas.getContext("2d");
        this.stream=canvas.captureStream(1);
        video.srcObject=this.stream;
        ctx.fillRect(0,0,canvas.width,canvas.height);
      }
      destroy() { this.stream?.getTracks().forEach(track=>track.stop()); }
    };
  });
  await ctx.route(/youtube-nocookie\.com/, r => r.fulfill({ body: "<html></html>", contentType: "text/html" }));
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto(BASE, { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(3000);
  // The shell may not load tv.js yet; add it when absent (it no-ops if already present).
  if (!await page.evaluate(() => !!window.MenaTV)) { await page.addScriptTag({ url: 'tv.js' }); await page.waitForTimeout(1500); }
  check(await page.evaluate(() => !!window.MenaTV), `${name}: window.MenaTV present`);

  // Far below the screen, the card must not stream.
  const far = await page.evaluate(() => { const box = document.getElementById('tvCardStage');
    return { below: !box?.getClientRects().length || box.getBoundingClientRect().top > innerHeight + 200, players: document.querySelectorAll('#watchBroadcastCard :is(video, iframe)').length }; });
  check(far.below && far.players === 0, `${name}: no stream while the TV card is off screen (${JSON.stringify(far)})`);

  // Use the public deep link to reveal the optional player.
  await page.evaluate(() => { location.hash='overview/live-tv'; });
  await page.waitForSelector('#watchBroadcastCard video');
  // Card: muted autoplay on Today, then same-channel YouTube fallback.
  await page.evaluate(() => document.getElementById('watchBroadcastCard')?.scrollIntoView());
  check(await page.evaluate(() => {
    const v = document.querySelector('#watchBroadcastCard video');
    return v?.muted && v.autoplay && v.playsInline && v.controls && v.srcObject?.active;
  }), `${name}: muted inline autoplay with controls`);
  const own = await page.evaluate(() => document.querySelector('#watchBroadcastCard [data-tv-funding]')?.textContent);
  check(/Qatar-funded/.test(own || ''), `${name}: AJE card shows "Qatar-funded" (${own})`);
  await page.dispatchEvent('#watchBroadcastCard video', 'error');
  await page.waitForTimeout(800);
  const src = await page.evaluate(() => document.querySelector('#watchBroadcastCard iframe')?.src || '');
  check(/^https:\/\/www\.youtube-nocookie\.com\/embed\/[\w-]{11}\?.*mute=1/.test(src), `${name}: card iframe is youtube-nocookie with mute=1 (${src.slice(0, 80)})`);
  await page.evaluate(() => document.getElementById('watchBroadcastCard').scrollIntoView()); await page.screenshot({ path: `${OUT}${name}-card-playing.png` });

  await page.frameLocator('#watchBroadcastCard iframe').locator('body').evaluate(() => {
    parent.postMessage(JSON.stringify({event: "onError", info: 100}), "*");
  });
  await page.click('#watchBroadcastCard [data-tv-cardplay]', { timeout: 5000 });
  await page.waitForSelector('#watchBroadcastCard video');
  // Scope switch changes channel.
  const before = await page.evaluate(() => window.MenaTV.state().channel);
  await page.evaluate(() => document.dispatchEvent(new CustomEvent('mena:scope', {detail: {scope: 'redsea'}})));
  await page.waitForTimeout(600);
  const red = await page.evaluate(() => window.MenaTV.state());
  check(before === 'Al Jazeera English' && red.channel === 'Al Hadath', `${name}: scope Red Sea selects Al Hadath (${before} -> ${red.channel})`);
  await page.evaluate(() => document.getElementById('watchBroadcastCard').scrollIntoView());
  await page.waitForSelector('#watchBroadcastCard iframe', { timeout: 5000 }).catch(() => {});
  check(await page.evaluate(() => document.querySelector('#watchBroadcastCard iframe')?.dataset.tvFrame === 'Al Hadath'), `${name}: scope change replaces the previous player`);
  await page.evaluate(() => document.dispatchEvent(new CustomEvent('mena:scope', {detail: {scope: 'sanctions'}})));
  await page.waitForTimeout(400);
  check(await page.evaluate(() => window.MenaTV.state().channel) === 'Bloomberg TV', `${name}: scope Gulf sanctions selects Bloomberg TV`);
  const heads = await page.evaluate(() => document.querySelectorAll('#tvCardHeads li').length);
  check(heads >= 1 && heads <= 3, `${name}: scope headlines shown (${heads})`);
  await page.evaluate(() => document.dispatchEvent(new CustomEvent('mena:scope', {detail: {scope: 'all'}})));
  await page.waitForTimeout(400);

  // Manual pick turns Follow scope off.
  // The desk card shows the player and the channel select only; compare buttons, lead story and headlines stay on the wall.
  check(await page.evaluate(() => ['#tvCardHeads', '#tvCardLead', '#watchBroadcastCard .tv-alts'].every(q => { const e = document.querySelector(q); return !e || getComputedStyle(e).display === 'none'; })), `${name}: desk card hides compare buttons, lead story and headlines`);
  const alt = await page.evaluate(() => [...document.querySelectorAll('#tvCardSel option')].map(o => o.value).find(v => v !== 'Al Hadath' && v !== window.MenaTV.state().channel));
  await page.selectOption('#tvCardSel', alt);
  await page.evaluate(() => document.dispatchEvent(new CustomEvent('mena:scope', {detail: {scope: 'redsea'}})));
  await page.waitForTimeout(300);
  check(await page.evaluate(() => window.MenaTV.state().channel) !== 'Al Hadath', `${name}: manual pick pauses follow-scope`);
  await page.evaluate(() => window.MenaTV.setScope('all'));
  await page.evaluate(() => document.getElementById('watchBroadcastCard').scrollIntoView()); await page.screenshot({ path: `${OUT}${name}-card.png` });

  // Stops when the view is hidden.
  await page.evaluate(() => window.MenaTV.select('Al Jazeera English'));
  await page.waitForSelector('#watchBroadcastCard video');
  await page.waitForTimeout(300);
  await page.evaluate(() => { location.hash = 'tv'; });
  await page.waitForTimeout(800);
  check(await page.evaluate(() => !document.querySelector('#watchBroadcastCard :is(iframe, video)')), `${name}: card player stops when the view is hidden`);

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
