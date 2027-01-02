// Priority lanes, stale display and automated-assessment labels.
// Usage: SERVE_ROOT=<repo> node tests/status_smoke.mjs [baseUrl] [outDir]
// Exit code = number of failed checks.
import {openRest} from "./lib/today_panels.mjs";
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
    for (const [label, offset] of [['fresh', 15 * 60000], ['review-due', 15 * 60000], ['stale', 5 * 864e5]]) {
      // Create independent assessment dates in the intercepted fixture only.
      // Production may legitimately have fresh levels and overdue scenarios.
      const fixture = structuredClone(desk);
      const assessed = new Date(+snapshot - (label === 'review-due' ? 3 * 864e5 : 0));
      for (const [, scenario] of fixture.cols.scenarios) {
        scenario.assessedAt = assessed.toISOString();
        scenario.asOf = assessed.toISOString().slice(0, 10);
      }
      // Bind both analytical states to the test clock. Live context can expire
      // independently and unrelated reports do not imply disagreement.
      const iran = new Map(fixture.cols.context).get('theatres').theatres.iran;
      if (label !== 'stale') {
        iran.assessedAt = snapshot.toISOString();
        iran.asOf = iran.assessedAt.slice(0, 10);
        iran.disagree = [{who:'Test desk A', stance:'hawkish', evidence:'Preparation reported'},
                         {who:'Test desk B', stance:'dovish', evidence:'Talks reported'}];
        iran.question = label === 'fresh' ? 'Does current evidence point to further escalation?' : '';
      }
      const ctx = await browser.newContext({ viewport: vp, isMobile: mobile, hasTouch: mobile });
      await ctx.route(url => url.origin !== new URL(BASE).origin, r => r.abort());
      await ctx.route(/^http:\/\/localhost:8765\//, r => {
        let p = new URL(r.request().url()).pathname; if (p.endsWith('/')) p += 'index.html';
        if (p === '/data/desk.json') return r.fulfill({ json: fixture });
        const f = process.env.SERVE_ROOT + p;
        if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) return r.fulfill({ status: 404, body: '' });
        r.fulfill({ status: 200, contentType: TYPES[f.split('.').pop()] || 'application/octet-stream', body: fs.readFileSync(f) });
      });
      const page = await ctx.newPage();
      const errors = [];
      page.on('pageerror', e => errors.push(e.message));
      await page.clock.setFixedTime(new Date(+snapshot + offset));
      await page.goto(BASE, { waitUntil: 'domcontentloaded' });
      // After 72 hours a level gives way to a dash (old_levels_smoke.mjs).
      await page.waitForFunction(ended => ended ? /No current levels/.test(document.querySelector('#lwElse')?.textContent || '') && /Out of date/.test(document.querySelector('#gnNext')?.textContent || '') : /^\d/.test(document.querySelector('#lwElse .lw-lv')?.textContent || ''), label === 'stale');
      await page.waitForFunction(() => document.querySelector('#gnNext .gn-out'));
      const T = await page.evaluate(() => ({
        stripStale: /No current levels/.test(document.querySelector('#lwElse').textContent) && !document.querySelector('#lwElse .lw-lv'),
        scStale: /Out of date/.test(document.querySelector('#gnNext').textContent),
      }));
      if (label === 'stale') {
        check(T.stripStale, `${name}: no old level is shown as current when the snapshot is old`);
        check(T.scStale, `${name}: the Today scenario card shows a stale flag when its assessment is old`);
        await page.goto(BASE + '#scenarios', { waitUntil: 'domcontentloaded' });
        await page.waitForFunction(() => /Out of date/.test(document.querySelector('#scDate').textContent));
        check(true, `${name}: the Scenarios view shows a stale flag`);
      } else if (label === 'review-due') {
        check(!T.stripStale && T.scStale, `${name}: fresh levels do not hide overdue scenarios`);
      } else {
        check(!T.stripStale && !T.scStale, `${name}: nothing is flagged stale on a fresh day`);
      }
      if (label !== 'stale') {
        await page.goto(BASE + '#theatres/iran', { waitUntil: 'domcontentloaded' });
        const panel = page.locator('#theatrePanel .tp-analysis');
        const title = label === 'fresh' ? 'Where views differ' : 'What recent reports point to';
        const heading = panel.getByRole('heading', {name:title,exact:true});
        await heading.waitFor({timeout:10000});
        const note = await heading.evaluate(h => h.nextElementSibling.textContent);
        check(label === 'fresh' ? note.includes(iran.question) : note.includes('different events'),
          `${name}: analysis explains ${title}`);
        // Inspect attribution labels throughout the panel without treating publisher prose as a UI label.
        const labels = await panel.locator("h3, .note, .auto-note, .stance, .tp-tags, .sd small").allTextContents();
        check(!/analyst/i.test(labels.join(" ")) && /Automated, no human review/i.test(labels.join(" ")),
          `${name}: context distinguishes automated assessment from analyst review`);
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
    await page.locator('#gnChanges li[data-event-id] > a').first().waitFor({ state: 'attached' });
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
