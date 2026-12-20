// Priority lanes, stale display and automated-assessment labels.
// Usage: SERVE_ROOT=<repo> node tests/status_smoke.mjs [baseUrl] [outDir]
// Exit code = number of failed checks.
import { chromium } from 'playwright';
import fs from 'node:fs';
import path from 'node:path';
const BASE = process.argv[2] || 'http://localhost:8765/';
const fails = [];
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) fails.push(msg); };
const TYPES = { html: 'text/html', js: 'text/javascript', css: 'text/css', json: 'application/json', geojson: 'application/json' };
(async () => {
  const proxy = process.env.HTTPS_PROXY || process.env.https_proxy;
  const browser = await chromium.launch({
    ...(proxy ? { proxy: { server: proxy, bypass: 'localhost,127.0.0.1' } } : {}),
    ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}),
  });
  const feed = JSON.parse(fs.readFileSync(path.join(process.env.SERVE_ROOT, 'data/feed.json'), 'utf8'));
  // Wire and risk snapshots publish independently. A new wire never resets risk age.
  const desk = JSON.parse(fs.readFileSync(path.join(process.env.SERVE_ROOT, 'data/desk.json'), 'utf8'));
  const latest = new Map(desk.cols.snapshot).get('latest');
  const snapshot = new Date(latest.levelsAssessedAt || latest.updated);
  const checked = new Date(feed.lastSuccessfulCheck || feed.checkedAt);
  for (const [name, vp, mobile] of [['desktop', { width: 1440, height: 900 }, false], ['mobile', { width: 390, height: 844 }, true]]) {
    for (const [label, offset] of [['fresh', 15 * 60000], ['stale', 5 * 864e5]]) {
      const ctx = await browser.newContext({ viewport: vp, isMobile: mobile, hasTouch: mobile });
      await ctx.route(url => url.origin !== new URL(BASE).origin, r => r.abort());
      await ctx.route(/^http:\/\/localhost:8765\//, r => {
        let p = new URL(r.request().url()).pathname; if (p.endsWith('/')) p += 'index.html';
        const f = process.env.SERVE_ROOT + p;
        if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) return r.fulfill({ status: 404, body: '' });
        r.fulfill({ status: 200, contentType: TYPES[f.split('.').pop()] || 'application/octet-stream', body: fs.readFileSync(f) });
      });
      const page = await ctx.newPage();
      const errors = [];
      page.on('pageerror', e => errors.push(e.message));
      await page.clock.setFixedTime(new Date(+snapshot + offset));
      await page.goto(BASE, { waitUntil: 'domcontentloaded' });
      await page.waitForFunction(() => /\d/.test(document.querySelector('#tsLights b')?.textContent || ''));
      await page.waitForFunction(() => document.querySelector('#scMini .wep'));
      const T = await page.evaluate(() => ({
        stripStale: document.querySelector('#riskClock')?.dataset.state==='dated',
        scStale: /Out of date/.test(document.querySelector('#scMini').textContent),
      }));
      if (label === 'stale') {
        check(T.stripStale, `${name}: status strip says the levels are out of date when the snapshot is old`);
        check(T.scStale, `${name}: the Today scenario card shows a stale flag when its assessment is old`);
        await page.goto(BASE + '#scenarios', { waitUntil: 'domcontentloaded' });
        await page.waitForFunction(() => /Out of date/.test(document.querySelector('#scDate').textContent));
        check(true, `${name}: the Scenarios view shows a stale flag`);
      } else {
        check(!T.stripStale && !T.scStale, `${name}: nothing is flagged stale on a fresh day`);
        // Provenance label on the model-written disagreement content
        await page.goto(BASE + '#theatres', { waitUntil: 'domcontentloaded' });
        await page.locator('#ovDis').waitFor({ state: 'attached' });
        const D = await page.evaluate(() => {
          const el = document.getElementById('ovDis');
          return { cards: el.children.length, note: el.querySelector('.auto-note')?.textContent || '', href: el.querySelector('.auto-note a')?.getAttribute('href') || '', head: (el.closest('.card')?.querySelector('h2')?.textContent || '') + ' ' + (el.querySelector('.auto-note')?.textContent || '') };
        });
        check(D.cards === 0 || (/Automated assessment/.test(D.note) && D.href === '#method'), `${name}: views-differ content is labelled "Automated assessment" and links to Methodology`);
        check(!/analyst/i.test(D.head), `${name}: the heading and label do not call model output analysts (${D.head.trim()})`);
      }
      check(errors.length === 0, `${name} ${label}: no page errors ${errors.slice(0, 2).join(' | ')}`);
      await ctx.close();
    }
    // Priority lanes
    const ctx = await browser.newContext({ viewport: vp, isMobile: mobile });
    await ctx.route(url => url.origin !== new URL(BASE).origin, r => r.abort());
    await ctx.route(/^http:\/\/localhost:8765\//, r => {
      let p = new URL(r.request().url()).pathname; if (p.endsWith('/')) p += 'index.html';
      const f = process.env.SERVE_ROOT + p;
      if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) return r.fulfill({ status: 404, body: '' });
      r.fulfill({ status: 200, contentType: TYPES[f.split('.').pop()] || 'application/octet-stream', body: fs.readFileSync(f) });
    });
    const page = await ctx.newPage();
    await page.clock.setFixedTime(new Date(+checked + 15 * 60000));
    await page.goto(BASE, { waitUntil: 'domcontentloaded' });
    await page.locator('#todayLead h3 a').first().waitFor();
    const L = await page.evaluate(() => {
      const now = Date.now();
      const mk = (id, title, tag, theatre, minsAgo, extra = {}) => ({ key: id, items: [{ t: new Date(now - minsAgo * 60000).toISOString(), title, tag, theatre, grade: 'A1', label: 'wire', source: extra.source || 'Reuters', countries: extra.countries || [], theatre_id: theatre }], theatre });
      const theatres = ['hormuz', 'iran', 'redsea', 'gaza', 'lebanon', 'syria', 'iraq', 'yemen', 'sudan', 'libya'];
      const groups = theatres.map((t, i) => mk('c' + i, 'Missile strike hits site ' + i, 'Conflict', t, 5 + i))
        .concat([
          mk('d1', 'Ceasefire talks resume in Doha', 'Diplomacy', 'gaza', 200),
          mk('e1', 'Tanker blockade halts loadings', 'Energy', 'hormuz', 210),
          mk('m1', 'Sanctions designation hits traders', 'Markets', 'iran', 220),
          mk('h1', 'Famine warning for displaced civilians killed in camp', 'Conflict', 'sudan', 230, { source: 'UN News' }),
        ]).map(g => ({ ...g, lead: g.items[0] }));
      const picked = window.MenaPriority.pick(groups, now);
      return { lanes: [...new Set(picked.map(r => window.MenaPriority.lane(r)))].sort(), n: picked.length };
    });
    check(L.n <= 8 && ['conflict', 'diplomacy', 'energy', 'humanitarian', 'markets'].every(x => L.lanes.includes(x)), `${name}: Priority keeps a slot for each lane (${L.lanes.join(', ')}; ${L.n} rows)`);
    await ctx.close();
  }
  await browser.close();
  console.log(fails.length ? `\n${fails.length} FAILED` : '\nall passed');
  process.exit(fails.length);
})();
