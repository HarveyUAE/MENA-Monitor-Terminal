// WP-D acceptance: the "So what" block on an event page (implications.js).
// Usage: node tests/implications_smoke.mjs [baseUrl] [outDir]
// Set SERVE_ROOT=<repo dir> to serve that folder through page routes at http://localhost:8765/ (no http server needed).
// Exit code = number of failed checks.
import { chromium } from 'playwright';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const BASE = process.argv[2] || 'http://localhost:8765/';
const OUT = (process.argv[3] || path.join(__dirname, 'out')) + '/';
const ROOT = process.env.SERVE_ROOT || path.resolve(__dirname, '..');
const fails = [];
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) fails.push(msg); };
const TYPES = {html:'text/html', js:'text/javascript', css:'text/css', json:'application/json', geojson:'application/json'};
(async () => {
  fs.mkdirSync(OUT, {recursive:true});
  const situation = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/situation.json'), 'utf8'));
  const hormuz = situation.events.find(e => e.scope === 'hormuz' && /^UKMTO.*Attack/.test(e.title)) || situation.events.find(e => e.scope === 'hormuz');
  const redsea = situation.events.find(e => e.scope === 'redsea');
  if (!hormuz || !redsea) { console.log('FAIL fixtures: need a hormuz and a redsea event in data/situation.json'); process.exit(1); }
  const proxy = process.env.HTTPS_PROXY || process.env.https_proxy;
  const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH,proxy:proxy?{server:proxy,bypass:'localhost,127.0.0.1'}:undefined});
  for (const [name, vp, mobile] of [['desktop',{width:1440,height:900},false],['mobile',{width:390,height:844},true]]) {
    const ctx = await browser.newContext({viewport:vp, deviceScaleFactor:1, isMobile:mobile, hasTouch:mobile, ignoreHTTPSErrors:true});
    await ctx.route(/workers\.dev/, async r => { try { const res = await r.fetch(); await r.fulfill({response:res, headers:{...res.headers(), 'access-control-allow-origin':'*'}}); } catch { await r.abort(); } });
    if (process.env.SERVE_ROOT) await ctx.route(/^http:\/\/localhost:8765\//, r => {
      let p = new URL(r.request().url()).pathname; if (p.endsWith('/')) p += 'index.html';
      const f = ROOT + p;
      if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) return r.fulfill({status:404, body:''});
      r.fulfill({status:200, contentType:TYPES[f.split('.').pop()] || 'application/octet-stream', body:fs.readFileSync(f)});
    });
    // A model-drafted implications block, to prove it is shown only with citations that resolve.
    const lead = hormuz.reports[0];
    await ctx.route(/data\/situation-assessments\.json/, r => r.fulfill({status:200, contentType:'application/json', body:JSON.stringify({version:1, entries:{[hormuz.id]:{
      evidenceVersion:hormuz.evidenceVersion, generatedAt:new Date().toISOString(), model:'test/model',
      what:{text:'Test what.', refs:[lead.id]}, why:{text:'Test why.', refs:[lead.id]}, watch:{text:'Test watch.', refs:[]},
      implications:{scenario:'iran', countries:['KW'], note:{text:'Test implication note.', refs:[lead.id]}}}}})}));
    const page = await ctx.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource|GL Driver|CORS/.test(m.text())) errors.push(m.text()); });
    const open = async (event, tag) => {
      await page.goto(BASE + 'index.html#event/situation/' + event.id, {waitUntil:'domcontentloaded'});
      await page.waitForSelector('#eventImplications [data-implications="ready"]', {timeout:30000}).catch(() => {});
      // So what sits in the closed "Background and context" fold; open it as a reader would.
      await page.evaluate(() => document.querySelector('#eventImplications')?.closest('details')?.setAttribute('open', ''));
      await page.locator('#eventImplications').scrollIntoViewIfNeeded().catch(() => {});
      await page.screenshot({path:OUT + `impl-${tag}-${name}.png`});
    };
    await open(hormuz, 'hormuz');
    const H = await page.evaluate(() => {
      const root = document.querySelector('#eventImplications');
      const q = s => [...root.querySelectorAll(s)];
      return {
        auto: !!root.querySelector('[data-prov="automated"]') && !/Automated/.test(root.innerText),
        indicators: q('.impl-ind').length, indLinks: q('.impl-ind a[href^="https://"]').length,
        statuses: q('.impl-dot').map(d => d.dataset.status),
        exposed: q('[data-impl="exposed"] .impl-cc').length,
        markets: q('[data-impl="markets"] .impl-mkt').length,
        next: q('[data-impl="next"] .impl-date').length, nextText: root.querySelector('[data-impl="next"]')?.innerText || '',
        note: root.querySelector('.impl-note')?.innerText || '',
        scrollW: document.documentElement.scrollWidth, innerW: innerWidth,
      };
    });
    check(H.auto, `${name}: block keeps data-prov and shows no Automated chip`);
    check(H.indicators >= 1 && H.indLinks >= 1, `${name}: >=1 linked scenario indicator with a source link (${H.indicators}/${H.indLinks})`);
    check(H.statuses.includes('red') || H.statuses.includes('amber'), `${name}: indicator status is shown (${H.statuses.join(',')})`);
    check(H.exposed >= 1, `${name}: exposed countries listed (${H.exposed})`);
    check(H.markets >= 1, `${name}: market rows listed (${H.markets})`);
    check(H.next <= 1 && !/crypto|petroleum inventories/i.test(H.nextText), `${name}: a next date is shown only when it is about this story (${H.nextText || "none"})`);
    check(/Test implication note/.test(H.note) && /UKMTO/.test(H.note), `${name}: cited model note shown with its report link`);
    check(H.scrollW <= H.innerW + 1, `${name}: no horizontal overflow (${H.scrollW}/${H.innerW})`);
    // A notice that meets no indicator shows no scenario block at all.
    const hijack = situation.events.find(e => e.scope === 'hormuz' && /Hijack/.test(e.title));
    if (hijack) {
      await open(hijack, 'nomatch');
      await page.waitForFunction(() => document.querySelector('#eventImplications')?.dataset.implFilled);
      check(!/No scenario indicator|Scenario indicators|Egyptian pound/.test(await page.locator('.rd-why').evaluate(el => el.hidden ? '' : el.innerText)), `${name}: no scenario block on a story that meets none`);
    }
    await open(redsea, 'redsea');
    const R = await page.evaluate(() => document.querySelector('#eventImplications [data-impl="touches"]')?.innerText || '');
    check(/Red Sea/.test(R), `${name}: Red Sea event links to the Red Sea scenario set`);
    // Situation view side panel shows the compact version.
    await page.goto(BASE + 'index.html#situation/hormuz/7d', {waitUntil:'domcontentloaded'});
    await page.locator('#sitInsight a[href^="#event/"]').waitFor();
    check(await page.locator('#sitInsight .impl-row').count() === 0, `${name}: what an event touches is on its own page, not repeated on the timeline`);
    check((await page.locator('#sitInsightAge').innerText()).trim() === '', `${name}: assessment age label is empty`);
    check(errors.length === 0, `${name}: no page errors ${errors.slice(0, 2).join(' | ')}`);
    await ctx.close();
  }
  await browser.close();
  console.log(fails.length ? `\n${fails.length} FAILED` : '\nAll implications checks passed');
  process.exit(fails.length);
})();
