// AI daily brief smoke: the Today panel, the brief view's label, its reports-by-theatre bar and scenario odds,
// and the folded summary paragraph. The page is served from the repo with a fixed AI brief in desk.json.
// Usage: SERVE_ROOT=<repo> node tests/ai_brief_smoke.mjs [baseUrl] [outDir]   (page routes, no http server needed)
// Exit code = number of failed checks.
import {openPanel} from './lib/today_panels.mjs';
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
  const feed = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/feed.json'), 'utf8'));
  const clock = new Date(+new Date(feed.lastSuccessfulCheck || feed.checkedAt) + 15 * 60000);
  const day = new Date(+clock + 4 * 3600e3).toISOString().slice(0, 10);
  // Sources drawn from the wire, so the page can place them by theatre.
  const tagged = (feed.items || []).filter(i => i.url && i.theatre);
  const pick = [...new Set(tagged.map(i => i.theatre))].slice(0, 3).flatMap(t => tagged.filter(i => i.theatre === t).slice(0, 3));
  const iran = (desk.cols.scenarios || []).find(r => r[0] === 'iran')?.[1];
  const lead = iran?.cases?.reduce((a, c) => (c.prob > (a?.prob ?? -1) ? c : a), null);
  const brief = {
    date: day, title: 'Tanker strikes widen across Gulf waters', aiModel: 'google/gemini-flash-latest', generatedAt: clock.toISOString(),
    automatedNote: 'AI daily brief: written by an AI model from public reporting.',
    bottomLine: 'Strikes on commercial ships spread from the Strait of Hormuz to waters off Basra. Gulf shipping and insurance costs could rise further.',
    onePara: 'Strikes on commercial ships spread. Brent rose.',
    keyJudgments: [
      { t: lead ? `${lead.name} remains the likeliest case (${lead.prob}%).` : 'Attacks on shipping are likely to continue.', conf: 'moderate' },
      { t: 'Attacks on Gulf shipping are very likely to continue this week.', conf: 'high' },
      { t: 'A negotiated pause is unlikely before talks resume.', conf: 'low' },
      { t: 'A fourth judgment the Today panel leaves out.', conf: 'low' },
    ],
    sections: [{ h: 'What changed since yesterday', points: pick.slice(0, 3).map((x, i) => ({ t: x.title, s: [i] })) }],
    sources: pick.map(x => ({ t: x.title, url: x.url })),
  };
  desk.cols.briefs = [[day, brief], ...(desk.cols.briefs || []).filter(r => r[0] !== day)];
  const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
  for (const [name, vp, mobile] of [['desktop', { width: 1440, height: 900 }, false], ['mobile', { width: 390, height: 844 }, true]]) {
    const ctx = await browser.newContext({ viewport: vp, isMobile: mobile, hasTouch: mobile });
    await ctx.addInitScript(() => { try { localStorage.setItem('menaSeen.v1', '1'); localStorage.setItem('menaStartView.v1', 'default'); } catch (e) {} });
    await ctx.route(u => u.origin !== new URL(BASE).origin, r => r.abort());
    await ctx.route(new RegExp('^' + BASE.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')), r => {
      let p = new URL(r.request().url()).pathname; if (p.endsWith('/')) p += 'index.html';
      if (p.endsWith('/data/desk.json')) return r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(desk) });
      if (p.endsWith('/data/ai-brief.json')) return r.fulfill({ json: { version: 2, model: brief.aiModel, generatedAt: brief.generatedAt, brief } });
      const f = ROOT + p;
      if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) return r.fulfill({ status: 404, body: '' });
      r.fulfill({ status: 200, contentType: TYPES[f.split('.').pop()] || 'application/octet-stream', body: fs.readFileSync(f) });
    });
    const page = await ctx.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource|GL Driver|CORS/.test(m.text())) errors.push(m.text()); });
    await page.clock.setFixedTime(clock);
    await page.goto(BASE, { waitUntil: 'domcontentloaded' });
    await openPanel(page, 'brief');
    const panel = page.locator('#todayBrief');
    await panel.waitFor({ state: 'visible', timeout: 20000 }).catch(() => {});
    check(await panel.isVisible(), `${name}: Today shows the AI daily brief panel`);
    check((await panel.locator('h2').textContent())?.includes('AI daily brief'), `${name}: panel is labelled AI daily brief`);
    check((await panel.locator('.tab-title').textContent()) === brief.title, `${name}: panel leads with the brief's headline`);
    check(await panel.locator('.bt-bar').count() === 1, `${name}: panel draws the reports-by-theatre bar`);
    check(await panel.locator('.tab-bl').count() === 0, `${name}: panel leaves the bottom line to the brief, as the Gulf briefing already has the facts`);
    check(await panel.locator('.kj li:visible').count() === (mobile ? 2 : 3), `${name}: panel shows the top ${mobile ? 2 : 3} judgments`);
    check(await panel.evaluate(el => el.scrollWidth <= el.clientWidth + 1), `${name}: panel fits the screen`);
    await panel.scrollIntoViewIfNeeded();
    await page.screenshot({ path: OUT + `today-${name}.png`, fullPage: false });
    await panel.screenshot({ path: OUT + `panel-${name}.png` });
    await page.goto(BASE + '#brief', { waitUntil: 'domcontentloaded' });
    await page.locator('#bBody .bl').waitFor();
    check(await page.locator('#bTag').isVisible(), `${name}: brief view shows the AI daily brief label`);
    check(/Written by AI/.test(await page.locator('#bReview').textContent()), `${name}: brief view says no one reviews it`);
    check(await page.locator('#bBody .bt-bar').count() >= 1, `${name}: brief view draws the reports-by-theatre bar`);
    if (lead) check(await page.locator('#bBody .b-odds').count() === 1, `${name}: brief view shows the odds its judgment quotes`);
    check(await page.locator('#bBody details.opara:not([open])').count() === 1, `${name}: summary paragraph is folded away`);
    await page.screenshot({ path: OUT + `brief-${name}.png`, fullPage: true });
    check(errors.length === 0, `${name}: no console errors${errors.length ? ' ' + errors[0] : ''}`);
    await ctx.close();
  }
  const stale = JSON.parse(JSON.stringify(desk));
  // A brief more than a day old is not offered on Today.
  stale.cols.briefs = stale.cols.briefs.filter(r => r[0] < new Date(+clock + 4 * 3600e3 - 2 * 864e5).toISOString().slice(0, 10));
  {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    await ctx.addInitScript(() => { try { localStorage.setItem('menaSeen.v1', '1'); } catch (e) {} });
    await ctx.route(u => u.origin !== new URL(BASE).origin, r => r.abort());
    await ctx.route(new RegExp('^' + BASE.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')), r => {
      let p = new URL(r.request().url()).pathname; if (p.endsWith('/')) p += 'index.html';
      if (p.endsWith('/data/desk.json')) return r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(stale) });
      // No source may supply a newer edition in the stale case.
      if (p.endsWith('/data/feed.json')) return r.fulfill({ json: { ...feed, briefClaimIds: [] } });
      if (p.endsWith('/data/ai-brief.json')) return r.fulfill({ status: 404, body: '' });
      if (p.endsWith('/data/top.json')) return r.fulfill({ status: 404, body: '' });
      const f = ROOT + p;
      if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) return r.fulfill({ status: 404, body: '' });
      r.fulfill({ status: 200, contentType: TYPES[f.split('.').pop()] || 'application/octet-stream', body: fs.readFileSync(f) });
    });
    const page = await ctx.newPage();
    await page.clock.setFixedTime(clock);
    await page.goto(BASE, { waitUntil: 'domcontentloaded' });
    await page.locator('#todayLead h3 a').first().waitFor({ state: 'attached' });
    await openPanel(page, 'brief');
    check(await page.locator('#todayBrief').isHidden(), 'an old brief is not offered on Today');
    await ctx.close();
  }
  await browser.close();
  console.log(fails.length ? `${fails.length} FAILED` : 'All AI daily brief checks passed');
  process.exit(fails.length);
})();
