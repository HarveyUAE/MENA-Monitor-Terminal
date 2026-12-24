// P0 acceptance smoke for the MENA map/landing upgrade.
// Usage: (cd <repo> && python3 -m http.server 8765 &) ; node tests/map_smoke.mjs [baseUrl] [outDir]
// Exit code = number of failed checks. Screenshots: landing-{desktop,mobile}.png, fullmap-{desktop,mobile}.png
import { chromium } from 'playwright';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const BASE = process.argv[2] || 'http://localhost:8765/';
const OUT = (process.argv[3] || path.join(__dirname, 'out')) + '/';
const fails = [];
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) fails.push(msg); };
(async () => {
  (await import('node:fs')).mkdirSync(OUT, {recursive:true});
  const proxy = process.env.HTTPS_PROXY || process.env.https_proxy;
  const browser = await chromium.launch({
    ...(proxy ? {proxy:{server:proxy, bypass:'localhost,127.0.0.1'}} : {}),
    ...(process.env.CHROMIUM_PATH ? {executablePath:process.env.CHROMIUM_PATH} : {}),
  });
  for (const [name, vp, mobile] of [['desktop',{width:1440,height:900},false],['mobile',{width:390,height:844},true]]) {
    const ctx = await browser.newContext({viewport:vp, deviceScaleFactor:1, isMobile:mobile, hasTouch:mobile});
    // The worker pins CORS to the production origin; mirror it so localhost runs see real worker data.
    await ctx.route(/workers\.dev/, async r => { try { const res = await r.fetch(); await r.fulfill({response:res, headers:{...res.headers(), 'access-control-allow-origin':'*'}}); } catch { await r.abort(); } });
    const page = await ctx.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    page.on('console', m => { if (m.type() === 'error' && !/Failed to load resource|GL Driver|CORS/.test(m.text())) errors.push(m.text()); });
    // ---- landing ----
    await page.goto(BASE, {waitUntil:'domcontentloaded'});
    await page.waitForFunction(() => document.getElementById('mapCanvas')?.classList.contains('map-ready'), null, {timeout:30000}).catch(()=>{});
    await page.waitForTimeout(4000);
    await page.screenshot({path:OUT+`landing-${name}.png`});
    const L = await page.evaluate(() => {
      const attr = document.querySelector('#overviewMapMount .maplibregl-ctrl-attrib');
      const stage = document.querySelector('#overviewMapMount .map-stage')?.getBoundingClientRect();
      return {
        attrH: attr ? attr.getBoundingClientRect().height : 0, stageH: stage?.height || 0,
        status: document.getElementById('mapStatus')?.textContent || '',
        sw: document.documentElement.scrollWidth, iw: innerWidth,
      };
    });
    check(L.sw <= L.iw, `${name} landing: no horizontal page scroll (${L.sw} <= ${L.iw})`);
    check(L.attrH < 30, `${name} landing: map attribution collapsed (height ${Math.round(L.attrH)}px)`);
    check(!/outages unavailable|satellite fires unavailable/.test(L.status), `${name} landing: no unconfigured-layer noise in status ("${L.status}")`);
    if (mobile) {
      // The interactive map loads on request on a phone; the same region must be in view once it has.
      await page.evaluate(() => document.getElementById('mapCanvas').click());
      await page.waitForFunction(() => document.getElementById('mapCanvas').classList.contains('map-ready'), null, {timeout:30000}).catch(()=>{});
    }
    // The Today card opens Gulf-weighted: Cairo (31,30), Iran east (60,31), Oman (57,21) and Yemen (44,15) must be inside the canvas, including on mobile
    const fit = await page.evaluate(() => window.menaMapDebug?.inView?.([[31,30],[60,31],[57,21],[44,15]]));
    check(fit === true, `${name} landing: default view fits Cairo..Iran..Oman..Yemen (menaMapDebug.inView -> ${fit})`);
    // The optional regional wire panel is gone from Today (News carries the wire).
    check(await page.locator('#todayDesk').isHidden(), `${name} landing: no "More panels" drawer`);
    // ---- full map ----
    await page.goto(BASE + '#map', {waitUntil:'domcontentloaded'});
    await page.waitForFunction(() => document.getElementById('mapCanvas')?.classList.contains('map-ready'), null, {timeout:30000}).catch(()=>{});
    await page.waitForTimeout(4000);
    await page.screenshot({path:OUT+`fullmap-${name}.png`});
    const tags = await page.locator('#mapCanvas .map-crossing').evaluateAll(links => links.map(a => ({
      name:a.textContent, href:a.getAttribute('href'), rect:a.getBoundingClientRect().toJSON()
    })));
    check(tags.some(t=>t.name==='Strait of Hormuz'&&t.href==='#theatres/hormuz'),name+' map links Hormuz to its profile');
    if(!mobile)check(tags.length===5,'all five maritime crossings have labels on the expanded map');
    check(tags.every(({rect:a},i)=>tags.slice(i+1).every(({rect:b})=>a.right<=b.left||a.left>=b.right||a.bottom<=b.top||a.top>=b.bottom)),name+' crossing labels do not overlap');
    const fitFull = await page.evaluate(() => window.menaMapDebug?.inView?.([[-7,32],[60,31],[57,21],[44,15]]));
    check(fitFull === true, `${name} full map: default view fits the region (${fitFull})`);
    if (!mobile) {
      // layer toggle keeps keyboard focus
      await page.locator('#mapLayerToggle').click();
      await page.focus('[data-map-layer="pipelines"]'); await page.keyboard.press('Space'); await page.waitForTimeout(300);
      const f = await page.evaluate(() => document.activeElement?.dataset?.mapLayer);
      check(f === 'pipelines', `desktop full map: focus stays on toggled layer checkbox (got ${f})`);
      await page.keyboard.press('Escape');
      check(await page.locator('#mapLayerToggle').getAttribute('aria-expanded') === 'false', 'desktop full map: Escape closes layers');
      // no permanently-empty layers listed
      const rows = await page.$$eval('[data-map-layer]', b => b.map(x => x.dataset.mapLayer));
      check(!rows.includes('w-regulation'), 'desktop full map: empty Regulation wire layer removed');
      // wheel zoom works on the full map without Ctrl
      const z0 = await page.evaluate(() => window.menaMapDebug?.zoom?.());
      const box = await page.$eval('#mapCanvas', e => { const r = e.getBoundingClientRect(); return [r.x + r.width/2, r.y + r.height/2]; });
      await page.mouse.move(...box); await page.mouse.wheel(0, -500); await page.waitForTimeout(1200);
      const z1 = await page.evaluate(() => window.menaMapDebug?.zoom?.());
      check(Number.isFinite(z0) && z1 > z0, `desktop full map: plain wheel zooms (${z0} -> ${z1})`);
      // popup from list, Esc closes it
      await page.locator('#mapList button').first().click(); await page.waitForTimeout(2000);
      check(!!(await page.$('.maplibregl-popup')), 'desktop full map: list item opens popup');
      await page.keyboard.press('Escape'); await page.waitForTimeout(300);
      check(!(await page.$('.maplibregl-popup')), 'desktop full map: Escape closes popup');
      // search box exists and flies to a country
      const search = await page.$('#mapSearch');
      check(!!search, 'desktop full map: on-map search box #mapSearch exists');
      if (search) { await search.fill('Kuwait'); await page.keyboard.press('Enter'); await page.waitForTimeout(2500);
        const c = await page.evaluate(() => window.menaMapDebug?.center?.());
        check(c && Math.abs(c[0]-47.5) < 2.5 && Math.abs(c[1]-29.3) < 2.5, `desktop full map: search "Kuwait" centres map on Kuwait (${c})`); }
      // deep link round-trip
      await page.goto(BASE + '#map/7d/shipping/26.50,56.20,6.0'); await page.waitForTimeout(5000);
      const dl = await page.evaluate(() => ({h:location.hash, p:document.getElementById('mapPresetSel')?.value, c:window.menaMapDebug?.center?.()}));
      check(dl.p === 'shipping' && dl.c && Math.abs(dl.c[0]-56.2) < 0.3, `desktop deep link restores preset + view (${JSON.stringify(dl)})`);
    }
    check(errors.length === 0, `${name}: no page errors (${errors.slice(0,3).join(' | ')})`);
    await ctx.close();
  }
  await browser.close();
  console.log(`\n${fails.length} failing check(s)`);
  process.exit(fails.length);
})();
