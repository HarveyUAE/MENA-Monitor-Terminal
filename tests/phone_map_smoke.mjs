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
// A finger that scrolls the page past the map.
const box = await page.locator('#mapFallback').boundingBox();
const touch = await context.newCDPSession(page);
const at = (x, y, id = 0) => ({x, y, id});
const x = box.x + box.width / 2, y = box.y + box.height / 2;
await touch.send('Input.dispatchTouchEvent', {type: 'touchStart', touchPoints: [at(x, y)]});
for (let i = 1; i <= 8; i++) await touch.send('Input.dispatchTouchEvent', {type: 'touchMove', touchPoints: [at(x, y - i * 25)]});
await touch.send('Input.dispatchTouchEvent', {type: 'touchEnd', touchPoints: []});
await page.waitForTimeout(700);
check(!seen.engine && await page.evaluate(() => scrollY > 50), 'scrolling past the map does not load it');
await page.evaluate(() => scrollTo(0, 0));
await page.waitForTimeout(300);
await touch.send('Input.dispatchTouchEvent', {type: 'touchStart', touchPoints: [at(x - 40, y, 0), at(x + 40, y, 1)]});
await touch.send('Input.dispatchTouchEvent', {type: 'touchEnd', touchPoints: []});
check(await loads(seen) === 1, 'a pinch loads it');
check(!seen.errors.length, 'no script errors ' + seen.errors.join(' | '));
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
