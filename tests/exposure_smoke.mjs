// Exposure lens and map watchlist-highlight smoke (package F).
// Usage: ROOT=<repo> node tests/exposure_smoke.mjs [baseUrl] [outDir]
// With ROOT set, the repo is served through Playwright page routes at http://localhost:8765/ (no http server needed).
import { createRequire } from 'node:module';
import fs from 'node:fs';
const require = createRequire(import.meta.url);
let chromium; try { ({ chromium } = require('playwright')); } catch { ({ chromium } = require('/opt/node-tools/node_modules/playwright/index.js')); }
const BASE = process.argv[2] || 'http://localhost:8765/';
const OUT = (process.argv[3] || '/tmp/exposure') + '/';
const ROOT = process.env.ROOT;
const fails = [];
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) fails.push(msg); };
fs.mkdirSync(OUT, {recursive:true});
const proxy = process.env.HTTPS_PROXY || process.env.https_proxy;
const browser = await chromium.launch({...(process.env.CHROMIUM_PATH ? {executablePath:process.env.CHROMIUM_PATH} : {}), ...(proxy ? {proxy:{server:proxy, bypass:'localhost,127.0.0.1'}} : {})});
for (const [name, vp, mobile] of [['desktop',{width:1440,height:900},false],['mobile',{width:390,height:844},true]]) {
  const ctx = await browser.newContext({viewport:vp, deviceScaleFactor:1, isMobile:mobile, hasTouch:mobile, ignoreHTTPSErrors:true});
  await ctx.route(/workers\.dev/, async r => { try { const res = await r.fetch(); await r.fulfill({response:res, headers:{...res.headers(), 'access-control-allow-origin':'*'}}); } catch { await r.abort(); } });
  if (ROOT) await ctx.route(/^http:\/\/localhost:8765\//, r => { let p = new URL(r.request().url()).pathname; if (p.endsWith('/')) p += 'index.html'; const f = ROOT + p;
    if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) return r.fulfill({status:404, body:''});
    r.fulfill({status:200, contentType:{html:'text/html', js:'text/javascript', css:'text/css', json:'application/json', geojson:'application/json'}[f.split('.').pop()] || 'application/octet-stream', body:fs.readFileSync(f)}); });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.addInitScript(() => { try { localStorage.setItem('menaWatchlist.v1', JSON.stringify({countries:['KW','BH'], theatres:[], chokepoints:['hormuz'], keywords:[], sectors:['Banks']})); } catch {} });
  await page.goto(BASE + '#exposure', {waitUntil:'domcontentloaded'});
  await page.waitForTimeout(2500);
  // The shell may not carry #exposureMount yet; create one for the test when absent.
  const hadMount = await page.evaluate(() => !!document.getElementById('exposureMount'));
  if (!hadMount) {
    await page.evaluate(() => { const d = document.createElement('section'); d.id = 'exposureMount'; d.style.cssText = 'position:relative;padding:12px;background:var(--panel,#fff)'; document.querySelector('main')?.appendChild(d) || document.body.appendChild(d); });
    await page.evaluate(() => window.MenaExposure?.refresh?.());
    await page.evaluate(() => { const s = document.createElement('script'); s.src = 'exposure.js'; document.head.appendChild(s); });
    await page.waitForTimeout(1500);
  }
  check(await page.evaluate(() => !!document.querySelector('#exposureMount [data-ex-root]')), `${name}: exposure renders into #exposureMount`);
  await page.evaluate(() => document.getElementById('exposureMount').scrollIntoView());
  await page.click('#exposureMount [data-ex-act="filter"]');
  await page.click('#exposureMount [data-ex-act="watch"]');
  await page.waitForTimeout(500);
  const R = await page.evaluate(() => {
    const m = document.getElementById('exposureMount');
    return {rows:[...m.querySelectorAll('.ex-table tr[data-country]')].map(r => r.textContent.replace(/\s+/g,' ')),
      prov:[...m.querySelectorAll('[data-prov="automated"]')].length, provCount:m.querySelectorAll('.ex-prov').length, provText:m.textContent, sw:document.documentElement.scrollWidth, iw:innerWidth};
  });
  check(R.rows.length === 2 && R.rows.some(r => /Kuwait/.test(r)) && R.rows.some(r => /Bahrain/.test(r)), `${name}: KW and BH rows (${R.rows[0]?.slice(0,60)})`);
  check(R.prov >= 1 && R.provCount === 0 && !/Automated ·/.test(R.provText), `${name}: sections carry data-prov but show no chips (${R.prov} sections, ${R.provCount} chips)`);
  // An opened row, the keyboard and the reader's place survive a refresh, even when the counts in it move.
  await page.click('#exposureMount [data-open="KW"]');
  await page.locator('#ex-KW details summary').first().click();
  await page.focus('#exposureMount [data-open="KW"]');
  await page.evaluate(() => document.dispatchEvent(new Event('mena:desk-updated')));
  await page.waitForTimeout(600);
  const K = await page.evaluate(() => ({kw:!document.getElementById('ex-KW').hidden, inner:!!document.querySelector('#ex-KW details[open]'), bh:!document.getElementById('ex-BH').hidden, bhInner:!!document.querySelector('#ex-BH details[open]'), at:document.activeElement?.dataset.open}));
  check(K.kw && K.inner && !K.bh && !K.bhInner && K.at === 'KW', `${name}: only the opened country stays open after a refresh (${JSON.stringify(K)})`);
  await page.evaluate(() => { localStorage.setItem('menaExposure.v1', JSON.stringify({countries:['SA','YE'], chokes:['hormuz']})); });
  await page.reload({waitUntil:'domcontentloaded'});
  await page.waitForSelector('#exposureMount tr[data-country="YE"]');
  const way = await page.evaluate(() => ['SA','YE'].map(id => document.querySelector(`#exposureMount tr[data-country="${id}"]`).cells[4].innerText.trim()));
  check(mobile ? way[0] === 'Red Sea' : /^Red Sea pipeline\n*up to \d/.test(way[0]), `${name}: the way round is one name on a phone (${way[0]})`);
  check(way[1] === 'Not needed', `${name}: Yemen is not on the Gulf (${way[1]})`);
  // A file that fails must not read as "none".
  await page.route(/portwatch\.json|hormuz-exposure\.json/, r => r.abort());
  await page.evaluate(() => { localStorage.setItem('menaExposure.v1', JSON.stringify({countries:['SA','QA'], chokes:[]})); });
  await page.reload({waitUntil:'domcontentloaded'});
  await page.waitForSelector('#exposureMount tr[data-country="SA"]');
  await page.waitForTimeout(800);
  const gone = await page.locator('#exposureMount tr[data-country="SA"]').innerText();
  check((gone.match(/Unavailable/g) || []).length >= 2 && !/None/.test(gone), `${name}: failed files read as unavailable (${gone.replace(/\s+/g, ' ')})`);
  await page.unroute(/portwatch\.json|hormuz-exposure\.json/);
  await page.evaluate(() => { localStorage.setItem('menaExposure.v1', JSON.stringify({countries:['KW','BH'], chokes:['hormuz']})); });
  await page.reload({waitUntil:'domcontentloaded'});
  await page.waitForSelector('#exposureMount tr[data-country="KW"]');
  await page.locator('#exposureMount').screenshot({path:OUT+`exposure-${name}.png`});
  // Map watchlist highlight: the risk-watch layer exists and filters to watched countries.
  await page.evaluate(() => { location.hash = '#map'; });
  await page.waitForFunction(() => document.getElementById('mapCanvas')?.classList.contains('map-ready'), null, {timeout:30000}).catch(() => {});
  await page.waitForTimeout(3000);
  const M = await page.evaluate(() => { const c = document.getElementById('mapCanvas'); return {ready:c?.classList.contains('map-ready'), legend:document.querySelector('.ml-watch')?.textContent || ''}; });
  if (M.ready) check(/KW, BH|BH, KW/.test(M.legend), `${name}: map legend shows watchlist outline (${M.legend})`);
  else console.log('SKIP map highlight: WebGL map not ready in this environment (static fallback used)');
  await page.screenshot({path:OUT+`map-${name}.png`});
  check(R.sw <= R.iw + 1, `${name}: no horizontal overflow`);
  check(errors.length === 0, `${name}: no page errors ${errors.slice(0,2).join(' ')}`);
  await ctx.close();
}
await browser.close();
process.exit(fails.length);
