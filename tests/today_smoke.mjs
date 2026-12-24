// Today acceptance smoke: briefing, map, desk panels, navigation, command line and themes.
// Usage: node tests/today_smoke.mjs [baseUrl] [outDir]
// Set SERVE_ROOT=<repo> to serve the files from disk through page routes at http://localhost:8765/ (no http server needed).
// Exit code = number of failed checks.
import {openPanel, openMenu} from './lib/today_panels.mjs';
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
  // Lower panels start folded on a phone. These checks read their contents, so open them as a returning reader would.
  await ctx.addInitScript(() => { try { localStorage.setItem('menaTodayOpen.v1', JSON.stringify(["#todayInsightsPulse","#todayImpl","#todayChokeFreight","#todayBreakevens",".pulse-impact","#todayRisk",".today-briefing"])); } catch { /* blank frame */ } });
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
    await page.locator('#todayLead h3 a').first().waitFor({ state: 'attached' });
    await page.locator('#watchOpenMap').waitFor({ state: 'attached' });
    await page.waitForFunction(() =>
      [...document.querySelectorAll('[data-desk][data-prov]')].every(el => /[0-9]/.test(el.dataset.asof || ''))
    );
    if (process.env.SERVE_ROOT) await page.locator('#mapFallback svg').waitFor();
    await page.screenshot({ path: OUT + `today-${name}.png` });
    // Mount points and fold
    await openPanel(page, 'regional');
    await page.evaluate(() => scrollTo(0, 0));
    const T = await page.evaluate(() => {
      const top = selector => document.querySelector(selector)?.getBoundingClientRect().top ?? Infinity;
      const links = [...document.querySelectorAll('#todayLead h3 a')];
      return {
        mounts: ['footUpdated','todayChanges','todayLead','todayEvents','todayNext','todayWatchlist','tvWallMount','exposureMount','watchBroadcastCard'].filter(id => !document.getElementById(id)),
        g60Top: top('#gulf60'), g60Links: document.querySelectorAll('#g60List a[href^="#event/"]').length, leadTop: top('#todayLead h3'), mapTop: top('.today-map'), moreTop: top('#todayLeadMore'), nextTop: top('#todayNext'),
        stripTop: top('#todayStrip'), mapBottom: document.querySelector('.today-map').getBoundingClientRect().bottom,
        left: document.querySelector('.today-briefing').getBoundingClientRect().left,
        mapLeft: document.querySelector('.today-map').getBoundingClientRect().left,
        links: links.map(link => link.getAttribute('href')), ih: innerHeight,
        deskOpen: document.getElementById('todayDesk').open,
        period: document.getElementById('todayPeriod').textContent,
        unlabelled: document.querySelectorAll('[data-desk]:not([data-prov])').length,
        desk: document.querySelectorAll('[data-desk]').length,
        noDate: [...document.querySelectorAll('[data-desk][data-prov]')].filter(e => !/\d/.test(e.dataset.asof || '')).length,
        tabs: [...document.querySelectorAll('#mtabs a')].map(a=>a.dataset.v).join(','),
        sw: document.documentElement.scrollWidth, iw: innerWidth,
        stale: window.MenaProv?.stale('scores', '23 Nov 2026', Date.parse('2026-12-02T16:00:00Z')),
        fresh: window.MenaProv?.stale('snapshot', '2026-12-02T15:25:00Z', Date.parse('2026-12-02T16:00:00Z')),
      };
    });
    check(!T.mounts.length, `${name}: mount points present (${T.mounts.join(',') || 'all'})`);
    check(T.g60Top < T.ih && T.g60Links > 0 && T.g60Top < T.leadTop, `${name}: the Gulf headlines open the page above the fold, before more reporting`);
    check(await page.locator(".g60-dev").evaluateAll(rows => rows.every(row => !row.querySelector(".g60-pin") || row.querySelector(".g60-pin").getBoundingClientRect().bottom <= row.querySelector("h3").getBoundingClientRect().top)), name + " map actions clear of headlines");
    check(T.links.length > 0 && T.links.length <= 3 && T.links.every(link => link.startsWith('#event/')), `${name}: up to three headlines link to internal briefings`);
    check(Number.isFinite(T.mapTop) && T.mapTop < T.leadTop && (mobile || T.mapTop < T.ih), `${name}: the compact map sits with the brief${mobile ? '' : ' above the fold'}`);
    await openPanel(page, 'theatres');
    check(await page.evaluate(() => document.querySelector('#todayStrip').getBoundingClientRect().top > document.querySelector('.today-map').getBoundingClientRect().bottom), `${name}: lead and map precede the theatre summary`);
    check(!T.deskOpen && T.period === 'Last 24 hours', `${name}: first visit opens the briefing with desk panels collapsed`);
    check(T.unlabelled === 0 && T.desk > 8, `${name}: every [data-desk] panel is stamped (${T.desk} panels, ${T.unlabelled} unlabelled)`);
    check(T.noDate === 0, `${name}: every desk panel carries an as-of date attribute`);
    check(T.tabs === 'overview,wires,scenarios,markets', `${name}: direct primary routes (${T.tabs})`);
    check(T.stale === 'dated' && T.fresh === 'fresh', `${name}: MenaProv.stale thresholds`);
    check(T.sw <= T.iw + 1, `${name}: no horizontal page scroll (${T.sw}/${T.iw})`);
    await openPanel(page, 'regional');
    const headline = page.locator('#todayLead h3 a').first(), headlineHref = await headline.getAttribute('href');
    await headline.click();
    await page.locator('.rd-scorecard').first().waitFor();
    await page.locator("#rdTlH").waitFor();
    await page.locator('#storyReaderClose').click();
    // By link, not by node: a data refresh can repaint the list between finding the link and comparing it.
    check(await page.evaluate(href => document.activeElement.matches('#todayLead h3 a') && document.activeElement.getAttribute('href') === href, headlineHref), `${name}: Back to Today restores headline focus`);
    await openMenu(page, 'mapMenu');
    await page.locator('[data-watch-scope="hormuz"]').click();
    check((await page.locator('#glanceMap').getAttribute('href')).startsWith('#map/'), `${name}: map preview has a shareable focused view`);
    await page.locator('[data-watch-scope="all"]').click();
    await page.locator('#glanceMap').click();
    await page.locator('#mapPresetSel').waitFor();
    if (process.env.SERVE_ROOT) {
      const fallback = page.locator('#mapFallback svg');
      await fallback.waitFor();
      check(await fallback.getAttribute('preserveAspectRatio') === 'xMidYMid meet', `${name}: static map keeps the full visible extent`);
    }
    check(await page.locator('.map-bar').evaluate(bar => bar.scrollWidth <= bar.clientWidth + 1), `${name}: map toolbar fits its container`);
    check(await page.locator('#mapLayerToggle').getAttribute('aria-expanded') === 'false', `${name}: map initially leaves layers collapsed`);
    await page.locator('#mapLayerToggle').click();
    const layer = page.locator('#mapLayers [data-map-layer]').first();
    const before = await page.locator('#mapLayerCount').innerText();
    await layer.click();
    check(await page.locator('#mapLayerCount').innerText() !== before, `${name}: layer count updates`);
    await page.locator('#mapLayerReset').click();
    check(await page.locator('#mapPresetSel').inputValue() === 'default', `${name}: reset restores Developments`);
    await page.locator('#mapLayerClose').click();
    check(await page.locator('#mapLayerToggle').evaluate(el => document.activeElement === el), `${name}: Done returns focus`);
    await page.locator('#mapLayerToggle').click();
    await layer.focus();
    await page.keyboard.press('Escape');
    check(await page.locator('#mapLayerToggle').evaluate(button => button.getAttribute('aria-expanded') === 'false' && document.activeElement === button), `${name}: closing layers restores focus`);
    await page.locator('#mapPresetSel').selectOption('shipping');
    if (await page.isVisible('#mapWindowSel')) await page.locator('#mapWindowSel').selectOption('7d');
    else await page.click('#mapRange [data-range="7d"]');
    await page.waitForFunction(() => location.hash.startsWith('#map/7d/shipping'));
    check(await page.evaluate(() => location.hash.startsWith('#map/7d/shipping')), `${name}: map toolbar updates the shareable preset and time window`);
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
    await page.evaluate(() => { location.hash = 'wires'; });
    await page.click('#newsBriefingMode');
    await page.waitForSelector('#feed > .sc a.sc-title[href^="#wires/story/"]');
    const publisherReady = link => link.getAttribute('href') === link.dataset.wireUrl &&
      link.protocol === 'https:' && link.target === '_blank' && link.relList.contains('noopener');
    check(await page.locator('#feed .sc a.publisher-link').first().evaluate(publisherReady),
      name + ' briefing links directly to publisher alongside internal headline');
    await page.click('#newsHeadlineMode');
    check(await page.locator('#feed .sc-wire a.publisher-link').first().evaluate(publisherReady),
      name + ' wire rows keep a direct link to the original report');
    check(await page.locator('#feed .sc-wire a.sc-title[href^="#wires/story/"]').first().isVisible(),
      name + ' wire headlines open the story page');
    await page.click('#newsBriefingMode');
    if (!mobile) {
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
    if (mobile) {
      await page.evaluate(() => { location.hash = "overview"; });
      await page.click("#jumpChanges");
      await page.waitForURL("**/#overview/changes");
      // hashchange handles scrolling after the URL has changed.
      await page.waitForFunction(()=>document.activeElement?.id==="todayChangesTitle");
      check(await page.locator("#todayChangesTitle").evaluate(el => el.getBoundingClientRect().top >= 0 && el.getBoundingClientRect().bottom < innerHeight), "Mobile shortcut lands on the visible change heading");
    }
    // Change log link lands on the What changed block (no longer inside the collapsed desk panels); footnote: one quiet Updated time, no visible provenance chips
    await page.evaluate(() => { location.hash = 'overview/changes'; });
    await page.locator('#todayChanges').waitFor();
    check(await page.evaluate(() => /^Wire last fetched \d{1,2} [A-Z][a-z]{2}, \d{2}:\d{2} Dubai$/.test(document.getElementById('footUpdated')?.textContent || '')), `${name}: footnote shows a single Updated time`);
    check(await page.evaluate(() => document.querySelectorAll('main .prov').length === 0), `${name}: no visible provenance chips`);
    // The live page survives a mismatched RSS excerpt even if retained feed data bypasses normalisation.
    await page.evaluate(() => { location.hash = 'overview'; });
    await page.locator('.view[data-view="overview"]').waitFor();
    await page.evaluate(() => {
      const t = new Date().toISOString();
      const excerpt = 'Naval forces say the Strait of Hormuz is free of mines.';
      const items = [
        {eventKey:'live-blog', title:'Hezbollah calls for protests before Lebanon cabinet meeting', summary:excerpt,
          url:'https://example.org/region-war-live-updates-december-10', theatre:'lebanon', t},
        {eventKey:'direct', title:'Hospitals reopen in Sudan after months of repairs', summary:'Doctors returned to two rebuilt hospitals in Sudan.',
          url:'https://example.org/sudan-hospitals-reopen', theatre:'sudan', t},
      ];
      const events = items.map(report => ({key:report.eventKey, title:report.title, theatre:report.theatre, last:t, items:[report.url]}));
      document.dispatchEvent(new CustomEvent('mena:feed-updated', {detail:{events, items}}));
    });
    await openPanel(page, 'regional');
    await page.locator('#todayLead h3').getByText('Hezbollah calls for protests before Lebanon cabinet meeting').waitFor();
    check(await page.locator('#todayLead li:first-child .today-context').count() === 0, `${name}: a live-blog excerpt about a different event is omitted`);
    check(await page.locator('#todayLead li:not(:first-child) .today-context').count() === 0, `${name}: unapproved feed text stays headline-only even for a plausible direct report`);
    check(errors.length === 0, `${name}: no page errors ${errors.slice(0, 3).join(' | ')}`);
    await ctx.close();
  }
  await browser.close();
  console.log(fails.length ? `\n${fails.length} FAILED` : '\nall passed');
  process.exit(fails.length);
})();
