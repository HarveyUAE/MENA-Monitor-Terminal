// Package B smoke: change log (menaSeen.v1 diff, mark reviewed, digest) and watchlist (menaWatchlist.v1).
// Usage: node tests/changes_smoke.mjs [baseUrl] [outDir]   (serve the repo at baseUrl first)
// Exit code = number of failed checks. Screenshots: changes-{desktop,mobile}.png, following-{desktop,mobile}.png
import {openRest, openMenu} from './lib/today_panels.mjs';
import { chromium } from 'playwright';
import { fileURLToPath } from 'node:url';
import fs from 'node:fs';
import path from 'node:path';
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const BASE = process.argv[2] || 'http://localhost:8765/';
const OUT = (process.argv[3] || path.join(__dirname, 'out')) + '/';
const fails = [];
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) fails.push(msg); };

const ROOT_DIR = process.env.SERVE_ROOT || process.env.ROOT || process.cwd();
const CUR_ESC = (() => { try { const d = JSON.parse(fs.readFileSync(ROOT_DIR + '/data/desk.json', 'utf8')); const row = d.cols.scenarios.find(r => r[0] === 'iran'); return Number(row[1].cases.find(c => c.id === 'esc').prob); } catch { return 32; } })();
// Seed the review baseline from the published scenarios, so the checks follow the data rather than a fixed day's numbers:
// Iran escalation 8 points lower (a listed change) and every Red Sea case 1 point away inside its ICD 203 band (not listed).
const CUR_SCEN = (() => { try { const d = JSON.parse(fs.readFileSync(ROOT_DIR + '/data/desk.json', 'utf8')); return Object.fromEntries(d.cols.scenarios.map(([id, s]) => [id, Object.fromEntries(s.cases.map(c => [c.id, Number(c.prob)]))])); } catch { return {}; } })();
const BAND_EDGES = [5, 20, 45, 55, 80, 95];
const band = p => BAND_EDGES.filter(edge => p >= edge).length;
const nudge = p => band(p + 1) === band(p) ? p + 1 : p - 1;
const SEEN_ESC = Math.max(0, CUR_ESC - 8);
const REDSEA = CUR_SCEN.redsea || { base: 49, esc: 37, settle: 14 };
// Kuwait's security score, two points from the published one, which a review can change on any day.
const CUR_KW = (() => { try { return Number(JSON.parse(fs.readFileSync(ROOT_DIR + '/data/desk.json', 'utf8')).cols.scorecards.find(r => r[0] === 'latest')[1].countries.find(c => c.id === 'KW').security); } catch { return 7; } })();
const SEEN_KW = CUR_KW > 2 ? CUR_KW - 2 : CUR_KW + 2;
// Kuwait's risk level as last seen, one below today's (or above, at 1).
const CUR_KWL = (() => { try { return JSON.parse(fs.readFileSync(ROOT_DIR + '/data/desk.json', 'utf8')).cols.snapshot.find(r => r[0] === 'latest')[1].states.KW.level; } catch { return 0; } })();
const SEEN_KWL = CUR_KWL > 1 ? CUR_KWL - 1 : CUR_KWL + 1;
const SEEN = { at: Date.now() - 6 * 3600e3, scen: { iran: { base: 48, esc: SEEN_ESC, settle: 22 }, redsea: Object.fromEntries(Object.entries(REDSEA).map(([id, p]) => [id, nudge(p)])) }, scores: { KW: { o: 5.0, security: SEEN_KW } },
  theatres: {}, states: { KW: SEEN_KWL }, choke: {}, regwire: [], records: [], alerts: [], cal: [] };
const LAST_DAY_RECORDS = [
  { id: '11111111111111111111', title: 'Recent UKMTO advisory', hours: 2 },
  { id: '22222222222222222222', title: 'Old UKMTO advisory', hours: 30 },
];
async function openDesk(page) {
  const desk = page.locator('#todayDesk');
  // The old "More panels" drawer is hidden now; its useful panels sit on Today itself.
  if (await desk.count() && await desk.isVisible() && !await desk.evaluate(el => el.open)) await desk.locator(':scope > summary').click();
  await openMenu(page, 'changesMenu'); // The log's tools sit in its 24h menu.
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const proxy = process.env.HTTPS_PROXY || process.env.https_proxy;
  const browser = await chromium.launch({
    ...(proxy ? { proxy: { server: proxy, bypass: 'localhost,127.0.0.1' } } : {}),
    ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}),
  });
  // Keep a complete history even when duplicate reports fit below the row limit.
  const preview = await browser.newPage();
  await preview.setContent('<div id="todayChanges"></div>');
  await preview.evaluate(() => {
    const now = new Date().toISOString();
    const events = ['Oil prices climb', 'Oil prices climb', 'Talks resume'].map((title, i) =>
      ({ title, key: 'test' + i, first: now, last: now, theatre: 'gulf', material: { kind: 'shipping-energy' } }));
    window.menaSiteJson = async file => file === 'data/feed.json' ? { events } : { cols: {} };
  });
  for (const file of ['events.js', 'market-observations.js', 'changes.js']) await preview.addScriptTag({ path: path.join(ROOT_DIR, file) });
  await preview.waitForFunction(() => window.MenaChanges.isReady());
  const titles = preview.locator('.chg-title');
  check(await titles.count() === 0 && /No level, strait, scenario or score has moved/.test(await preview.locator('#todayChanges').innerText()), 'Collapsed log leaves single reports to the news list');
  await preview.evaluate(() => window.MenaChanges.setAbove([{ key: 'test2' }]));
  check(await titles.count() === 0, 'Collapsed log still shows no single reports');
  await preview.getByText('Show full log, 3').click();
  check(await titles.count() === 3, 'Full log retains all wire reports');
  await preview.getByText('Show fewer').click();
  check(await titles.count() === 0, 'Short expanded log can still collapse');
  await preview.close();
  for (const [name, vp, mobile] of [['desktop', { width: 1440, height: 900 }, false], ['mobile', { width: 390, height: 844 }, true]]) {
    const ctx = await browser.newContext({ viewport: vp, deviceScaleFactor: 1, isMobile: mobile, hasTouch: mobile });
    await ctx.route(/workers\.dev/, async r => { try { const res = await r.fetch(); await r.fulfill({ response: res, headers: { ...res.headers(), 'access-control-allow-origin': '*' } }); } catch { await r.abort(); } });
    if (process.env.SERVE_ROOT) { // sandbox mode: serve the repo through page routes instead of an http server
      await ctx.route(/^http:\/\/localhost:8765\//, r => {
        let p = new URL(r.request().url()).pathname; if (p.endsWith('/')) p += 'index.html';
        const f = process.env.SERVE_ROOT + p;
        if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) return r.fulfill({ status: 404, body: '' });
        const types = { html: 'text/html', js: 'text/javascript', css: 'text/css', json: 'application/json', geojson: 'application/json' };
        r.fulfill({ status: 200, contentType: types[f.split('.').pop()] || 'application/octet-stream', body: fs.readFileSync(f) });
      });
    }
    const page = await ctx.newPage();
    // The seeded visit is six hours old. The rules for levels changed long before it on the desktop, and after it on the phone.
    // Kuwait is rated now and has not moved since the visit, so only the visit itself can list a move.
    const levelsMethodAt = new Date(Date.now() - (mobile ? 1 : 24 * 30) * 3600e3).toISOString(), assessedAt = new Date().toISOString();
    await page.route(/\/data\/desk\.json(?:\?|$)/, r => {
      const desk = JSON.parse(fs.readFileSync(path.join(ROOT_DIR, 'data/desk.json'), 'utf8'));
      const snapshot = desk.cols.snapshot.find(row => row[0] === 'latest')?.[1];
      if (snapshot) Object.assign(snapshot, { levelsMethodAt });
      if (snapshot?.states?.KW) Object.assign(snapshot.states.KW, { assessedAt, changedAt: undefined });
      return r.fulfill({ json: desk });
    });
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource|GL Driver|CORS/.test(m.text())) errors.push(m.text()); });
    if (name === 'desktop') {
      const situationPath = /\/data\/situation\.json(?:\?|$)/;
      const source = JSON.parse(fs.readFileSync(path.join(ROOT_DIR, 'data/situation.json'), 'utf8'));
      const sample = source.events.find(row => row.status === 'official' && row.scope === 'hormuz');
      await page.route(situationPath, r => r.fulfill({ json: {
        ...source, checkedAt: new Date().toISOString(),
        events: LAST_DAY_RECORDS.map(({ id, title, hours }) => {
          const at = new Date(Date.now() - hours * 3600e3).toISOString();
          return { ...sample, id, title, publishedAt: at, firstSeenAt: at, updatedAt: at, materialReportAt: at, revisions: undefined };
        }),
      } }));
      await page.addInitScript(() => {
        if (window !== window.top) return; // The embedded player has its own storage policy.
        if (!localStorage.getItem('menaLastVisit')) localStorage.setItem('menaLastVisit', JSON.stringify(Date.now() - 4 * 864e5));
      });
      await page.goto(BASE, { waitUntil: 'domcontentloaded' });
      await page.waitForFunction(() => window.MenaChanges?.isReady());
      const firstVisit = await page.evaluate(() => ({
        text: document.getElementById('todayChanges').textContent,
        titles: window.MenaChanges.items().map(i => i.title), reviewedAt: window.MenaChanges.reviewedAt(),
      }));
      // The heading already gives the window, so no line repeats it. On a quiet day the panel says that nothing has moved in it.
      check(!/changes in the last 24 hours/i.test(firstVisit.text) && firstVisit.reviewedAt === null &&
        firstVisit.titles.includes('Recent UKMTO advisory') && !firstVisit.titles.includes('Old UKMTO advisory'),
      'desktop: first visit uses a 24-hour window independent of wire catch-up time');
      await openRest(page);
      check(await page.locator('#todayWatchCard').isHidden(), 'desktop: nothing followed, no empty panel');
      await page.goto(BASE + '#following');
      await page.getByRole('button', { name: /^Follow Strait of Hormuz$/ }).first().click();
      check(await page.evaluate(() => window.MenaFollowing.selectedTopics().includes('hormuz') ),
      'desktop: one click follows the same Hormuz topic used by briefings');
      await page.goto(BASE + '#overview');
      check(await page.locator('#todayWatchCard').waitFor({ timeout: 5000 }).then(() => true, () => false), 'desktop: a followed topic has its panel on Today');
      await openDesk(page);
      await page.evaluate(() => {
        window.__review = null;
        document.addEventListener('mena:changes', e => { window.__review = e.detail.reviewedAt; });
      });
      await page.click('[data-chg-action="reviewed"]');
      check(await page.evaluate(() => window.__review > 0 && window.__review === window.MenaChanges.reviewedAt() &&
        /since your last review/i.test(document.getElementById('todayChanges').textContent) &&
        document.activeElement.dataset.chgAction === 'reviewed'), 'desktop: review updates the visible baseline and keeps button focus');
      await page.unroute(situationPath);
      await page.evaluate(() => {
        localStorage.removeItem('menaSeen.v1');
        localStorage.removeItem('menaFollowing');
      });
    }
    await page.addInitScript(([seen, first]) => {
      try { if (first && !localStorage.getItem('menaSeen.v1')) localStorage.setItem('menaSeen.v1', JSON.stringify(seen)); } catch {}
    }, [SEEN, true]);
    await page.goto(BASE, { waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => window.MenaChanges?.isReady?.(), null, { timeout: 30000 }).catch(() => {});
    await page.waitForTimeout(1500);
    const mounts = await page.evaluate(() => !!document.getElementById('todayChanges'));
    if (!mounts) { check(false, `${name}: #todayChanges mount present`); await ctx.close(); continue; }
    await openDesk(page);
    // The log is one chronological list, so older desk moves can sit below the fold of the collapsed list.
    const more = page.locator('#todayChanges .chg-more[aria-expanded="false"]');
    if (await more.count()) await more.click();
    const rows = await page.$$eval('#todayChanges .chg-row', els => els.map(e => ({ t: e.textContent.replace(/\s+/g, ' ').trim(), prov: e.dataset.prov, type: e.dataset.type })));
    check(rows.some(r => r.type === 'scen' && new RegExp(SEEN_ESC + '.*' + CUR_ESC + '%').test(r.t)), `${name}: seeded esc ${SEEN_ESC} -> current % listed`);
    check(rows.some(r => /Kuwait security/.test(r.t) && new RegExp(`${SEEN_KW}.*${CUR_KW}`).test(r.t)), `${name}: seeded Kuwait security ${SEEN_KW} -> ${CUR_KW} listed`);
    const kuwait = rows.some(r => r.type === 'level' && /Kuwait risk level/.test(r.t) && new RegExp(`${SEEN_KWL}.*${CUR_KWL}`).test(r.t));
    if (CUR_KWL) check(kuwait === !mobile, mobile ? 'mobile: a level seen under older rules is not compared' : "desktop: a move in Kuwait's own risk level is listed");
    check(!rows.some(r => r.type === 'scen' && /Red Sea/.test(r.t)), `${name}: a 1 point move inside the same ICD 203 band is not a change`);
    const graded = await page.$$eval('#todayChanges .chg-row[data-type="scen"]', els => els.map(e => e.querySelector('.chg-grade')?.textContent || ''));
    check(graded.length > 0 && graded.every(g => /^[A-F][1-6]$/.test(g)), `${name}: scenario rows carry their evidence grade (${graded.join(',')})`);
    const tagged = await page.$$eval('#todayChanges .chg-row[data-type="score"], #todayChanges .chg-row[data-type="scen"]', els => els.every(e => /\(.+\)|Kuwait|Egypt|Iran|Saudi|UAE|Qatar|Oman|Bahrain|Iraq/.test(e.textContent)));
    check(tagged, `${name}: scenario and country rows name their theatre or country`);
    check(rows.filter(r => r.type === 'scen' || r.type === 'score').every(r => r.prov === 'automated') && !/Automated/.test(rows.find(r => r.type === 'score')?.t || ''), `${name}: desk-derived rows keep data-prov but show no Automated chip`);
    const chipCount = await page.$$eval('#todayChanges .chg-row[data-prov="automated"]', els => els.filter(e => /Automated/.test(e.textContent)).length);
    check(chipCount === 0, `${name}: no Automated chips on change rows`);
    await page.screenshot({ path: OUT + `changes-${name}.png` });
    // watchlist persists and produces hits
    await page.evaluate(() => { window.MenaWatchlist.add('countries', 'KW'); window.MenaWatchlist.add('keywords', 'OFAC'); });
    await page.waitForTimeout(600);
    const wl = await page.evaluate(() => JSON.parse(localStorage.getItem('menaWatchlist.v1')));
    check(wl.countries.includes('KW') && wl.keywords.includes('OFAC'), `${name}: watchlist stored in menaWatchlist.v1`);
    const hitText = await page.$eval('#todayWatchlist', e => e.textContent);
    check(/OFAC|Kuwait/.test(hitText) && !/empty/.test(hitText), `${name}: watchlist hits render on Today`);
    const flagged = await page.$$eval('#todayChanges .chg-row[data-watch]', els => els.length);
    check(flagged >= 1, `${name}: watched change rows are flagged (${flagged})`);
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => window.MenaChanges?.isReady?.(), null, { timeout: 30000 }).catch(() => {});
    const wl2 = await page.evaluate(() => window.MenaWatchlist.get());
    check(wl2.countries.includes('KW') && wl2.keywords.includes('OFAC'), `${name}: watchlist persists across reload`);
    // digest
    const digest = await page.evaluate(() => window.MenaChanges.digestText());
    check(/CHANGES/.test(digest) && /NEXT 7 DAYS/.test(digest) && /TOP 5 EVENTS/.test(digest) && /Automated · \d/.test(digest) && /https?:\/\//.test(digest), `${name}: digest text has sections, Automated dates and URLs`);
    // mark reviewed
    const events = [];
    await openDesk(page);
    await page.evaluate(() => { window.__chg = []; document.addEventListener('mena:changes', e => window.__chg.push(e.detail.count)); });
    await page.click('[data-chg-action="reviewed"]');
    await page.waitForTimeout(500);
    const after = await page.evaluate(() => ({ n: document.querySelectorAll('#todayChanges .chg-row').length, count: window.MenaChanges.count(), ev: window.__chg, empty: document.querySelector('#todayChanges .chg-empty')?.textContent || '', seen: JSON.parse(localStorage.getItem('menaSeen.v1')) }));
    check(after.n === 0 && after.count === 0 && /No material change/.test(after.empty), `${name}: after Mark all reviewed the log is empty`);
    await openRest(page);
    check(await page.locator("#todayWatchlist").isVisible(), name + " cleared log brings followed topics into view");
    check(await page.locator("#jumpChanges b").textContent() === "0", name + " reviewed count updates in the mobile shortcut");
    check(after.ev.includes(0) && after.seen?.scen?.iran?.esc != null, `${name}: mena:changes fired with 0 and baseline written`);
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => window.MenaChanges?.isReady?.(), null, { timeout: 30000 }).catch(() => {});
    check(await page.evaluate(() => window.MenaChanges.count()) === 0, `${name}: still 0 after reload`);
    // following page watchlist manager
    await page.evaluate(() => { location.hash = '#following'; });
    await page.waitForSelector('#watchlistManager:not([hidden])', { timeout: 8000 }).catch(() => {});
    await page.fill('#wlInput', 'Hormuz');
    await page.press('#wlInput', 'Enter');
    await page.waitForTimeout(300);
    const added = await page.evaluate(() => window.MenaWatchlist.get());
    check(added.theatres.includes('hormuz') && added.chokepoints.includes('hormuz'), `${name}: manager adds Hormuz as theatre and chokepoint`);
    await page.screenshot({ path: OUT + `following-${name}.png` });
    check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), `${name}: no horizontal overflow`);
    check(errors.length === 0, `${name}: no page errors ${errors.slice(0, 2).join(' | ')}`);
    await ctx.close();
  }
  await browser.close();
  console.log(fails.length ? `\n${fails.length} failed` : '\nall passed');
  process.exit(fails.length);
})();
