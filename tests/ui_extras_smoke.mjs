// Interface additions: map time-range bar and 2D/3D toggle, layer info, the retired Views/Focus/peak-chip controls,
// the footer coverage line, and the phone quick-navigation bar.
// Usage: SERVE_ROOT=<repo> node tests/ui_extras_smoke.mjs [baseUrl] [outDir]
// Exit code = number of failed checks.
import { chromium } from 'playwright';
import fs from 'node:fs';
const BASE = process.argv[2] || 'http://localhost:8765/';
const fails = [];
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) fails.push(msg); };
const TYPES = { html: 'text/html', js: 'text/javascript', css: 'text/css', json: 'application/json', geojson: 'application/json' };
const origin = new URL(BASE).origin;
const browser = await chromium.launch({
  ...(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}),
});
async function open(vp, mobile, hash = '') {
  const ctx = await browser.newContext({ viewport: vp, isMobile: mobile, hasTouch: mobile });
  await ctx.route(url => url.origin !== origin, r => r.abort());
  await ctx.route(url => url.origin === origin, r => {
    let p = new URL(r.request().url()).pathname; if (p.endsWith('/')) p += 'index.html';
    const f = process.env.SERVE_ROOT + p;
    if (!fs.existsSync(f) || fs.statSync(f).isDirectory()) return r.fulfill({ status: 404, body: '' });
    r.fulfill({ status: 200, contentType: TYPES[f.split('.').pop()] || 'application/octet-stream', body: fs.readFileSync(f) });
  });
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto(BASE + hash, { waitUntil: 'domcontentloaded' });
  await page.waitForFunction(() => document.getElementById('gulf60') && document.querySelector('#g60List li:not(.empty)'), null, { timeout: 20000 }).catch(() => {});
  return { ctx, page, errors };
}

/* ---- desktop ---- */
{
  const { ctx, page, errors } = await open({ width: 1440, height: 900 }, false);
  const gone = await page.evaluate(() => ['threatChip', 'openViews', 'toggleFocus', 'askChip', 'myMenu', 'todayDesk', 'pulseStack'].filter(id => document.getElementById(id)));
  check(!gone.length, `desktop: retired controls are gone (${gone.join(',') || 'none'})`);
  const cov = await page.locator('#footCoverage').evaluate(e => ({ hidden: e.hidden, text: e.textContent, state: e.dataset.state }));
  check(!cov.hidden && /^News coverage: (full|partial|limited) · \d+ of \d+ feeds usable/.test(cov.text), `desktop: footer coverage line (${cov.text})`);
  const upd = await page.evaluate(() => document.getElementById('footUpdated').textContent);
  check(/^Updated \d{1,2} [A-Z][a-z]{2}, \d{2}:\d{2} Dubai$/.test(upd), 'desktop: the single "Updated" footnote is unchanged');

  // time-range bar and projection toggle (Today mini-map shares the same controls)
  await page.evaluate(() => { location.hash = 'map'; });
  await page.waitForSelector('#mapRange [data-range="7d"]');
  await page.click('#mapRange [data-range="7d"]');
  const range = await page.evaluate(() => ({ hash: location.hash, sel: document.getElementById('mapWindowSel').value, on: document.querySelector('#mapRange .on')?.dataset.range }));
  // The URL hash is only written once the basemap has loaded, which this offline test never allows.
  check(range.sel === '7d' && range.on === '7d', `desktop: time-range bar drives the window select (${range.sel}, ${range.on})`);
  await page.click('#mapProj [data-proj="3d"]');
  let proj = await page.evaluate(() => ({ stored: localStorage.getItem('menaMapGlobe'), on: document.querySelector('#mapProj .on')?.dataset.proj }));
  check(proj.stored === '1' && proj.on === '3d', 'desktop: 3D toggle is remembered');
  await page.click('#mapProj [data-proj="2d"]');
  proj = await page.evaluate(() => ({ stored: localStorage.getItem('menaMapGlobe'), on: document.querySelector('#mapProj .on')?.dataset.proj }));
  check(proj.stored === '0' && proj.on === '2d', 'desktop: 2D toggle restores the flat map');
  check(await page.locator('#mapProj [data-fs]').count() === 1, 'desktop: full-screen button present');

  // layer info
  const layersBtn = page.locator('text=/^Layers/').first();
  if (await layersBtn.count()) await layersBtn.click().catch(() => {});
  const infos = await page.locator('.ml-i').count();
  check(infos >= 10, `desktop: layers carry info buttons (${infos})`);
  if (infos) {
    await page.locator('.ml-i').first().evaluate(e => e.click());
    check(await page.locator('.ml-tip').count() === 1, 'desktop: info button shows its text inline');
    await page.locator('.ml-i').first().evaluate(e => e.click());
    check(await page.locator('.ml-tip').count() === 0, 'desktop: info button hides it again');
  }

  // Header: Search, one Watchlist link, More. No Views dialog, Focus toggle or first-visit chooser.
  await page.evaluate(() => { location.hash = 'overview'; });
  check(!(await page.locator('.sv-dialog').count()), 'desktop: no Views dialog or first-visit chooser');
  const head = await page.evaluate(() => ({
    watch: document.querySelector('.terminal-actions a[href="#following"]')?.textContent.trim(),
    more: [...document.querySelectorAll('#deskMenu a')].map(a => a.textContent.trim()),
  }));
  check(/^Watchlist/.test(head.watch || '') && head.more.includes('Methodology') && head.more.includes('Ask AI') && head.more.includes('Trust'), `desktop: header has Watchlist link and More holds Methodology, Ask AI, Trust (${head.more})`);
  check(!errors.length, `desktop: no page errors ${errors.join(' | ')}`);
  await ctx.close();
}

/* ---- phone ---- */
{
  const { ctx, page, errors } = await open({ width: 390, height: 844 }, true);
  const nav = await page.evaluate(() => {
    const n = document.getElementById('mobileNav');
    return { shown: !!n && getComputedStyle(n).display !== 'none', items: n ? n.querySelectorAll('[data-mn]').length : 0 };
  });
  check(nav.shown && nav.items === 6, 'phone: quick-navigation bar shows five views and Search');
  check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'phone: no horizontal overflow');
  await page.click('#mobileNav [data-mn="map"]');
  await page.waitForFunction(() => /^#map/.test(location.hash) && document.querySelector('#mobileNav .on')?.dataset.mn === 'map', null, { timeout: 5000 }).catch(() => {});
  check(await page.evaluate(() => /^#map/.test(location.hash) && document.querySelector('#mobileNav .on')?.dataset.mn === 'map'), 'phone: Map item navigates and highlights');
  await page.click('#mobileNav [data-mn="search"]');
  check(await page.evaluate(() => document.getElementById('cmd').open), 'phone: Search item opens the command bar');
  check(!errors.length, `phone: no page errors ${errors.join(' | ')}`);
  await ctx.close();
}

await browser.close();
console.log(fails.length ? `\n${fails.length} FAILED` : '\nAll checks passed');
process.exit(fails.length);
