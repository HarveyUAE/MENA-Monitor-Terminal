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
  const browser = await chromium.launch(process.env.CHROMIUM_PATH ? {executablePath:process.env.CHROMIUM_PATH} : {});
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
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource|GL Driver|CORS/.test(m.text())) errors.push(m.text()); });
    await page.clock.setFixedTime(new Date(+new Date(feed.lastSuccessfulCheck || feed.checkedAt) + 15 * 60000));
    await page.goto(BASE, { waitUntil: 'domcontentloaded' });
    await page.locator('#todayLead h3 a').first().waitFor();
    await page.locator('#pulseStack:not([aria-busy]) li').first().waitFor();
    const counts = levels => [5, 4, 3, 2].map(level => Object.values(levels).filter(n => n === level).length);
    const P = await page.locator('#pulseStack li').evaluateAll(cells => cells.map(cell => ({
      level: Number(cell.dataset.level),
      name: cell.querySelector('span')?.textContent,
      count: Number(cell.querySelector('b')?.textContent),
      unit: cell.querySelector('.pulse-n small')?.textContent,
    })));
    check(P.every(cell => cell.unit === (cell.count === 1 ? 'theatre' : 'theatres')), `${name}: each risk-level count says it counts theatres`);
    check(P.map(cell => cell.name).join('|') === 'Active conflict|High|Elevated|Watch', `${name}: four labelled theatre risk levels`);
    check(P.map(cell => cell.count).join() === counts(published).join(), `${name}: counts match published snapshot levels`);
    const shadowLevels = Object.fromEntries(Object.entries(published).map(([id, level]) => [id, shadow[id]?.level ?? level]));
    check(counts(shadowLevels).join() === counts(published).join() || P.map(cell => cell.count).join() !== counts(shadowLevels).join(), `${name}: the automated comparison does not replace published levels`);
    check(await page.getByRole('link', {name:'All theatres', exact:true}).first().getAttribute('href') === '#theatres', `${name}: full theatre detail still linked`);
    // polish: intro, trust, no shift of order
    check(await page.locator('.today-about').count() === 1 && /Risk levels, scenarios and markets for the Gulf and wider MENA\./.test(await page.locator('.today-about').textContent()), `${name}: site description present in markup`);
    if (!mobile) check(await page.locator('.today-about a[href="#brief"]').isVisible(), `${name}: call to action visible`);
    const foot = (await page.locator('footer.terminal-foot').textContent()).replace(/\s+/g, ' ').trim();
    check(await page.locator('#todayTrust').count() === 0 && /^For information only\. Public sources; not investment advice or credit ratings\./.test(foot), `${name}: no trust line; footnote carries the disclaimer (${foot})`);
    // 3. markets
    await page.locator('#todayMk').scrollIntoViewIfNeeded();
    await page.locator('#todayMk button.mk-tile').first().waitFor();
    const M = await page.evaluate(() => [...document.querySelectorAll('#todayMk button.mk-tile')].map(b => ({
      id: b.dataset.kpi, lab: b.querySelector('.lab')?.textContent, spark: !!b.querySelector('svg.spark'), basis: b.getAttribute('title'), basisEl: b.querySelectorAll('.mk-basis').length, chg: b.querySelector('.mk-chg')?.textContent,
      color: getComputedStyle(b.querySelector('.mk-chg')).color, ink: getComputedStyle(b).color, aria: b.getAttribute('aria-label'),
    })));
    check(M.length === 5, `${name}: five market tiles (${M.length})`);
    check(M.every(t => t.basisEl === 1) && M.every(t => / vs .+ reading|No earlier reading/.test(t.chg)), `${name}: every tile shows its observation date, source and baseline on its face (${M.map(t => t.chg).join(' | ')})`);
    check(!M.some(t => t.id === 'brent'), `${name}: Brent is shown in the status strip`);
    check(M.filter(t => t.spark).length === 3 && M.filter(t => !t.spark).map(t => t.id).sort().join() === 'hormuz,strikes', `${name}: sparklines only where 3 or more readings exist (${M.filter(t => t.spark).map(t => t.id)})`);
    check(M.every(t => t.color === t.ink), `${name}: price change uses neutral ink, not green or red`);
    // 4. scenarios
    await page.locator('#scMini .scm').first().waitFor();
    const S = await page.evaluate(() => ({ rows: document.querySelectorAll('#scMini .plegend > div').length, wep: [...document.querySelectorAll('#scMini .wep')].map(e => e.textContent), pct: [...document.querySelectorAll('#scMini .pp-pct')].map(e => e.textContent), vis: [...document.querySelectorAll('#scMini .wep')].every(e => e.offsetParent !== null), drift: document.querySelectorAll('#scMini .drift').length, barText: [...document.querySelectorAll('#scMini .pbar div')].map(e => e.textContent).join('') }));
    check(S.rows >= 6 && S.vis && S.wep.every(w => /chance|likely|certain|Unlikely/i.test(w)), `${name}: scenario rows show ICD 203 words (${S.wep.slice(0, 3)})`);
    check(S.pct.length === S.wep.length && S.pct.every(p => /^\d+%$/.test(p)) && S.drift === 0 && S.barText === '', `${name}: the number is secondary and there is no precision-implying trend line (${S.pct.slice(0, 3)})`);
    // The movement indicator fires only when a case changes band, never for a 1 or 2 point drift.
    const BM = await page.evaluate(() => {
      const d = n => new Date(Date.now() - n * 864e5).toISOString().slice(0, 10), b = window.MenaScenarioBands;
      return {
        drift: b.move([{ d: d(3), p: { x: 36 } }, { d: d(1), p: { x: 35 } }], 'x', 37),
        up: b.move([{ d: d(6), p: { x: 40 } }, { d: d(2), p: { x: 44 } }], 'x', 46),
        down: b.move([{ d: d(5), p: { x: 56 } }], 'x', 50),
        old: b.move([{ d: d(40), p: { x: 10 } }], 'x', 30),
        word: [b.word(48), b.word(55), b.word(44), b.word(19), b.word(95)],
      };
    });
    check(BM.drift === null && BM.old === null && BM.up?.dir === 'up' && BM.up.from === 'Unlikely' && BM.down?.dir === 'down' && BM.down.from === 'Likely', `${name}: band-move indicator ignores in-band drift and flags a change of band (${JSON.stringify([BM.up?.from, BM.down?.from])})`);
    check(BM.word.join() === 'Roughly even chance,Likely,Unlikely,Very unlikely,Almost certain', `${name}: ICD 203 bands (${BM.word})`);
    const lead = await page.evaluate(() => document.querySelector('#scMini .scm-change')?.textContent || '');
    check(/What would change this assessment/.test(lead) && /More likely if/.test(lead), `${name}: lead scenario shows what would change the assessment`);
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
    // Order: the brief beside the map, then what changed, then the levels that moved, then more developments
    await page.goto(BASE, { waitUntil: 'domcontentloaded' });
    await page.locator('#tsLights :is(a.ts-light, a.ts-still)').first().waitFor();
    await page.waitForFunction(() => /\$\d/.test(document.getElementById('tsBrent')?.textContent || '') && /\d/.test(document.querySelector('#tsLights b')?.textContent || ''));
    await page.locator('#todayMk').scrollIntoViewIfNeeded();
    await page.locator('#todayMk [data-kpi] .num').first().waitFor();
    const brentSeries = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/commodities.json'), 'utf8')).series.find(x => x.id === 'brent');
    const [obsDate, obsValue] = brentSeries.observations.at(-1);
    const brentText = '$' + obsValue.toFixed(2);
    await page.locator('.today-changes-lead :is(.chg-title, .chg-empty)').first().waitFor();
    const ST = await page.evaluate(() => {
      const top = sel => document.querySelector(sel)?.getBoundingClientRect().top ?? Infinity;
      return {
        order: [top('#gulf60'), top('.today-changes-lead'), top('#todayStrip'), top('.today-briefing')],
        mapBeside: Math.abs(top('#gulf60') - top('.today-map')) < 40 || innerWidth < 900,
        changesBeside: innerWidth >= 1280 && Math.abs(top('#gulf60') - top('.today-changes-lead')) < 40,
        stripInView: innerWidth < 1280 || top('#todayStrip') < innerHeight,
        changeTitleW: document.querySelector('.today-changes-lead .chg-title')?.getBoundingClientRect().width ?? Infinity,
        heads: [document.getElementById('todayChangesTitle').textContent, document.getElementById('todayLeadTitle').textContent],
        lights: [...document.querySelectorAll('#tsLights :is(a.ts-light, a.ts-still)')].map(a => ({ id: a.getAttribute('href').split('/')[1], text: (a.getAttribute('aria-label') || a.textContent).replace(/\s+/g, ' ').trim() })),
        brent: document.getElementById('tsBrent').textContent.replace(/\s+/g, ' ').trim(),
        change: document.getElementById('tsChange').textContent.replace(/\s+/g, ' ').trim(),
        brentCount: document.querySelectorAll('[data-view="overview"] [data-kpi="brent"]').length,
        brentInTape: !!document.querySelector('#regionalTape > #tsBrent [data-kpi="brent"]') && document.querySelector('#regionalTape').firstElementChild?.id === 'tsBrent',
        tape: document.querySelector('#tape [data-kpi="brent"] .num')?.textContent.trim(),
        em: document.querySelector('#todayStrip').textContent.includes('\u2014'),
      };
    });
    check((ST.changesBeside || ST.order[0] < ST.order[1]) && ST.order[1] < ST.order[2] && ST.order[2] < ST.order[3] && ST.mapBeside && (name !== 'desktop' || ST.changesBeside), `${name}: brief beside the map${name === 'desktop' ? ' and What changed' : ', then What changed'}, then levels, then more developments`);
    check(ST.stripInView, `${name}: the risk lights and Brent are on the first screen`);
    check(ST.changeTitleW > 160, `${name}: What changed titles have room to read (${Math.round(ST.changeTitleW)}px)`);
    check(ST.heads.join('|') === 'What changed|More developments', `${name}: headings (${ST.heads})`);
    const strip = ['gulf', 'hormuz', 'iran', 'redsea', 'iraq', 'levant'];
    check([...ST.lights.map(l => l.id)].sort().join() === [...strip].sort().join() && ST.lights.every(l => new RegExp(`\\b${published[l.id]}\\b`).test(l.text) && /[A-Za-z]{4,}/.test(l.text.replace(/^\S+\s/, ''))),
      `${name}: six theatre lights show published level number and word (${ST.lights.map(l => l.text).join(' | ')})`);
    const day = new Date(obsDate + 'T12:00:00Z').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' });
    // With a futures quote from the last four days the strip leads with it and keeps the EIA spot figure beside it.
    const bz = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/market-quotes.json'), 'utf8')).BZ;
    const liveQuote = Number.isFinite(bz?.price) && Date.now() - bz.at * 1000 < 4 * 864e5;
    check(ST.brent.includes(brentText) && (liveQuote ? /Brent futures/.test(ST.brent) && ST.brent.includes('$' + bz.price.toFixed(2)) && /EIA spot/.test(ST.brent) : /EIA via FRED/.test(ST.brent)) && ST.brent.includes(day), `${name}: strip Brent states value, series and observation date (${ST.brent})`);
    check(/Last material change/.test(ST.change) && !ST.em, `${name}: strip has one last-material-change line (${ST.change})`);
    check(ST.brentInTape, `${name}: Brent leads Today's top strip of indicators`);
    const brentGap = await page.evaluate(() => {
      const button = document.querySelector('#tsBrent [data-kpi="brent"]');
      const small = button?.querySelector('small:not(.sr-only)');
      const before = small?.previousElementSibling;
      return small && before ? small.getBoundingClientRect().left - before.getBoundingClientRect().right : null;
    });
    if (brentGap !== null) check(brentGap >= 4, `${name}: Brent's quote time is spaced from the price move (${brentGap}px)`);
    check(ST.brentCount === 1 && ST.tape?.includes(obsValue.toFixed(2)), `${name}: Today shows one Brent indicator and Markets uses the same value`);
    await page.goto(BASE + '#scenarios', { waitUntil: 'domcontentloaded' });
    await page.locator('#ranges .row').first().waitFor();
    await page.waitForFunction(v => [...document.querySelectorAll('#ranges .row')].some(r => /Brent/.test(r.textContent) && r.textContent.includes(v)), obsValue.toFixed(2));
    check(true, `${name}: scenario ranges Brent "now" is the same figure`);
    const casesTop = await page.evaluate(() => ({ words: [...document.querySelectorAll('#scCases .pp-w')].map(e => e.textContent), small: [...document.querySelectorAll('#scCases .pp-pct')].map(e => e.textContent) }));
    check(casesTop.words.length >= 3 && casesTop.words.every(w => /chance|likely|certain|Unlikely/i.test(w)) && casesTop.small.every(p => /%$/.test(p)), `${name}: Scenarios leads with the ICD 203 word, number second (${casesTop.words})`);
    check(errors.length === 0, `${name}: no console errors${errors.length ? ' ' + errors[0] : ''}`);
    await ctx.close();
  }
  await browser.close();
  console.log(fails.length ? `${fails.length} FAILED` : 'All landing visual checks passed');
  process.exit(fails.length);
})();
