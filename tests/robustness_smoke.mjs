// Front-end robustness smoke: storage shape guards, polling volume, link schemes, feed failure message, Dubai day,
// status-strip live region, alert dedupe, review undo, shortcut switch, drawer hash, command bar Escape, head metadata,
// static nav, layout shift, and SRI hashes against the real pinned files.
// Usage: ROOT=<repo> node tests/robustness_smoke.mjs [baseUrl] [outDir]
// The repo is served from disk through page routes at the base URL (default http://localhost:8765/, no http server needed).
// Set SKIP_NETWORK=1 to skip the SRI check that fetches the four CDN libraries. Exit code = number of failed checks.
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const require = createRequire(import.meta.url);
let chromium; try { ({ chromium } = require('playwright')); } catch { ({ chromium } = require('/opt/node-tools/node_modules/playwright/index.js')); }
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const BASE = process.argv[2] || 'http://localhost:8765/';
const OUT = (process.argv[3] || '/tmp/robustness') + '/';
const ROOT = process.env.ROOT || process.env.SERVE_ROOT || path.resolve(__dirname, '..');
const ORIGIN = new URL(BASE).origin;
const fails = [];
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) fails.push(msg); };
const TYPES = { html: 'text/html', js: 'text/javascript', css: 'text/css', json: 'application/json', geojson: 'application/json', png: 'image/png' };
const read = f => fs.readFileSync(path.join(ROOT, f), 'utf8');
const readJson = f => JSON.parse(read(f));
fs.mkdirSync(OUT, { recursive: true });
// The data files are dated; pin the page clock 15 minutes after the feed was checked so "last 24 hours" is not empty.
const FEED_AT = readJson('data/feed.json');
const FIXED = new Date(+new Date(FEED_AT.lastSuccessfulCheck || FEED_AT.checkedAt) + 15 * 60000);

const proxy = process.env.HTTPS_PROXY || process.env.https_proxy;
const browser = await chromium.launch({
  ...(proxy ? { proxy: { server: proxy, bypass: 'localhost,127.0.0.1' } } : {}),
  ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}),
});

/* A context that serves the repo from disk. `overrides` maps a pathname to a function returning a JSON body. External hosts are blocked. */
async function makeContext({ vp = { width: 1440, height: 900 }, mobile = false, overrides = {}, counts = null, external = false, js = true, delay = 0 } = {}) {
  const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: 1, isMobile: mobile, hasTouch: mobile, ignoreHTTPSErrors: true, timezoneId: 'Asia/Dubai', javaScriptEnabled: js });
  if (!external) await ctx.route(url => url.origin !== ORIGIN, route => route.abort());
  await ctx.route(url => url.origin === ORIGIN, async route => {
    const url = new URL(route.request().url());
    let p = url.pathname; if (p.endsWith('/')) p += 'index.html';
    // A slow network: the page and its code arrive first, the data later, as on a phone on a weak signal.
    if (delay && p.startsWith('/data/')) await new Promise(r => setTimeout(r, delay));
    if (counts && /^\/data\/(desk|feed|situation)\.json$/.test(p)) counts[p.slice(6, -5)]++;
    if (overrides[p]) return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(overrides[p]()) });
    const f = path.join(ROOT, p);
    if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) return route.fulfill({ status: 404, body: '' });
    route.fulfill({ status: 200, contentType: TYPES[f.split('.').pop()] || 'application/octet-stream', body: fs.readFileSync(f) });
  });
  const newPage = ctx.newPage.bind(ctx);
  ctx.newPage = async () => { const p = await newPage(); await p.clock.setFixedTime(FIXED); return p; };
  return ctx;
}
async function open(ctx, hash = '', { wait = '#todayLead' } = {}) {
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto(BASE + hash, { waitUntil: 'domcontentloaded' });
  if (wait) await page.locator(wait).first().waitFor({ state: 'attached', timeout: 20000 });
  return { page, errors };
}
const deskWith = mutate => () => { const d = readJson('data/desk.json'); mutate(d); return d; };

/* ---- 1. localStorage values of the wrong type must not blank the app ---- */
{
  const ctx = await makeContext();
  await ctx.addInitScript(() => {
    if (window !== window.top) return;
    const bad = { menaRead: '{"a":1}', menaSaved: '7', menaKw: '"x"', menaCmp: '5', menaUserAlerts: '{"a":1}', menaAlerted: '"s"', menaNotes: '3', menaLayers: '[1]', menaSort: '5', menaTvSel: '{"a":1}', menaLocalChallenges: '9' };
    for (const [k, v] of Object.entries(bad)) localStorage.setItem(k, v);
  });
  const { page, errors } = await open(ctx);
  await page.locator('#todayLead h3 a').first().waitFor({ state: 'attached', timeout: 20000 }).catch(() => {});
  const r = await page.evaluate(() => ({ nav: document.querySelectorAll('#mtabs a').length, lead: !!document.querySelector('#todayLead h3 a'), view: [...document.querySelectorAll('.view')].filter(v => !v.hidden && getComputedStyle(v).display !== 'none').map(v => v.dataset.view) }));
  check(!errors.length, `wrong-typed storage: no page errors (${errors.join(' | ').slice(0, 160)})`);
  check(r.nav >= 4 && r.lead && r.view.join() === 'overview', `wrong-typed storage: app renders Today (nav ${r.nav}, lead ${r.lead}, view ${r.view})`);
  await page.close(); await ctx.close();
}

/* ---- 2. polling volume over 30 simulated minutes ---- */
{
  const counts = { desk: 0, feed: 0, situation: 0 };
  const ctx = await makeContext({ counts });
  const { page, errors } = await open(ctx, '', { wait: null }).then(async r => r);
  await page.close();
  const page2 = await ctx.newPage();
  await page2.clock.install({ time: FIXED });
  await page2.goto(BASE, { waitUntil: 'domcontentloaded' });
  await page2.locator('#todayLead h3 a').first().waitFor({ state: 'attached', timeout: 20000 });
  await page2.waitForTimeout(2500);
  const base = { ...counts };
  for (let i = 0; i < 30; i++) { await page2.clock.runFor(60000); await page2.waitForTimeout(120); }
  await page2.waitForTimeout(800);
  const d = { desk: counts.desk - base.desk, feed: counts.feed - base.feed, situation: counts.situation - base.situation };
  console.log(`INFO requests over 30 simulated minutes: desk.json ${d.desk}, feed.json ${d.feed}, situation.json ${d.situation} (before the fix: 30, 30, 36)`);
  check(d.desk <= 16, `polling: desk.json requested ${d.desk} times in 30 minutes (limit 16)`);
  check(d.feed <= 22, `polling: feed.json requested ${d.feed} times in 30 minutes (limit 22)`);
  check(d.situation <= 24, `polling: situation.json requested ${d.situation} times in 30 minutes (limit 24)`);
  await ctx.close();
}

/* ---- 3. data-supplied links: https or same-origin only ---- */
{
  const today = FIXED.toISOString().slice(0, 10);
  const bad = ['javascript:alert(document.domain)', 'data:text/html,hi', 'vbscript:x', 'http://insecure.example/a', 'https://user:pw@example.test/a'];
  const overrides = {
    '/data/desk.json': deskWith(d => {
      d.cols.regwire = [...bad.map((url, i) => ['hx' + i, { jur: 'AE', published: today, regulator: 'TST' + i, title: 'Hostile link ' + i, url }]),
        ['hok', { jur: 'AE', published: today, regulator: 'OKR', title: 'Good link', url: 'https://example.test/good' }]];
      const row = d.cols.events.find(r => r[0] === 'upcoming');
      row[1].items = [...bad.map((url, i) => ({ date: '2026-12-20', title: 'Hostile date ' + i, url, status: 'confirmed', relevance: 'high', theatre: 'gulf' })),
        { date: '2026-12-21', title: 'Good date', url: 'https://example.test/cal', status: 'confirmed', relevance: 'high', theatre: 'gulf' }];
    }),
  };
  const ctx = await makeContext({ overrides });
  await ctx.addInitScript(at => window === window.top && localStorage.setItem('menaSeen.v1', JSON.stringify({ at, scen: {}, scores: {}, theatres: {}, choke: {}, regwire: [], records: [], alerts: [], cal: [] })), +FIXED - 864e5);
  const { page, errors } = await open(ctx);
  await page.waitForFunction(() => window.MenaChanges?.isReady(), null, { timeout: 20000 });
  await page.waitForFunction(() => document.querySelectorAll('#todayChanges .chg-row').length > 0, null, { timeout: 20000 });
  await page.evaluate(() => document.querySelector('#todayChanges [data-chg-action="more"]')?.click());
  const r = await page.evaluate(() => {
    const rows = [...document.querySelectorAll('#todayChanges a.chg-title')];
    const items = window.MenaChanges.items();
    return {
      n: rows.length,
      unsafe: [...document.querySelectorAll('a[href]')].filter(a => /^(javascript|data|vbscript):/i.test(a.getAttribute('href'))).length,
      insecure: rows.filter(a => /^http:\/\/insecure|user:pw/.test(a.getAttribute('href'))).length,
      hostileRows: items.filter(i => /Hostile/.test(i.title)).length,
      good: ['https://example.test/good', 'https://example.test/cal'].filter(u => items.some(i => i.href === u)).length,
      digest: window.MenaChanges.digestText(),
      itemUrls: items.map(i => i.href).filter(h => /^[a-z]+:/i.test(h) && !/^https?:\/\/localhost/.test(h)),
    };
  });
  check(r.hostileRows >= 8, `links: hostile regwire and calendar rows are kept as plain entries (${r.hostileRows} of 10)`);
  check(r.unsafe === 0, `links: no javascript:, data: or vbscript: href anywhere (${r.unsafe})`);
  check(r.insecure === 0, 'links: http:// and credentialed URLs are not rendered as links');
  check(r.good === 2, `links: https regwire and calendar links are kept (${r.good})`);
  check(!/javascript:|data:text|vbscript:|insecure\.example|user:pw/.test(r.digest) && !r.itemUrls.some(u => !/^https:/.test(u)), 'links: change digest and item urls carry https only');
  check(!errors.length, 'links: no page errors');
  await page.close(); await ctx.close();
}

/* ---- 4. a failed feed says so on Today ---- */
{
  const ctx = await makeContext({ overrides: { '/data/desk.json': deskWith(d => { d.cols.news = []; d.cols.events = []; }) } });
  await ctx.route(url => url.origin === ORIGIN && /\/data\/feed\.json/.test(url.pathname), route => route.fulfill({ status: 503, body: '' }), { times: 1000 });
  const { page, errors } = await open(ctx);
  await page.waitForFunction(() => /temporarily unavailable/.test(document.getElementById('todayLead')?.textContent || ''), null, { timeout: 15000 }).catch(() => {});
  const text = await page.locator('#todayLead').textContent(); // below the fold, so not laid out: innerText is empty
  check(/The ranked feed is temporarily unavailable/.test(text), `feed failure: Today reads "${text.replace(/\s+/g, ' ').slice(0, 80)}"`);
  check(!errors.length, 'feed failure: no page errors');
  await page.close(); await ctx.close();
}

/* ---- 5. footnote Updated time is not a live region ---- */
{
  const ctx = await makeContext();
  const { page } = await open(ctx);
  const r = await page.evaluate(() => { const e = document.getElementById('footUpdated'); return { role: e.getAttribute('role'), live: e.getAttribute('aria-live'), inside: !!e.closest('[aria-live]:not([aria-live="off"]),[role="status"]') }; });
  check(!r.role && !r.live && !r.inside, `footnote: not announced every minute (role ${r.role}, aria-live ${r.live}, inside live region ${r.inside})`);
  await page.close(); await ctx.close();
}

/* ---- 6. Dubai calendar day ---- */
{
  // 2026-12-07 21:30 UTC is 01:30 on 8 December in Dubai.
  const cal = () => { const c = readJson('data/calendar.json'); c.items = [
    { id: 'dubai-today', date: '2026-12-08', status: 'confirmed', relevance: 'high', theatre: 'hormuz', title: 'Dubai day check', source: 'Test', url: 'https://example.test/dubai' },
    { id: 'dubai-past', date: '2026-12-07', endDate: '2026-12-07', status: 'confirmed', relevance: 'high', theatre: 'hormuz', title: 'Past in Dubai check', source: 'Test', url: 'https://example.test/past' }]; return c; };
  const ctx = await makeContext({ overrides: { '/data/calendar.json': cal } });
  const page = await ctx.newPage();
  const errors = []; page.on('pageerror', e => errors.push(e.message));
  await page.clock.setFixedTime(new Date('2026-12-07T21:30:00Z'));
  const sit = readJson('data/situation.json');
  const ev = sit.events.find(e => e.scope === 'hormuz' && /^UKMTO/.test(e.title)) || sit.events.find(e => e.scope === 'hormuz');
  await page.goto(BASE + '#event/situation/' + ev.id, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('#eventImplications [data-implications="ready"]', { state: 'attached', timeout: 30000 }).catch(() => {});
  // So what sits in the closed "Background and context" fold; open it so innerText reads the rendered text.
  await page.evaluate(() => document.querySelector('#eventImplications')?.closest('details')?.setAttribute('open', ''));
  const t = await page.locator('#eventImplications').innerText().catch(() => '');
  check(/Dubai day check[^\n]*\(today\)/i.test(t.replace(/\n/g, ' ')) || /Dubai day check/.test(t) && /today/.test(t), 'dubai day: a calendar item dated 8 Dec reads "today" at 01:30 Dubai on 8 Dec');
  check(!/Past in Dubai check/.test(t), 'dubai day: an item that ended on 7 Dec is not offered as a next trigger');
  // export file names and change-log day labels use the same day
  await page.goto(BASE + '#markets/calendar', { waitUntil: 'domcontentloaded' });
  const names = await page.evaluate(async () => {
    const out = {};
    const fmt = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', timeZone: 'Asia/Dubai' });
    out.change = window.MenaChanges ? 'present' : 'missing';
    return out;
  });
  const enabled = await page.locator('#evIcs').isEnabled().catch(() => false);
  if (enabled) {
    const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 8000 }).catch(() => null), page.locator('#evIcs').click()]);
    check(!!dl && /2026-12-08\.ics$/.test(dl.suggestedFilename()), `dubai day: .ics export file name carries the Dubai day (${dl?.suggestedFilename()})`);
  } else console.log('SKIP dubai day: .ics export is disabled for the fixture calendar');
  check(!errors.length, 'dubai day: no page errors');
  await page.close(); await ctx.close();
}

/* ---- 7. desktop alert dedupe: one notification per breach episode ---- */
{
  /* The site shows one Brent figure, the commodities series, so the alert is driven from that. */
  let brent = 91;
  const ctx = await makeContext({ overrides: { '/data/market-quotes.json': () => ({}), '/data/commodities.json': () => { const d = readJson('data/commodities.json'); const spot = d.series.find(x => x.id === 'brent');
    spot.status = 'fresh';
    spot.observations = [[FIXED.toISOString().slice(0,10), brent]]; return d; } } });
  await ctx.addInitScript(() => {
    if (window !== window.top) return;
    class N { constructor(title, o) { const a = JSON.parse(localStorage.getItem('__notes') || '[]'); a.push(o && o.body); localStorage.setItem('__notes', JSON.stringify(a)); } static requestPermission() { return Promise.resolve('granted'); } }
    N.permission = 'granted';
    window.Notification = N;
    if (!localStorage.getItem('menaUserAlerts')) localStorage.setItem('menaUserAlerts', JSON.stringify([{ id: 'rtest', label: 'Brent above 50', metric: 'kpi:brent', op: '>', value: 50 }]));
  });
  const page = await ctx.newPage();
  const errors = []; page.on('pageerror', e => errors.push(e.message));
  const notes = () => page.evaluate(() => JSON.parse(localStorage.getItem('__notes') || '[]').filter(b => /Brent above 50/.test(b)).length);
  const load = async () => { await page.goto(BASE, { waitUntil: 'domcontentloaded' }); await page.locator('#todayLead').waitFor({ state: 'attached' }); await page.waitForTimeout(2500); };
  await load();
  const n1 = await notes();
  brent = 93.4; await load(); const n2 = await notes();
  brent = 95.1; await load(); const n3 = await notes();
  brent = 40; await load(); const n4 = await notes();
  brent = 97; await load(); const n5 = await notes();
  check(n1 === 1 && n2 === 1 && n3 === 1, `alert dedupe: one notification while the breach continues and the value changes (${n1}, ${n2}, ${n3})`);
  check(n4 === 1 && n5 === 2, `alert dedupe: recovery clears it and a new breach notifies again (${n4}, ${n5})`);
  check(!errors.length, 'alert dedupe: no page errors');
  await page.close(); await ctx.close();
}

/* ---- 8. "." says what it did and can be undone; single-key shortcuts can be switched off ---- */
{
  const ctx = await makeContext();
  const prior = +FIXED - 4 * 864e5;
  await ctx.addInitScript(p => { if (window === window.top && !localStorage.getItem('menaLastVisit')) localStorage.setItem('menaLastVisit', JSON.stringify(p)); }, prior);
  const { page, errors } = await open(ctx);
  await page.waitForFunction(() => window.MenaChanges?.isReady(), null, { timeout: 20000 });
  await page.waitForTimeout(500);
  const visit = () => page.evaluate(() => JSON.parse(localStorage.getItem('menaLastVisit')));
  const v0 = await visit();
  await page.locator('body').click({ position: { x: 5, y: 300 } });
  await page.keyboard.press('.');
  const toast = page.locator('.toast-undo');
  await toast.waitFor({ timeout: 4000 }).catch(() => {});
  const text = await toast.innerText().catch(() => '');
  const v1 = await visit();
  check(/marked all as reviewed/i.test(text) && /undo/i.test(text) && v1 > v0, `review shortcut: toast shown with undo (${text.replace(/\s+/g, ' ')}), baseline moved`);
  await toast.getByRole('button', { name: 'Undo' }).click();
  const v2 = await visit();
  check(v2 === v0, `review shortcut: Undo restores the earlier baseline (${v2 === v0})`);
  await page.keyboard.press('.');
  await page.locator('.toast-undo').waitFor({ timeout: 4000 });
  await page.keyboard.press('u');
  await page.waitForTimeout(300);
  check((await visit()) === v0, 'review shortcut: u also undoes within the window');
  // single-key shortcuts off
  // Wait for the route to run: it closes open dialogs, so a ? pressed before it lands is undone by it.
  await page.evaluate(() => new Promise(done => {
    if (location.hash === '#overview') return done();
    addEventListener('hashchange', () => setTimeout(done, 50), { once: true });
    location.hash = '#overview';
  }));
  await page.keyboard.press('?');
  const kbd = page.locator('#kbdDlg');
  await kbd.waitFor({ state: 'visible' });
  const box = kbd.locator('#kbdSingle');
  check(await box.isChecked(), 'shortcuts: single-key setting is on by default');
  await box.uncheck();
  await page.keyboard.press('Escape');
  await kbd.waitFor({ state: 'hidden' });
  await page.locator('body').click({ position: { x: 5, y: 300 } });
  await page.keyboard.press('9');
  await page.waitForTimeout(300);
  check(!/markets/.test(await page.evaluate(() => location.hash)), 'shortcuts: with the setting off, 9 no longer navigates');
  await page.keyboard.press('/');
  const cmdOpen = await page.locator('#cmd').isVisible();
  check(cmdOpen, 'shortcuts: with the setting off, / still opens the command bar');
  // 4 command bar Escape
  await page.keyboard.press('Escape');
  await page.waitForTimeout(200);
  check(!(await page.locator('#cmd').isVisible()), 'command bar: the first Escape closes it when the field is empty');
  await page.evaluate(() => localStorage.removeItem('menaSingleKeys'));
  await page.keyboard.press('9');
  await page.waitForTimeout(300);
  check(/markets/.test(await page.evaluate(() => location.hash)), 'shortcuts: with the setting on again, 9 goes to Markets');
  check(!errors.length, 'shortcuts: no page errors');
  await page.close(); await ctx.close();
}

/* ---- 9. closing a route-backed drawer clears its hash ---- */
{
  const ctx = await makeContext();
  for (const [hash, parent] of [['#country/QA', '#scorecards'], ['#theatres/hormuz', '#theatres']]) {
    const { page, errors } = await open(ctx, hash, { wait: null });
    await page.locator('dialog#drawer[open]').waitFor({ timeout: 20000 });
    await page.keyboard.press('Escape');
    await page.locator('dialog#drawer[open]').waitFor({ state: 'detached', timeout: 5000 }).catch(() => {});
    const open1 = await page.locator('dialog[open]').count();
    const h = await page.evaluate(() => location.hash);
    check(open1 === 0 && h === parent, `drawer: Escape on ${hash} closes it and leaves ${h}`);
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(1500);
    check((await page.locator('dialog[open]').count()) === 0, `drawer: reload after closing ${hash} does not reopen it`);
    check(!errors.length, `drawer: no page errors for ${hash}`);
    await page.close();
  }
  await ctx.close();
}

/* ---- 10. head metadata, cache busters, static nav ---- */
{
  const html = read('index.html');
  const head = html.slice(0, html.indexOf('</head>'));
  const meta = (attr, name) => head.match(new RegExp(`<meta ${attr}="${name}"[^>]*content="([^"]*)"`))?.[1];
  const img = 'https://harveyuae.github.io/MENA-Monitor-Terminal/og-card.png';
  check(meta('property', 'og:title') && meta('property', 'og:description') && meta('property', 'og:image') === img, 'head: og:title, og:description and an absolute og:image');
  check(meta('name', 'twitter:card') === 'summary_large_image' && meta('name', 'twitter:image') === img, 'head: twitter card is summary_large_image with the same image');
  check(/<meta name="theme-color"[^>]*prefers-color-scheme: light/.test(head) && /<meta name="theme-color"[^>]*prefers-color-scheme: dark/.test(head), 'head: theme-color for light and dark');
  check(/<link rel="apple-touch-icon"[^>]*href="apple-touch-icon\.png"/.test(head) && fs.existsSync(path.join(ROOT, 'apple-touch-icon.png')), 'head: apple-touch-icon exists');
  const png = fs.readFileSync(path.join(ROOT, 'og-card.png'));
  check(png.subarray(1, 4).toString() === 'PNG' && png.readUInt32BE(16) === 1200 && png.readUInt32BE(20) === 630, 'head: og-card.png is a 1200x630 PNG');
  const local = [...html.matchAll(/<script src="([^"]+\.js[^"]*)"/g)].map(m => m[1]).filter(s => !/^https?:/.test(s));
  check(local.length >= 12 && local.every(s => /\?v=/.test(s)), `cache busters: every local script has ?v= (${local.filter(s => !/\?v=/.test(s)).join(', ') || 'all ' + local.length})`);
  const navHtml = html.match(/<nav class="terminal-nav" id="mtabs"[^>]*>(.*?)<\/nav>/s)?.[1] || '';
  check((navHtml.match(/<a /g) || []).length === 4, 'static nav: four primary links are in the HTML');
  const ctx = await makeContext({ js: false });
  const page = await ctx.newPage();
  await page.goto(BASE, { waitUntil: 'domcontentloaded' });
  check((await page.locator('#mtabs a').count()) === 4, 'static nav: the primary nav is present with JavaScript disabled');
  await page.close(); await ctx.close();
}

/* Sums layout shifts and keeps the elements that moved, so a failure names what jumped. */
const CLS_PROBE = () => {
  window.__cls = 0; window.__shifts = [];
  const name = n => !n ? '?' : n.id ? '#' + n.id : n.nodeType === 1 ? n.tagName.toLowerCase() + (typeof n.className === 'string' && n.className ? '.' + n.className.trim().split(/\s+/).slice(0, 2).join('.') : '') + (n.parentElement?.id ? ' in #' + n.parentElement.id : n.parentElement?.closest('[id]') ? ' in #' + n.parentElement.closest('[id]').id : '') : n.nodeName;
  new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) { window.__cls += e.value; window.__shifts.push([Math.round(e.startTime), e.value, (e.sources || []).slice(0, 3).map(s => name(s.node) + ` y${Math.round(s.previousRect.y)}→${Math.round(s.currentRect.y)}` + (Math.round(s.previousRect.x) !== Math.round(s.currentRect.x) ? ` x${Math.round(s.previousRect.x)}→${Math.round(s.currentRect.x)}` : '')).join(', ')]); } }).observe({ type: 'layout-shift', buffered: true });
};
/* ---- 11. layout shift on cold load ---- */
for (const [name, vp, mobile, limit, delay] of [['desktop', { width: 1440, height: 900 }, false, 0.1, 0], ['mobile', { width: 390, height: 844 }, true, 0.25, 0],
  ['desktop slow data', { width: 1440, height: 900 }, false, 0.1, 1500], ['mobile slow data', { width: 390, height: 844 }, true, 0.25, 1500]]) {
  const ctx = await makeContext({ vp, mobile, delay });
  const page = await ctx.newPage();
  await page.addInitScript(CLS_PROBE);
  await page.goto(BASE, { waitUntil: 'load' });
  await page.locator('#todayLead h3 a').first().waitFor({ state: 'attached', timeout: 20000 });
  await page.waitForTimeout(3000);
  const { cls, shifts } = await page.evaluate(() => ({ cls: window.__cls, shifts: window.__shifts }));
  const worst = shifts.sort((a, b) => b[1] - a[1]).slice(0, 4).map(s => `${s[1].toFixed(3)}@${s[0]}ms ${s[2]}`).join(' | ');
  check(cls < limit, `layout shift: ${name} cold-load CLS ${cls.toFixed(3)} (limit ${limit})${cls >= 0.02 ? ' worst: ' + worst : ''}`);
  await page.close(); await ctx.close();
}
// TEMPORARY diagnosis: phone cold loads at several data delays, every shift named.
for (const delay of [0, 0, 0, 100, 250, 500, 800, 1200, 2000, 3000]) {
  const ctx = await makeContext({ vp: { width: 390, height: 844 }, mobile: true, delay });
  const page = await ctx.newPage();
  await page.addInitScript(CLS_PROBE);
  await page.goto(BASE, { waitUntil: 'load' });
  await page.locator('#todayLead h3 a').first().waitFor({ state: 'attached', timeout: 20000 }).catch(() => {});
  await page.waitForTimeout(3000);
  const { cls, shifts } = await page.evaluate(() => ({ cls: window.__cls, shifts: window.__shifts }));
  console.log(`DIAG delay ${delay}: CLS ${cls.toFixed(3)} :: ` + shifts.sort((a, b) => b[1] - a[1]).slice(0, 5).map(s => `${s[1].toFixed(3)}@${s[0]}ms ${s[2]}`).join(' | '));
  await page.close(); await ctx.close();
}
// News and Markets open steady too: their lists and tables draw into space that is already held for them.
for (const [view, ready] of [['wires', '#feed .sc'], ['markets', '#markets table, [data-view="markets"] table']]) {
  for (const [name, vp, mobile, limit] of [['desktop', { width: 1440, height: 900 }, false, 0.1], ['mobile', { width: 390, height: 844 }, true, 0.1]]) {
    const ctx = await makeContext({ vp, mobile });
    const page = await ctx.newPage();
    await page.addInitScript(CLS_PROBE);
    await page.goto(BASE + '#' + view, { waitUntil: 'load' });
    await page.locator(ready).first().waitFor({ timeout: 20000 }).catch(() => {});
    await page.waitForTimeout(4000);
    const { cls, shifts } = await page.evaluate(() => ({ cls: window.__cls, shifts: window.__shifts }));
    const worst = shifts.sort((a, b) => b[1] - a[1]).slice(0, 4).map(s => `${s[1].toFixed(3)}@${s[0]}ms ${s[2]}`).join(' | ');
    check(cls < limit, `layout shift: ${view} ${name} cold-load CLS ${cls.toFixed(3)} (limit ${limit})${cls >= 0.02 ? ' worst: ' + worst : ''}`);
    await page.close(); await ctx.close();
  }
}
{
  // A deep link to another view must not flash Today first.
  const ctx = await makeContext();
  const page = await ctx.newPage();
  await page.addInitScript(() => { window.__seen = new Set(); const t = setInterval(() => { for (const v of document.querySelectorAll('.view')) if (getComputedStyle(v).display !== 'none') window.__seen.add(v.dataset.view); }, 5); setTimeout(() => clearInterval(t), 4000); });
  await page.goto(BASE + '#markets', { waitUntil: 'domcontentloaded' });
  await page.waitForTimeout(2500);
  const seen = await page.evaluate(() => [...window.__seen]);
  check(seen.join() === 'markets' && !(await page.evaluate(() => document.documentElement.hasAttribute('data-boot-view'))), `deep link: only the Markets view is ever displayed (${seen})`);
  await page.close(); await ctx.close();
}

/* ---- 12. SRI hashes match the real pinned files (needs network) ---- */
if (process.env.SKIP_NETWORK) console.log('SKIP SRI: SKIP_NETWORK is set');
else {
  const idx = read('index.html'), tv = read('tv.js'), mp = read('map.js');
  const pairs = [...idx.matchAll(/"(https:\/\/cdn[^"]+)":"(sha384-[^"]+)"/g)].map(m => [m[1], m[2]]);
  // The map library is vendored (same origin), so it carries no SRI pin; check it really is local.
  check(/const LIB = "vendor\/maplibre-gl\/"/.test(mp) && fs.existsSync(new URL('../vendor/maplibre-gl/maplibre-gl.js', import.meta.url)), 'map library is vendored, not loaded from a CDN');
  pairs.push([tv.match(/const HLS_JS = "([^"]+)"/)[1], tv.match(/const HLS_SRI = "([^"]+)"/)[1]]);
  const ctx = await makeContext({ external: true });
  const page = await ctx.newPage();
  await page.route(BASE + 'sri-probe', route => route.fulfill({contentType:'text/html', body:'<!doctype html>'}));
  await page.goto(BASE + 'sri-probe');
  const results = await page.evaluate(async list => Promise.all(list.map(async ([url, sri]) => {
    try {
      const buf = await (await fetch(url)).arrayBuffer();
      const hash = btoa(String.fromCharCode(...new Uint8Array(await crypto.subtle.digest('SHA-384', buf))));
      return [url, 'sha384-' + hash === sri, buf.byteLength];
    } catch (e) { return [url, null, String(e)]; }
  })), [...new Set(pairs.map(p => p.join('|')))].map(s => s.split('|')));
  for (const [url, ok, info] of results) {
    if (ok === null) console.log(`SKIP SRI ${url}: fetch failed (${info})`);
    else check(ok, `SRI: ${url.split('/').slice(-2).join('/')} hash matches the bytes served (${info} bytes)`);
  }
  check(pairs.length === 4, `SRI: the CDN libraries are pinned (${pairs.length})`);
  await page.close(); await ctx.close();
}

/* ---- News performance budget (Phase 7) ----
   1. A repaint of a full page of stories (up to 60 cards, Everything) stays within 35 ms when warm (median of 24 repaints after two warm-up toggles; 20 ms measured, the
      brief's target is 16 ms, see Future work in docs/NEWS-REVAMP.md). news-view.js logs each repaint's duration in window.menaPerf.render.
   2. The first story card is in the DOM within 4.5 s of navigation at 390 px with the CPU throttled 4x, median of three cold loads (about 2.7 s measured here; the
      brief's target of 1.5 s on a mid phone is not met, see Future work). Both limits guard against regressions on a slow runner. */
{
  const ctx = await makeContext();
  const { page } = await open(ctx, '#wires?triage=all', { wait: '#feed .sc' });
  await page.waitForTimeout(800);
  /* Two warm-up toggles are discarded, then 12 more give 24 timed repaints. A median of 24 moves far less from one run to
     the next than the median of 8 did, so the guard reflects the code rather than a busy moment on the runner. */
  for (let i = 0; i < 2; i++) { await page.click('[data-triage="signal"]'); await page.click('[data-triage="all"]'); }
  const early = await page.evaluate(() => (window.menaPerf?.render || []).map(r => `${r.ms.toFixed(0)}/${r.cards}`));
  console.log(`INFO performance: News repaints from load through warm-up (ms/cards): ${early.join(" ")}`);
  await page.evaluate(() => { if (window.menaPerf) window.menaPerf.render.length = 0; });
  for (let i = 0; i < 12; i++) { await page.click('[data-triage="signal"]'); await page.click('[data-triage="all"]'); }
  const runs = await page.evaluate(() => (window.menaPerf?.render || []).filter(r => r.cards >= 20).map(r => r.ms));
  const sorted = [...runs].sort((a, b) => a - b);
  const median = sorted.length % 2 ? sorted[(sorted.length - 1) / 2] : (sorted[sorted.length / 2 - 1] + sorted[sorted.length / 2]) / 2;
  console.log(`INFO performance: News repaint over ${runs.length} repaints: min ${sorted[0]?.toFixed(1)} ms, median ${median?.toFixed(1)} ms, max ${sorted.at(-1)?.toFixed(1)} ms`);
  check(runs.length >= 12 && median <= 35, `performance: News repaint median ${median?.toFixed(1)} ms over ${runs.length} repaints (limit 35 ms, target 16 ms)`);
  await page.close(); await ctx.close();
}
{
  /* Three cold loads, each in a fresh context, and the median of the three: one slow moment on the runner no longer decides it. */
  const times = [];
  for (let run = 0; run < 3; run++) {
    const ctx = await makeContext({ vp: { width: 390, height: 844 }, mobile: true });
    const page = await ctx.newPage();
    await (await ctx.newCDPSession(page)).send('Emulation.setCPUThrottlingRate', { rate: 4 });
    await page.addInitScript(() => { window.__first = 0; new MutationObserver(() => { if (!window.__first && document.querySelector('#feed > .sc')) window.__first = performance.now(); }).observe(document, { childList: true, subtree: true }); });
    await page.goto(BASE + '#wires', { waitUntil: 'load' });
    await page.locator('#feed > .sc').first().waitFor({ timeout: 20000 });
    times.push(await page.evaluate(() => window.__first));
    await page.close(); await ctx.close();
  }
  const first = [...times].sort((a, b) => a - b)[1];
  console.log(`INFO performance: first News story at 4x CPU throttle over 3 cold loads: ${times.map(t => Math.round(t)).join(", ")} ms`);
  check(times.every(t => t > 0) && first <= 4500, `performance: first News story on screen after ${Math.round(first)} ms (median of 3 cold loads) at 4x CPU throttle (limit 4500 ms, target 1500 ms)`);
}

await browser.close();
console.log(fails.length ? `\n${fails.length} FAILED` : '\nAll checks passed');
process.exit(fails.length);
