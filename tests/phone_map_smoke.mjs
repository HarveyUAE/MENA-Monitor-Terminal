// On a phone, Today opens with the drawn map. The interactive map loads when the reader asks for it, not before.
// Usage: node tests/phone_map_smoke.mjs [baseUrl]
import {createRequire} from 'node:module';
const require = createRequire(import.meta.url);
let chromium, devices; try { ({chromium, devices} = require('playwright')); } catch { ({chromium, devices} = require('/opt/node-tools/node_modules/playwright/index.js')); }
const base = new URL(process.argv[2] || 'http://localhost:8765/');
let failed = 0;
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) failed++; };
const browser = await chromium.launch();
async function open(options, hash = '', storage = {}) {
  const context = await browser.newContext(options), page = await context.newPage();
  const seen = {engine: 0, errors: []};
  page.on('request', r => { if (r.url().includes('maplibre-gl.js')) seen.engine++; });
  page.on('pageerror', e => seen.errors.push(e.message));
  await page.route(u => u.origin !== base.origin, r => r.abort());
  await page.addInitScript(values => { for (const [k, v] of Object.entries(values)) localStorage.setItem(k, v); }, storage);
  await page.goto(base.href + hash);
  return {context, page, seen, done: () => context.close()};
}
const phone = devices['iPhone 13'];
const loads = async seen => { for (let i = 0; i < 40 && !seen.engine; i++) await new Promise(r => setTimeout(r, 100)); return seen.engine; };

let {context, page, seen, done} = await open(phone);
await page.waitForSelector('#mapFallback svg .fallback-land');
await page.waitForSelector('#mapFallback .crossing-tag');
await page.waitForTimeout(3000);
check(!seen.engine, 'Today shows the drawn map without loading the interactive one');
check(await page.locator('#mapFallback a[href^="#country/"]').count() >= 15 && !await page.locator('#mapRetry').isVisible(), 'its countries are links and nothing is reported as unavailable');
check(await page.locator('#mapFallback [data-map-group]').count() > 0 && /Tap a number/.test(await page.locator('.fallback-map-note').textContent()), 'reports close together share a counted circle, and the note says how to open it');
// Every report is counted once: the circles and the single dots add up to the reports inside the frame.
const centresOf = await page.locator('#mapFallback .fallback-group').all();
const drawn = await page.evaluate(() => [...document.querySelectorAll('#mapFallback .fallback-group text')].reduce((n, t) => n + Number(t.textContent), 0) + document.querySelectorAll('#mapFallback .map-reach').length);
check(drawn > centresOf.length, `reports in the frame are drawn or counted (${drawn})`);
const centres = await page.evaluate(() => [...document.querySelectorAll('#mapFallback .fallback-group circle, #mapFallback .map-reach')].map(c => { const r = c.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2, r.width]; }));
check(centres.every((a, i) => centres.slice(i + 1).every(b => Math.hypot(a[0] - b[0], a[1] - b[1]) >= 23.5)) && centres.every(c => c[2] >= 23.5), 'each has 24 pixels to itself');
const covered = await page.evaluate(() => [...document.querySelectorAll('#mapFallback .fallback-group text')].filter(t => { const r = t.getBoundingClientRect(); return document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)?.closest('.crossing-tag rect'); }).length);
check(covered <= 1, `counts are clear of the straits' labels when there is room (${covered} hidden)`); // a very busy day may leave no room
// A refresh redraws the map and leaves a keyboard reader on the same link.
const focused = await page.evaluate(async () => {
  const link = document.querySelector('#mapFallback a[href="#theatres/hormuz"]'); link.focus();
  await dispatchEvent(new Event('resize')); menaMapFocus([50, 27], 4.2);
  return {redrawn: !link.isConnected, href: document.activeElement?.getAttribute('href')};
});
check(focused.redrawn && focused.href === '#theatres/hormuz', 'a redraw keeps keyboard focus on the same link');
// A finger that scrolls the page past the map.
// The map follows the headlines, so bring it to the middle of the screen first.
const centre = () => page.locator('.today-map').evaluate(el => el.scrollIntoView({block: 'center', behavior: 'instant'}));
await centre();
const before = await page.evaluate(() => scrollY), box = await page.locator('#mapFallback').boundingBox();
const touch = await context.newCDPSession(page);
const at = (x, y, id = 0) => ({x, y, id});
const x = box.x + box.width / 2, y = box.y + box.height / 2;
await touch.send('Input.dispatchTouchEvent', {type: 'touchStart', touchPoints: [at(x, y)]});
for (let i = 1; i <= 8; i++) await touch.send('Input.dispatchTouchEvent', {type: 'touchMove', touchPoints: [at(x, y - i * 25)]});
await touch.send('Input.dispatchTouchEvent', {type: 'touchEnd', touchPoints: []});
await page.waitForTimeout(700);
check(!seen.engine && await page.evaluate(from => scrollY > from + 50, before), 'scrolling past the map does not load it');
await centre();
await page.waitForTimeout(300);
await touch.send('Input.dispatchTouchEvent', {type: 'touchStart', touchPoints: [at(x - 40, y, 0), at(x + 40, y, 1)]});
await touch.send('Input.dispatchTouchEvent', {type: 'touchEnd', touchPoints: []});
check(await loads(seen) === 1, 'a pinch loads it');
check(!seen.errors.length, 'no script errors ' + seen.errors.join(' | '));
await done();

// Real taps, a few pixels off the target as fingers are.
const free = (page, selector) => page.evaluate(selector => {
  for (const el of document.querySelectorAll(selector)) {
    const r = el.getBoundingClientRect(), x = r.x + r.width / 2 + 6, y = r.y + r.height / 2;
    const hit = document.elementFromPoint(x, y);
    if (hit === el || hit?.closest('a, g') === el.closest('a, g')) return {x, y, href: el.closest('a')?.getAttribute('href') || ''};
  }
}, selector);
const ready = async page => { await page.waitForSelector('#mapFallback .fallback-group'); await page.locator('.today-map').scrollIntoViewIfNeeded(); await page.waitForTimeout(1500); };
({page, seen, done} = await open(phone));
await ready(page);
const dot = await free(page, '#mapFallback a[href^="#"] .map-reach');
if (dot) {
await page.touchscreen.tap(dot.x, dot.y);
const title = await page.evaluate(href => document.querySelector(`#mapFallback a[href="${CSS.escape(href)}"]`)?.getAttribute('aria-label'), dot.href);
const reader = page.locator('dialog[open], [role=dialog]:not([hidden])').filter({hasText: title});
await reader.first().waitFor({timeout: 6000}).catch(() => {});
check(title && await reader.count() > 0 && !seen.engine, 'a tap beside a single dot opens its story');
} else console.log('SKIP every report in the frame shares a circle today, so there is no single dot to tap');
await done();

({page, seen, done} = await open(phone));
await page.route(u => u.pathname.endsWith('maplibre-gl.js'), r => seen.engine > 1 ? r.continue() : r.abort());
await ready(page);
const many = await free(page, '#mapFallback .fallback-group circle');
await page.touchscreen.tap(many.x, many.y);
await page.waitForFunction(() => /could not be loaded/.test(document.querySelector('.fallback-map-note')?.textContent), null, {timeout: 8000}).catch(() => {});
check(seen.engine === 1 && /could not be loaded/.test(await page.locator('.fallback-map-note').textContent()), 'a tap on a counted circle asks for the map, and a failed load says so');
await page.setViewportSize({width: 740, height: 390});
await page.waitForTimeout(600);
await page.setViewportSize({width: 390, height: 664});
await page.waitForTimeout(600);
check(await page.evaluate(() => [...document.querySelectorAll('#mapFallback .fallback-group circle')].every(c => c.getBoundingClientRect().width >= 23.5)), 'turning the phone there and back keeps the circles big enough');
await page.locator('.today-map').scrollIntoViewIfNeeded();
const again = await free(page, '#mapFallback .fallback-group circle');
await page.touchscreen.tap(again.x, again.y);
for (let i = 0; i < 40 && seen.engine < 2; i++) await page.waitForTimeout(100);
check(seen.engine === 2, 'a second tap tries again');
await done();

// Leaving Today while the map is still loading is not a failure.
({page, seen, done} = await open(phone));
let letGo; const slow = new Promise(r => { letGo = r; });
await page.route(u => u.pathname.endsWith('maplibre-gl.js'), async r => { await slow; await r.continue(); });
await page.route('https://basemaps.cartocdn.com/**', r => r.fulfill({json: {version: 8, sources: {}, layers: []}, headers: {'access-control-allow-origin': '*'}}));
await ready(page);
await page.locator('#mapProj [data-proj="2d"]').tap();
await loads(seen);
await page.evaluate(() => { location.hash = '#wires'; });
letGo();
await page.waitForTimeout(2500);
await page.evaluate(() => { location.hash = '#overview'; });
await page.waitForSelector('#mapCanvas.map-ready', {timeout: 15000}).catch(() => {});
check(await page.locator('#mapCanvas.map-ready').count() === 1, 'a map left while loading opens on return');
await done();

({page, seen, done} = await open(phone));
await page.waitForSelector('#mapFallback svg .fallback-land');
await page.locator('#mapProj [data-proj="3d"]').tap();
check(await loads(seen) === 1, 'the 3D button loads it');
await done();
({page, seen, done} = await open(phone));
await page.waitForSelector('#mapFallback svg .fallback-land');
await page.evaluate(() => { location.hash = '#map'; });
check(await loads(seen) === 1, 'the full map loads it');
await done();
({seen, done} = await open({viewport: {width: 1280, height: 900}}));
check(await loads(seen) === 1, 'a computer loads it at once');
await done();
await browser.close();
process.exit(failed ? 1 : 0);
