// Landing visuals smoke: risk-level strip (published levels only), market tiles, scenario bars, map key, polish items, P2 charts.
// Usage: SERVE_ROOT=<repo> node tests/landing_visuals_smoke.mjs [baseUrl] [outDir]   (page routes, no http server needed)
// Exit code = number of failed checks.
import {openPanel, openMenu} from './lib/today_panels.mjs';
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
  const feed = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/feed.json'), 'utf8'));
  const browser = await chromium.launch(process.env.CHROMIUM_PATH ? {executablePath:process.env.CHROMIUM_PATH} : {});
  for (const [name, vp, mobile] of [['desktop', { width: 1440, height: 900 }, false], ['mobile', { width: 390, height: 844 }, true]]) {
    const ctx = await browser.newContext({ viewport: vp, isMobile: mobile, hasTouch: mobile });
  // Lower panels start folded on a phone. These checks read their contents, so open them as a returning reader would.
  await ctx.addInitScript(() => { try { localStorage.setItem('menaTodayOpen.v1', JSON.stringify(["#todayInsightsPulse","#todayImpl","#todayChokeFreight","#todayBreakevens","#todayRisk",".today-briefing"])); } catch { /* blank frame */ } });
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
    await page.locator('#todayLead h3 a').first().waitFor({ state: 'attached' });
    await openPanel(page, 'indicators');
    check(await page.locator('#gulf60 a[href="#wires?triage=all"]').isVisible(), name + ' direct News entry');
    check(await page.locator('#todayPulse, #tsChange').count() === 0, name + ' single risk summary and change feed');
    check(await page.locator('#todayMapKey').evaluateAll(els => els.length === 1 && els.every(el => el.scrollWidth <= el.clientWidth + 1)), name + ' map key fits');
    if (mobile) {
      const tape = page.locator('#regionalTape');
      await page.click('#nextQuotes');
      await page.waitForFunction(() => document.getElementById('regionalTape').scrollLeft > 1);
      check(await tape.evaluate(el => el.scrollWidth > el.clientWidth), 'Mobile market control advances the tape');
    }
    // polish: intro, trust, no shift of order
    check(await page.locator('.today-about').count() === 1 && /Risk levels, scenarios and markets for the Gulf and wider MENA\./.test(await page.locator('.today-about').textContent()), `${name}: site description present in markup`);
    if (!mobile) check(await page.locator('.today-about a[href="#brief"]').isVisible(), `${name}: call to action visible`);
    const foot = (await page.locator('footer.terminal-foot').textContent()).replace(/\s+/g, ' ').trim();
    check(await page.locator('#todayTrust').count() === 0 && /^For information only\. Public sources; not investment advice or credit ratings\./.test(foot), `${name}: no trust line; footnote carries the disclaimer (${foot})`);
    // 3. markets: the indicator tiles that repeated the strip at the top of Today are gone; Markets keeps them.
    check(await page.locator('#todayDesk').isHidden() && await page.locator('#todayScen').isVisible() && await page.locator('#todayRisk').isVisible(), `${name}: scenarios and risk sit on Today, with no "More panels" drawer`);
    // 4. scenarios
    await page.locator('#scMini tbody tr').first().waitFor();
    const scenarios = () => page.evaluate(() => [...document.querySelectorAll('#scMini tbody tr')].map(r => ({ name: r.querySelector('th').textContent.trim(), pct: r.querySelector('.sc-prob').textContent, word: r.querySelector('.wep').textContent.trim(), why: r.querySelector('p').textContent })));
    const S = await scenarios();
    check(S.length >= 3 && S.every(r => /^\d+%$/.test(r.pct) && /chance|likely|certain/i.test(r.word) && r.name && r.why), `${name}: each scenario shows its probability, the word for it and a takeaway (${S.map(r => r.pct)})`);
    check(S.reduce((sum, r) => sum + parseFloat(r.pct), 0) === 100, `${name}: the shown scenarios add up to 100%`);
    await page.locator('#scMini [data-sc-mini][aria-pressed="false"]').click();
    const S2 = await scenarios();
    check(S2.length >= 3 && S2[0].name !== S[0].name && await page.evaluate(() => document.activeElement.dataset.scMini && document.activeElement.getAttribute('aria-pressed') === 'true'), `${name}: the second scenario set opens in place and keeps focus`);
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
    await page.locator("#freightRates tbody tr").first().waitFor();
    const rates = JSON.parse(fs.readFileSync(path.join(ROOT,"data/shipping.json"),"utf8")).rates;
    const moves = await page.locator("#freightRates tbody td:last-child").allTextContents();
    check(moves.length===rates.length && moves.every((v,i)=>parseFloat(v)===rates[i].changePct),name+": freight moves match the published baseline");
    if (!mobile) check(await page.evaluate(()=>Math.abs(document.querySelector(".today-changes-lead").offsetTop-document.querySelector("#gulf60").offsetTop)<5),"What changed and Gulf briefing share the first row");
    // map key + frame (collapsed by default behind #mapKeyToggle to save space above the fold)
    check(await page.locator('#mapKeyToggle').getAttribute('aria-expanded') === 'false' && await page.locator('#todayMapKey').isHidden(), `${name}: map key starts collapsed behind toggle`);
    await openMenu(page, 'mapMenu');
    await page.locator('#mapKeyToggle').click();
    const key = await page.locator('#todayMapKey li').allTextContents();
    check(key.length >= 6 && await page.locator('#todayMapKey').isVisible(), `${name}: map key opens with ${key.length} entries`);
    await page.locator('#mapKeyToggle').click();
    // calendar: ongoing shows Now, never a past date
    const tn = await page.locator('#todayNext .tn-list time').allTextContents();
    check(tn.length > 0 && !tn.some(t => /^5 Dec$/.test(t.trim())), `${name}: Next 14 days shows no past start dates (${tn.join(', ')})`);
    // P2
    check(await page.locator('#todayLadder li').count() === 3 && /Restricted/.test(await page.locator('#todayLadder').textContent()), `${name}: chokepoint ladder with three rows and status words`);
    // The deep dive folds under the theatre risk levels; open it as a reader would.
    await openPanel(page, 'theatres');
    if (!await page.locator('#dossierFold').evaluate(d => d.open)) await page.locator('#dossierFold > summary').click();
    check(await page.locator('#tsSecondary [data-dive]').count() === 5 && await page.locator('#todayReportsShelf').isVisible(), `${name}: Deep Dives Studio, secondary theatres, reports shelf and fiscal breakevens sit on Today`);
    check(!(await page.locator('#todayVolume, #sevStrip').count()), `${name}: no duplicate theatre panels`);
    await openPanel(page, 'indicators');
    check(await page.locator('#todayBreakevens').isVisible(), `${name}: fiscal breakevens sit with the indicators`);
    // Impact by scenario sits inside Band 5 Quadrant 4 and stays folded until asked for.
    check(await page.locator('#todayImpact').evaluate(d => d.open) === false, `${name}: impact by scenario starts folded on Today`);
    if (mobile) {
      const card = page.locator('.pulse-impact');
      check(await card.locator('#todayImpact').isHidden(), `${name}: lower panels start as headings`);
      await card.locator('.fold-btn').click();
      check(await card.locator('.fold-btn').getAttribute('aria-expanded') === 'true', `${name}: a folded panel opens on tap`);
    }
    await page.locator('#todayImpact > summary').click();
    check(await page.locator('#ovImpact tr').count() >= 3 && await page.locator('#ovImpact').isVisible(), `${name}: impact by scenario opens on Today`);
    await page.screenshot({ path: OUT + `landing-${name}.png` });
    // scenarios view: probability over time visible
    await page.goto(BASE + '#scenarios'); 
    // On a phone the card starts closed (phone-folds.js).
    if (mobile) await page.locator('#scHistCard .pf-btn').click();
    await page.locator('#scHistBox svg').first().waitFor();
    const H = await page.evaluate(() => { const c = document.getElementById('scHistCard'); const s = c.querySelector('svg'); return { shown: c.offsetParent !== null, w: s.getBoundingClientRect().width, paths: s.querySelectorAll('path').length }; });
    check(H.shown && H.w > 200 && H.paths >= 2, `${name}: probability-over-time card shown and drawn (${Math.round(H.w)}px, ${H.paths} lines)`);
    // alerts form alignment
    await page.goto(BASE + '#alerts'); await page.locator('#afOp').waitFor();
    const A = await page.evaluate(() => { const a = document.getElementById('afOp').getBoundingClientRect(), v = document.getElementById('afVal').getBoundingClientRect(); return { gap: v.left - a.right, dh: Math.abs(a.height - v.height) }; });
    check(A.gap >= 4 && A.dh < 2, `${name}: Alerts When and Value controls do not overlap and align (${A.gap.toFixed(0)}px, dh ${A.dh})`);
    // markets view: fiscal chart
    await page.goto(BASE + '#markets/breakevens'); await page.locator('#marketFinance[open]').waitFor();
    await page.locator('#mkBeChart .be-row').first().waitFor();
    const B = await page.evaluate(() => ({ rows: document.querySelectorAll('#mkBeChart .be-row').length, key: document.querySelector('.be-key')?.textContent }));
    check(B.rows >= 8 && /Brent/.test(B.key), `${name}: fiscal breakeven bars with labelled Brent line (${B.rows} rows)`);
    // Order: the brief beside the map and What changed/OSINT, then Deep Dives Studio, then more developments
    await page.goto(BASE, { waitUntil: 'domcontentloaded' });
    await page.locator('#tsLights button[data-dive]').first().waitFor();
    await page.waitForFunction(() => /\$\d/.test(document.getElementById('tsBrent')?.textContent || '') && /\d/.test(document.querySelector('#tsLights b')?.textContent || ''));
    const brentSeries = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/commodities.json'), 'utf8')).series.find(x => x.id === 'brent');
    const [obsDate, settled] = brentSeries.observations.at(-1);
    // The site shows one Brent: the delayed quote when it is newer than the last settlement.
    const live = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/market-quotes.json'), 'utf8')).BZ;
    const obsValue = live && new Date(live.at * 1000).toISOString().slice(0, 10) >= obsDate ? live.price : settled;
    const brentText = '$' + settled.toFixed(2);
    await page.locator('.today-changes-lead :is(.chg-title, .chg-empty)').first().waitFor();
    const ST = await page.evaluate(() => {
      const top = sel => document.querySelector(sel)?.getBoundingClientRect().top ?? Infinity;
      return {
        order: [top('#gulf60'), top('.today-changes-lead'), top('#todayStrip')],
        mapBeside: Math.abs(top('#gulf60') - top('.today-map')) < 40 || innerWidth < 900,
        changesBeside: innerWidth >= 1100 && Math.abs(top('#gulf60') - top('.today-changes-lead')) < 40,
        brentLine: document.getElementById('glanceBrent').textContent, brentInView: top('#glanceBrent') < innerHeight,
        changeTitleW: document.querySelector('.today-changes-lead .chg-title')?.getBoundingClientRect().width ?? Infinity,
        heads: [document.getElementById('todayChangesTitle').textContent, document.getElementById('todayLeadTitle').textContent],
        lights: [...document.querySelectorAll('#tsLights button[data-dive]')].map(a => ({ id: a.dataset.dive, text: (a.getAttribute('aria-label') || a.textContent).replace(/\s+/g, ' ').trim() })),
        brent: document.getElementById('tsBrent').textContent.replace(/\s+/g, ' ').trim(),
        brentCount: document.querySelectorAll('[data-view="overview"] [data-kpi="brent"]').length,
        brentInTape: !!document.querySelector('#regionalTape > #tsBrent [data-kpi="brent"]') && document.querySelector('#regionalTape').firstElementChild?.id === 'tsBrent',
        tape: document.querySelector('#tape [data-kpi="brent"] .num')?.textContent.trim(),
        em: document.querySelector('#todayStrip').textContent.includes('\u2014'),
      };
    });
    check((ST.changesBeside || ST.order[0] < ST.order[1]) && ST.order[1] < ST.order[2] && ST.mapBeside && (name !== 'desktop' || ST.changesBeside), `${name}: brief beside the map${name === 'desktop' ? ' and What changed' : ', then What changed'}, then Deep Dives Studio, then more developments`);
    if (!mobile) {
      await openMenu(page, "mapMenu");
      await page.locator("#columnMode").click();
      check(await page.evaluate(() => Math.abs(document.querySelector("#watchBroadcastCard").getBoundingClientRect().top - document.querySelector("#gulf60").getBoundingClientRect().top) < 40), "TV toggle swaps Live TV into row 1");
      await page.locator("#columnMode").click();
    }
    // Panel order on Today is checked in tests/today_layout_smoke.mjs.
    check(ST.brentInView && ST.brentLine.includes(obsValue.toFixed(2)), `${name}: Brent is on the first screen (${ST.brentLine})`);
    check(ST.changeTitleW > 160, `${name}: What changed titles have room to read (${Math.round(ST.changeTitleW)}px)`);
    check(ST.heads.join('|') === 'What changed|Regional roundup', `${name}: headings (${ST.heads})`);
    const strip = ['gulf', 'hormuz', 'iran', 'redsea', 'iraq', 'levant'];
    check([...ST.lights.map(l => l.id)].sort().join() === [...strip].sort().join() && ST.lights.every(l => new RegExp(`\\b${published[l.id]}\\b`).test(l.text) && /[A-Za-z]{4,}/.test(l.text.replace(/^\S+\s/, ''))),
      `${name}: six theatre lights show published level number and word (${ST.lights.map(l => l.text).join(' | ')})`);
    const day = new Date(obsDate + 'T12:00:00Z').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' });
    // With a futures quote from the last four days the strip leads with it and keeps the last settlement beside it.
    const bz = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/market-quotes.json'), 'utf8')).BZ;
    const liveQuote = Number.isFinite(bz?.price) && Date.now() - bz.at * 1000 < 4 * 864e5;
    check(ST.brent.includes(brentText) && (liveQuote ? /Brent futures/.test(ST.brent) && ST.brent.includes('$' + bz.price.toFixed(2)) && /Close/.test(ST.brent) : /Close|Yahoo/.test(ST.brent)) && ST.brent.includes(day), `${name}: strip Brent states value, series and observation date (${ST.brent})`);
    check(ST.brentInTape, `${name}: Brent leads Today's top strip of indicators`);
    const brentGap = await page.evaluate(() => {
      const button = document.querySelector('#tsBrent [data-kpi="brent"]');
      const small = button?.querySelector('small:not(.sr-only)');
      const before = small?.previousElementSibling;
      if (!small || !before) return null;
      const time = small.getBoundingClientRect(), quote = before.getBoundingClientRect();
      return Math.max(time.top - quote.bottom, time.left - quote.right);
    });
    if (brentGap !== null) check(brentGap >= 2, `${name}: Brent's quote time is spaced from the price move (${brentGap}px)`);
    check(ST.brentCount === 1 && ST.tape?.includes(settled.toFixed(2)), `${name}: Markets snapshots show the daily close alongside Today's delayed quote`);
    await page.goto(BASE + '#scenarios', { waitUntil: 'domcontentloaded' });
    if (mobile) await page.locator('.card:has(> #ranges) .pf-btn').click();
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
