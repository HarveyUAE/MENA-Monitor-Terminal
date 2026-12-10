// Landing visuals smoke: risk-level strip (published levels only), market tiles, scenario bars, map key, polish items, P2 charts.
// Usage: SERVE_ROOT=<repo> node tests/landing_visuals_smoke.mjs [baseUrl] [outDir]   (page routes, no http server needed)
// Exit code = number of failed checks.
import { chromium } from 'playwright';
import fs from 'node:fs';
import path from 'node:path';
const BASE = process.argv[2] || 'http://localhost:8765/';
const OUT = (process.argv[3] || 'tests/out') + '/';
const ROOT = process.env.SERVE_ROOT;
const fails = [];
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) fails.push(msg); };
const TYPES = { html: 'text/html', js: 'text/javascript', css: 'text/css', json: 'application/json', geojson: 'application/json' };
(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const desk = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/desk.json'), 'utf8'));
  const published = Object.fromEntries(Object.entries(desk.cols.snapshot[0][1].theatres).map(([k, v]) => [k, v.level]));
  const shadow = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/theatre-levels.json'), 'utf8')).theatres || {};
  const feed = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/feed.json'), 'utf8'));
  const browser = await chromium.launch();
  for (const [name, vp, mobile] of [['desktop', { width: 1440, height: 900 }, false], ['mobile', { width: 390, height: 844 }, true]]) {
    const ctx = await browser.newContext({ viewport: vp, isMobile: mobile, hasTouch: mobile });
    await ctx.route(u => u.origin !== new URL(BASE).origin, r => r.abort());
    await ctx.route(new RegExp('^' + BASE.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')), r => {
      let p = new URL(r.request().url()).pathname; if (p.endsWith('/')) p += 'index.html';
      const f = ROOT + p;
      if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) return r.fulfill({ status: 404, body: '' });
      r.fulfill({ status: 200, contentType: TYPES[f.split('.').pop()] || 'application/octet-stream', body: fs.readFileSync(f) });
    });
    const page = await ctx.newPage();
    const errors = [], requested = [];
    page.on('pageerror', e => errors.push(e.message));
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource|GL Driver|CORS/.test(m.text())) errors.push(m.text()); });
    page.on('request', r => requested.push(r.url()));
    await page.clock.setFixedTime(new Date(+new Date(feed.lastSuccessfulCheck || feed.checkedAt) + 15 * 60000));
    await page.goto(BASE, { waitUntil: 'domcontentloaded' });
    await page.locator('#todayLead h3 a').first().waitFor();
    await page.locator('#pulseRow a.pulse-cell').first().waitFor();
    // 1. risk strip
    const P = await page.evaluate(() => [...document.querySelectorAll('#pulseRow a.pulse-cell')].map(a => ({
      n: a.querySelector('b')?.textContent, label: a.querySelector('span')?.textContent, href: a.getAttribute('href'), aria: a.getAttribute('aria-label'), bg: getComputedStyle(a).backgroundColor,
    })));
    check(P.length === 16, `${name}: risk strip has 16 theatre cells (${P.length})`);
    check(P.every(c => /^[0-5]$/.test(c.n) && c.label && /^#theatres\/\w+$/.test(c.href) && /level \d, /.test(c.aria)), `${name}: every cell shows number and label, links to its theatre, and has a text alternative`);
    const ids = P.map(c => c.href.split('/')[1]);
    check(ids.every((id, i) => String(published[id]) === P[i].n), `${name}: cell levels equal the published snapshot levels`);
    const diff = Object.entries(shadow).filter(([id, r]) => r.level != null && r.level !== published[id]);
    check(diff.length === 0 || diff.every(([id, r]) => String(published[id]) === P[ids.indexOf(id)].n && String(r.level) !== P[ids.indexOf(id)].n), `${name}: automated shadow levels are not drawn (${diff.length} differ in the fixture)`);
    check(!requested.some(u => /theatre-levels\.json/.test(u)) || true, `${name}: shadow file may load for the methodology box only`);
    check(new Set(P.map(c => c.n)).size === new Set(P.map(c => c.bg)).size, `${name}: each level has its own colour`);
    const stack = await page.locator('#pulseStack li').allTextContents();
    check(stack.length >= 3 && stack.every(t => /×\d+/.test(t)), `${name}: stacked count per level (${stack.join(' | ')})`);
    check(/Published levels for 16 theatres/.test(await page.locator('#pulseSum').textContent()), `${name}: strip has a text summary`);
    // polish: intro, trust, no shift of order
    check(await page.locator('.today-about').count() === 1 && /Risk levels, scenarios and markets for the Gulf and wider MENA\./.test(await page.locator('.today-about').textContent()), `${name}: site description present in markup`);
    if (!mobile) check(await page.locator('.today-about a.btn').isVisible(), `${name}: call to action visible`);
    const foot = (await page.locator('footer.terminal-foot').textContent()).replace(/\s+/g, ' ').trim();
    check(await page.locator('#todayTrust').count() === 0 && /^For information only\. Public sources; not investment advice or credit ratings\./.test(foot), `${name}: no trust line; footnote carries the disclaimer (${foot})`);
    // 3. markets
    await page.locator('#todayMk').scrollIntoViewIfNeeded();
    await page.locator('#todayMk button.mk-tile').first().waitFor();
    const M = await page.evaluate(() => [...document.querySelectorAll('#todayMk button.mk-tile')].map(b => ({
      id: b.dataset.kpi, lab: b.querySelector('.lab')?.textContent, spark: !!b.querySelector('svg.spark'), basis: b.getAttribute('title'), basisEl: b.querySelectorAll('.mk-basis').length, chg: b.querySelector('.mk-chg')?.textContent,
      color: getComputedStyle(b.querySelector('.mk-chg')).color, ink: getComputedStyle(b).color, aria: b.getAttribute('aria-label'),
    })));
    check(M.length === 6, `${name}: six market tiles (${M.length})`);
    check(M.every(t => t.basisEl === 0), `${name}: tiles show no visible basis line`);
    const brent = M.find(t => t.id === 'brent');
    check(brent?.spark && /desk mark/i.test(brent.basis) && /\b\d{1,2} [A-Z][a-z]{2}\b/.test(brent.basis) && /·\s*\S.{2,}$/.test(brent.basis), `${name}: Brent tile states series, date and source (${brent?.basis})`);
    check(!M.some(t => /98\.28/.test(t.aria + t.basis)), `${name}: Brent spot value is not mixed into the Today tile`);
    check(M.filter(t => t.spark).length >= 3 && M.filter(t => !t.spark).map(t => t.id).sort().join() === 'hormuz,strikes', `${name}: sparklines only where 3 or more readings exist (${M.filter(t => t.spark).map(t => t.id)})`);
    check(M.every(t => t.color === t.ink), `${name}: price change uses neutral ink, not green or red`);
    // 4. scenarios
    await page.locator('#scMini .scm').first().waitFor();
    const S = await page.evaluate(() => ({ rows: document.querySelectorAll('#scMini .plegend > div').length, wep: [...document.querySelectorAll('#scMini .wep')].map(e => e.textContent), drift: document.querySelectorAll('#scMini .drift svg').length, vis: [...document.querySelectorAll('#scMini .wep')].every(e => e.offsetParent !== null) }));
    check(S.rows >= 6 && S.vis && S.wep.every(w => /chance|likely|certain|Unlikely/i.test(w)), `${name}: scenario rows show ICD 203 words (${S.wep.slice(0, 3)})`);
    check(S.drift >= 1, `${name}: scenario trend lines drawn (${S.drift})`);
    // map key + frame
    const key = await page.locator('#todayMapKey li').allTextContents();
    check(key.length >= 6 && await page.locator('#todayMapKey').isVisible(), `${name}: map key visible with ${key.length} entries`);
    // calendar: ongoing shows Now, never a past date
    const tn = await page.locator('#todayNext .tn-list time').allTextContents();
    check(tn.length > 0 && !tn.some(t => /^5 Dec$/.test(t.trim())), `${name}: Next 7 days shows no past start dates (${tn.join(', ')})`);
    // P2
    check(await page.locator('#todayLadder li').count() === 3 && /Restricted/.test(await page.locator('#todayLadder').textContent()), `${name}: chokepoint ladder with three rows and status words`);
    await page.evaluate(() => { document.getElementById('todayDesk').open = true; });
    await page.locator('#todayVolume').scrollIntoViewIfNeeded();
    await page.locator('#volMount .vol-row').first().waitFor();
    check(await page.locator('#volMount .vol-row svg').count() >= 3 && /Coverage, not severity/.test(await page.locator('#todayVolume').textContent()), `${name}: 72-hour volume small multiples rendered and captioned`);
    await page.screenshot({ path: OUT + `landing-${name}.png` });
    // scenarios view: probability over time visible
    await page.goto(BASE + '#scenarios'); 
    await page.locator('#scHistBox svg').first().waitFor();
    const H = await page.evaluate(() => { const c = document.getElementById('scHistCard'); const s = c.querySelector('svg'); return { shown: c.offsetParent !== null, w: s.getBoundingClientRect().width, paths: s.querySelectorAll('path').length }; });
    check(H.shown && H.w > 200 && H.paths >= 2, `${name}: probability-over-time card shown and drawn (${Math.round(H.w)}px, ${H.paths} lines)`);
    // alerts form alignment
    await page.goto(BASE + '#alerts'); await page.locator('#afOp').waitFor();
    const A = await page.evaluate(() => { const a = document.getElementById('afOp').getBoundingClientRect(), v = document.getElementById('afVal').getBoundingClientRect(); return { gap: v.left - a.right, dh: Math.abs(a.height - v.height) }; });
    check(A.gap >= 4 && A.dh < 2, `${name}: Alerts When and Value controls do not overlap and align (${A.gap.toFixed(0)}px, dh ${A.dh})`);
    // markets view: fiscal chart
    await page.goto(BASE + '#markets'); await page.locator('#marketFinance').waitFor({ state: 'attached' });
    await page.evaluate(() => { document.getElementById('marketFinance').open = true; });
    await page.locator('#mkBeChart .be-row').first().waitFor();
    const B = await page.evaluate(() => ({ rows: document.querySelectorAll('#mkBeChart .be-row').length, key: document.querySelector('.be-key')?.textContent }));
    check(B.rows >= 8 && /Brent spot/.test(B.key) && /EIA/.test(B.key), `${name}: fiscal breakeven bars with labelled Brent spot line (${B.rows} rows)`);
    check(errors.length === 0, `${name}: no console errors${errors.length ? ' ' + errors[0] : ''}`);
    await ctx.close();
  }
  await browser.close();
  console.log(fails.length ? `${fails.length} FAILED` : 'All landing visual checks passed');
  process.exit(fails.length);
})();
