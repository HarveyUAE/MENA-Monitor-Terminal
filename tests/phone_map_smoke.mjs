// Today draws its own map, so neither a phone nor a computer downloads the interactive map's engine or tiles there.
// The Map page loads them. Usage: node tests/phone_map_smoke.mjs [baseUrl]
import {createRequire} from 'node:module';
const require = createRequire(import.meta.url);
let chromium, devices; try { ({chromium, devices} = require('playwright')); } catch { ({chromium, devices} = require('/opt/node-tools/node_modules/playwright/index.js')); }
const base = new URL(process.argv[2] || 'http://localhost:8765/');
let failed = 0;
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) failed++; };
const browser = await chromium.launch();
async function open(options, hash = '') {
  const context = await browser.newContext(options), page = await context.newPage();
  const seen = {engine: 0, tiles: 0, errors: []};
  page.on('request', r => { if (r.url().includes('maplibre-gl.js')) seen.engine++; if (/cartocdn/.test(r.url())) seen.tiles++; });
  page.on('pageerror', e => seen.errors.push(e.message));
  await page.route(u => u.origin !== base.origin, r => r.abort());
  await page.goto(base.href + hash);
  return {page, seen, done: () => context.close()};
}
const loads = async seen => { for (let i = 0; i < 80 && !seen.engine; i++) await new Promise(r => setTimeout(r, 100)); return seen.engine; };
for (const [name, options] of [['phone', devices['iPhone 13']], ['computer', {viewport: {width: 1280, height: 900}}]]) {
  let {page, seen, done} = await open(options);
  await page.waitForSelector('#gnMap svg.marks');
  await page.waitForTimeout(3000);
  check(!seen.engine && !seen.tiles, `${name}: Today draws its map without the interactive engine or outside tiles`);
  await page.evaluate(() => { location.hash = '#map'; });
  check(await loads(seen) === 1, `${name}: the Map page loads the engine`);
  check(!seen.errors.length, `${name}: no script errors ${seen.errors.join(' | ')}`);
  await done();
  // Without the engine the Map page draws a simple map whose countries are links.
  ({page, seen, done} = await open(options, '#map'));
  await page.waitForSelector('#mapFallback svg .fallback-land', {timeout: 20000});
  check(await page.locator('#mapFallback a[href^="#country/"]').count() >= 15, `${name}: the simple map links each country`);
  await done();
}
// Leaving the Map page while it is still loading is not a failure.
const {page, seen, done} = await open(devices['iPhone 13']);
let letGo; const slow = new Promise(r => { letGo = r; });
await page.route(u => u.pathname.endsWith('maplibre-gl.js'), async r => { await slow; await r.continue(); });
await page.route('https://basemaps.cartocdn.com/**', r => r.fulfill({json: {version: 8, sources: {}, layers: []}, headers: {'access-control-allow-origin': '*'}}));
await page.evaluate(() => { location.hash = '#map'; });
await loads(seen);
await page.evaluate(() => { location.hash = '#wires'; });
letGo();
await page.waitForTimeout(2500);
await page.evaluate(() => { location.hash = '#map'; });
await page.waitForSelector('#mapCanvas.map-ready', {timeout: 15000}).catch(() => {});
check(await page.locator('#mapCanvas.map-ready').count() === 1, 'a map left while loading opens on return');
await done();
await browser.close();
process.exit(failed ? 1 : 0);
