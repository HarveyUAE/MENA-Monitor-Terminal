// Interface additions: map time-range bar and 2D/3D toggle, layer info, Views (saved views), Focus mode,
// peak-level chip, footer coverage line, and the phone quick-navigation bar.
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
  const chip = await page.locator('#threatChip').evaluate(e => ({ hidden: e.hidden, text: e.textContent, title: e.title, stale:e.dataset.stale }));
  const suffix=chip.stale==="dated"?" · stale":chip.stale==="unknown"?" · date unavailable":"";
  check(!chip.hidden && new RegExp("^Highest risk [1-5]/5"+suffix+"$").test(chip.text) && /Highest theatre level/.test(chip.title), `desktop: peak chip (${chip.text})`);
  const cov = await page.locator('#footCoverage').evaluate(e => ({ hidden: e.hidden, text: e.textContent, state: e.dataset.state }));
  check(!cov.hidden && /^News coverage: (full|partial|limited) · \d+ of \d+ feeds usable/.test(cov.text), `desktop: footer coverage line (${cov.text})`);
  const upd = await page.evaluate(() => document.getElementById('footUpdated').textContent);
  check(/^Wire last fetched \d{1,2} [A-Z][a-z]{2}, \d{2}:\d{2} Dubai$/.test(upd), 'desktop: the footnote identifies the successful wire fetch');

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

  // Views: no auto-open under automation, saved views round trip
  await page.evaluate(() => { location.hash = 'overview'; });
  check(!(await page.locator('.sv-dialog[open]').count()), 'desktop: chooser does not auto-open under automation');
  await page.click('#openViews');
  check(await page.locator('.sv-dialog[open] .sv-list a').count() === 6 && await page.locator('.sv-dialog[open] .sv-list a[href="#situation"]').count() === 1, 'desktop: Views lists six starting points including the timeline');
  await page.fill('#svName', 'Smoke view');
  await page.click('#svSaveForm button');
  let saved = await page.evaluate(() => JSON.parse(localStorage.getItem('menaSavedViews.v1') || '[]'));
  check(saved.length === 1 && saved[0].name === 'Smoke view' && /^#/.test(saved[0].hash), 'desktop: saved view stored');
  await page.click('.sv-del');
  saved = await page.evaluate(() => JSON.parse(localStorage.getItem('menaSavedViews.v1') || '[]'));
  check(saved.length === 0, 'desktop: saved view deleted');
  await page.evaluate(() => { localStorage.setItem('menaSavedViews.v1', JSON.stringify([{ name: 'bad', hash: 'javascript:alert(1)' }, { name: 'ok', hash: '#scorecards' }])); });
  await page.evaluate(() => document.querySelector('.sv-dialog').close());
  await page.click('#openViews');
  const links = await page.locator('.sv-saved a').evaluateAll(a => a.map(x => x.getAttribute('href')));
  check(links.join() === '#scorecards', `desktop: saved views with unsafe links are ignored (${links})`);
  await page.evaluate(() => document.querySelector('.sv-dialog').close());

  // Focus mode
  await page.click('#toggleFocus');
  const focus = await page.evaluate(() => ({
    on: document.documentElement.hasAttribute('data-focus'),
    brief: !!document.getElementById('gulf60').offsetParent,
    changes: !!document.getElementById('todayChanges').offsetParent,
    stored: localStorage.getItem('menaFocus.v1'),
  }));
  check(focus.on && focus.brief && !focus.changes && focus.stored === '1', 'desktop: Focus keeps the brief and hides the rest of Today');
  await page.keyboard.press('Escape');
  check(!(await page.evaluate(() => document.documentElement.hasAttribute('data-focus'))), 'desktop: Esc leaves Focus');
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
  check(nav.shown && nav.items === 6, 'phone: quick-navigation bar shows six items');
  const hidden = await page.evaluate(() => ['openViews', 'toggleFocus', 'threatChip'].every(id => getComputedStyle(document.getElementById(id)).display === 'none'));
  check(hidden, 'phone: Views, Focus and the peak chip are hidden to keep the header clear');
  check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'phone: no horizontal overflow');
  await page.click('#mobileNav [data-mn="map"]');
  await page.waitForFunction(() => location.hash==="#overview/map" && document.querySelector('#mobileNav .on')?.dataset.mn === 'map', null, { timeout: 5000 }).catch(() => {});
  check(await page.evaluate(() => location.hash==="#overview/map" && document.querySelector('#mobileNav .on')?.dataset.mn === 'map'), 'phone: Map item navigates and highlights');
  await page.click('#mobileNav [data-mn="search"]');
  check(await page.evaluate(() => document.getElementById('cmd').open), 'phone: Search item opens the command bar');
  check(!errors.length, `phone: no page errors ${errors.join(' | ')}`);
  await ctx.close();
}

await browser.close();
console.log(fails.length ? `\n${fails.length} FAILED` : '\nAll checks passed');
process.exit(fails.length);
