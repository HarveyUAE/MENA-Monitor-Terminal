// Today acceptance smoke: briefing, map, desk panels, navigation, command line and themes.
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
  const browser = await chromium.launch({
    ...(proxy ? {proxy:{server:proxy,bypass:'localhost,127.0.0.1'}} : {}),
    ...(process.env.CHROMIUM_PATH ? {executablePath:process.env.CHROMIUM_PATH} : {}),
  });
  for (const [name, vp, mobile] of [['desktop', { width: 1440, height: 900 }, false], ['mobile', { width: 390, height: 844 }, true]]) {
    const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: 1, isMobile: mobile, hasTouch: mobile, ignoreHTTPSErrors: true });
    if (process.env.SERVE_ROOT) await ctx.route(url => url.origin !== new URL(BASE).origin, route => route.abort());
    else await ctx.route(/workers\.dev/, async r => {
      try {
        const res = await r.fetch();
        await r.fulfill({response:res,headers:{...res.headers(),'access-control-allow-origin':'*'}});
      } catch { await r.abort(); }
    });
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
    if (process.env.SERVE_ROOT) {
      const snapshot = JSON.parse(fs.readFileSync(path.join(process.env.SERVE_ROOT,'data/feed.json'),'utf8'));
      const now = new Date(snapshot.lastSuccessfulCheck || snapshot.checkedAt);
      await page.clock.setFixedTime(new Date(+now + 15 * 60000));
    }
    await page.goto(BASE, { waitUntil: 'domcontentloaded' });
    await page.locator('#todayLead h3 a').first().waitFor();
    await page.locator('#watchOpenMap').waitFor();
    await page.waitForFunction(() =>
      [...document.querySelectorAll('[data-desk][data-prov]')].every(el => /[0-9]/.test(el.dataset.asof || ''))
    );
    await page.screenshot({ path: OUT + `today-${name}.png` });
    // Mount points and fold
    const T = await page.evaluate(() => {
      const top = selector => document.querySelector(selector)?.getBoundingClientRect().top ?? Infinity;
      const links = [...document.querySelectorAll('#todayLead h3 a, #todayLeadMore h3 a')];
      return {
        mounts: ['footUpdated','todayChanges','todayLead','todayEvents','todayNext','todayWatchlist','eventImplications','tvWallMount','exposureMount','watchBroadcastCard'].filter(id => !document.getElementById(id)),
        leadTop: top('#todayLead h3'), mapTop: top('#watchOpenMap'), moreTop: top('#todayLeadMore'), nextTop: top('#todayNext'),
        left: document.querySelector('.today-briefing').getBoundingClientRect().left,
        mapLeft: document.querySelector('.today-map').getBoundingClientRect().left,
        links: links.map(link => link.getAttribute('href')), ih: innerHeight,
        deskOpen: document.getElementById('todayDesk').open,
        period: document.getElementById('todayPeriod').textContent,
        unlabelled: document.querySelectorAll('[data-desk]:not([data-prov])').length,
        desk: document.querySelectorAll('[data-desk]').length,
        noDate: [...document.querySelectorAll('[data-desk][data-prov]')].filter(e => !/\d/.test(e.dataset.asof || '')).length,
        tabs: document.querySelectorAll('#mtabs a').length,
        sw: document.documentElement.scrollWidth, iw: innerWidth,
        stale: window.MenaProv?.stale('scores', '27 Nov 2026', Date.parse('2026-12-02T16:00:00Z')),
        fresh: window.MenaProv?.stale('snapshot', '2026-12-02T15:25:00Z', Date.parse('2026-12-02T16:00:00Z')),
      };
    });
    check(!T.mounts.length, `${name}: mount points present (${T.mounts.join(',') || 'all'})`);
    check(T.leadTop < T.ih && T.leadTop < T.nextTop, `${name}: lead is above the fold and before calendar`);
    check(T.links.length > 0 && T.links.length <= 3 && T.links.every(link => link.startsWith('#event/')), `${name}: up to three headlines link to internal briefings`);
    check(T.mapTop < T.ih && (mobile ? T.mapTop > T.leadTop && T.mapTop < T.moreTop : T.mapLeft > T.left), `${name}: map is discoverable in the responsive layout`);
    check(!T.deskOpen && T.period === 'Last 24 hours', `${name}: first visit opens the briefing with desk panels collapsed`);
    check(T.unlabelled === 0 && T.desk > 8, `${name}: every [data-desk] panel is stamped (${T.desk} panels, ${T.unlabelled} unlabelled)`);
    check(T.noDate === 0, `${name}: every desk panel carries an as-of date attribute`);
    check(T.tabs <= 6, `${name}: <=6 primary nav items (${T.tabs})`);
    check(T.stale === 'dated' && T.fresh === 'fresh', `${name}: MenaProv.stale thresholds`);
    check(T.sw <= T.iw + 1, `${name}: no horizontal page scroll (${T.sw}/${T.iw})`);
    const headline = page.locator('#todayLead h3 a').first();
    await headline.click();
    await page.getByRole('heading',{name:'Reporting timeline'}).waitFor();
    await page.getByRole('link',{name:'Back to Today'}).click();
    check(await headline.evaluate(el => document.activeElement === el), `${name}: Back to Today restores headline focus`);
    await page.locator('[data-watch-scope="hormuz"]').click();
    check((await page.locator('#watchOpenMap').getAttribute('href')).startsWith('#map/'), `${name}: map preview has a shareable focused view`);
    await page.locator('[data-watch-scope="all"]').click();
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
      check(await page.locator('#feed > .item a.t[href^="#event/"]').count() > 0, 'desktop: wire headlines use internal briefings');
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
    // Footnote: one quiet Updated time, no visible provenance chips
    await page.evaluate(() => { location.hash = 'overview/changes'; });
    await page.locator('#todayDesk[open]').waitFor();
    check(await page.evaluate(() => /^Updated \d{1,2} [A-Z][a-z]{2}, \d{2}:\d{2} Dubai$/.test(document.getElementById('footUpdated')?.textContent || '')), `${name}: footnote shows a single Updated time`);
    check(await page.evaluate(() => document.querySelectorAll('main .prov').length === 0), `${name}: no visible provenance chips`);
    check(errors.length === 0, `${name}: no page errors ${errors.slice(0, 3).join(' | ')}`);
    await ctx.close();
  }
  await browser.close();
  console.log(fails.length ? `\n${fails.length} FAILED` : '\nall passed');
  process.exit(fails.length);
})();
