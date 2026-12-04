// Package A acceptance smoke: Today layout, provenance labels, navigation, command line, themes.
// Usage: node tests/today_smoke.mjs [baseUrl] [outDir]
// Set SERVE_ROOT=<repo> to serve the files from disk through page routes at http://localhost:8765/ (no http server needed).
// Exit code = number of failed checks.
import { chromium } from 'playwright';
import { fileURLToPath } from 'node:url';
import fs from 'node:fs';
import path from 'node:path';
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const BASE = process.argv[2] || 'http://localhost:8765/';
const OUT = (process.argv[3] || path.join(__dirname, 'out')) + '/';
const fails = [];
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) fails.push(msg); };
const TYPES = { html: 'text/html', js: 'text/javascript', css: 'text/css', json: 'application/json', geojson: 'application/json' };
const VIEWS = ['overview','map','following','situation','alerts','scenarios','scorecards','markets','event','wires','brief','reports','tv','review','theatres','countries','method','ask'];
(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const proxy = process.env.HTTPS_PROXY || process.env.https_proxy;
  const browser = await chromium.launch(proxy ? { proxy: { server: proxy, bypass: 'localhost,127.0.0.1' } } : {});
  for (const [name, vp, mobile] of [['desktop', { width: 1440, height: 900 }, false], ['mobile', { width: 390, height: 844 }, true]]) {
    const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: 1, isMobile: mobile, hasTouch: mobile, ignoreHTTPSErrors: true });
    await ctx.route(/workers\.dev/, async r => { try { const res = await r.fetch(); await r.fulfill({ response: res, headers: { ...res.headers(), 'access-control-allow-origin': '*' } }); } catch { await r.abort(); } });
    if (process.env.SERVE_ROOT) await ctx.route(/^http:\/\/localhost:8765\//, r => {
      let p = new URL(r.request().url()).pathname; if (p.endsWith('/')) p += 'index.html';
      const f = process.env.SERVE_ROOT + p;
      if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) return r.fulfill({ status: 404, body: '' });
      r.fulfill({ status: 200, contentType: TYPES[f.split('.').pop()] || 'application/octet-stream', body: fs.readFileSync(f) });
    });
    const page = await ctx.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource|GL Driver|CORS/.test(m.text())) errors.push(m.text()); });
    await page.goto(BASE, { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(7000);
    await page.screenshot({ path: OUT + `today-${name}.png` });
    // Mount points and fold
    const T = await page.evaluate(() => {
      const top = id => document.getElementById(id)?.getBoundingClientRect().top ?? 1e9;
      const rows = [...document.querySelectorAll('#todayEvents .ev, #todayEvents .te-row')].filter(r => { const b = r.getBoundingClientRect(); return b.height > 0 && b.bottom <= innerHeight; }).length;
      return {
        mounts: ['todayStatus','todayChanges','todayEvents','todayNext','todayWatchlist','eventImplications','tvWallMount','exposureMount','watchBroadcastCard'].filter(id => !document.getElementById(id)),
        changesTop: top('todayChanges'), eventsTop: top('todayEvents'), nextTop: top('todayNext'), statusTop: top('todayStatus'), rows, ih: innerHeight,
        unlabelled: document.querySelectorAll('[data-desk]:not([data-prov])').length,
        desk: document.querySelectorAll('[data-desk]').length,
        noDate: [...document.querySelectorAll('[data-desk][data-prov]')].filter(e => !/\d/.test(e.querySelector('.prov')?.textContent || '')).length,
        tabs: document.querySelectorAll('#mtabs a').length,
        sw: document.documentElement.scrollWidth, iw: innerWidth,
        stale: window.MenaProv?.stale('scores', '27 Nov 2026', Date.parse('2026-12-02T16:00:00Z')),
        fresh: window.MenaProv?.stale('snapshot', '2026-12-02T15:25:00Z', Date.parse('2026-12-02T16:00:00Z')),
      };
    });
    check(!T.mounts.length, `${name}: mount points present (${T.mounts.join(',') || 'all'})`);
    check(T.statusTop < T.ih && T.changesTop < T.ih, `${name}: status line and change log above the fold`);
    if (!mobile) { check(T.eventsTop < T.ih && T.nextTop < T.ih, 'desktop: events and next-7-days above the fold'); check(T.rows >= 8, `desktop: >=8 event rows visible without scrolling (${T.rows})`); }
    check(T.unlabelled === 0 && T.desk > 8, `${name}: every [data-desk] panel is stamped (${T.desk} panels, ${T.unlabelled} unlabelled)`);
    check(T.noDate === 0, `${name}: every automated chip carries a date`);
    check(T.tabs <= 6, `${name}: <=6 primary nav items (${T.tabs})`);
    check(T.stale === 'dated' && T.fresh === 'fresh', `${name}: MenaProv.stale thresholds`);
    check(T.sw <= T.iw + 1, `${name}: no horizontal page scroll (${T.sw}/${T.iw})`);
    // Old hashes route
    let bad = [];
    for (const v of VIEWS) {
      await page.evaluate(h => { location.hash = h; }, v);
      await page.waitForTimeout(150);
      const shown = await page.evaluate(() => [...document.querySelectorAll('.view:not([hidden])')].map(x => x.dataset.view));
      const ok = v === 'review' ? shown[0] === 'method' || shown[0] === 'review' : shown.length === 1 && shown[0] === v;
      if (!ok) bad.push(v + '->' + shown.join('+'));
    }
    check(!bad.length, `${name}: all 18 old hashes route (${bad.join(', ') || 'ok'})`);
    await page.evaluate(() => { location.hash = 'exposure'; }); await page.waitForTimeout(150);
    check(await page.evaluate(() => !document.querySelector('.view[data-view="exposure"]').hidden), `${name}: exposure view routes`);
    if (!mobile) {
      // Wire density
      await page.evaluate(() => { location.hash = 'wires'; }); await page.waitForTimeout(800);
      const rows = await page.evaluate(() => [...document.querySelectorAll('#feed > .item')].filter(r => { const b = r.getBoundingClientRect(); return b.top >= 0 && b.bottom <= innerHeight; }).length);
      check(rows >= 25, `desktop: >=25 wire rows visible at 1440x900 (${rows})`);
      await page.screenshot({ path: OUT + 'wires-desktop.png' });
      // Command line
      const cmd = async text => {
        await page.evaluate(() => { location.hash = 'overview'; }); await page.waitForTimeout(150);
        await page.keyboard.press('/'); await page.waitForSelector('#cmd[open]');
        await page.fill('#cmdIn', text); await page.waitForTimeout(150); await page.keyboard.press('Enter'); await page.waitForTimeout(500);
        return page.evaluate(() => location.hash);
      };
      check((await cmd('IR SC')) === '#scorecards/IR', 'command: IR SC opens the Iran scorecard');
      await page.keyboard.press('Escape');
      check((await cmd('HORMUZ')) === '#theatres/hormuz', 'command: HORMUZ opens the theatre');
      await page.keyboard.press('Escape');
      check((await cmd('TV REDSEA')) === '#tv', 'command: TV REDSEA goes to TV');
      check((await cmd('CHG')) === '#overview/changes', 'command: CHG goes to the change log');
      await page.evaluate(() => { location.hash = 'overview'; }); await page.waitForTimeout(150);
      await page.keyboard.press('/'); await page.waitForSelector('#cmd[open]'); await page.fill('#cmdIn', '?'); await page.waitForTimeout(200);
      check(await page.evaluate(() => document.querySelectorAll('#cmdRes [role=option]').length >= 10), 'command: ? lists the commands');
      await page.keyboard.press('Escape'); await page.keyboard.press('Escape');
      // Terminal theme
      await page.evaluate(() => document.querySelector('[data-cs="terminal"]').click());
      check(await page.evaluate(() => document.documentElement.dataset.skin === 'terminal' && getComputedStyle(document.body).backgroundColor === 'rgb(5, 6, 7)'), 'theme: Terminal skin applies near-black background');
      await page.screenshot({ path: OUT + 'terminal-desktop.png' });
      await page.evaluate(() => document.querySelector('[data-cs="light dark"]').click());
    }
    // Provenance popover
    await page.evaluate(() => { location.hash = 'overview'; }); await page.waitForTimeout(200);
    await page.locator('#todayStatus .prov').first().click();
    check(await page.evaluate(() => !!document.querySelector('.prov-pop')), `${name}: provenance chip opens a popover`);
    check(errors.length === 0, `${name}: no page errors ${errors.slice(0, 3).join(' | ')}`);
    await ctx.close();
  }
  await browser.close();
  console.log(fails.length ? `\n${fails.length} FAILED` : '\nall passed');
  process.exit(fails.length);
})();
