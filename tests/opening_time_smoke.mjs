// How long Today takes to open, on a computer and on a phone four times slower, over a 20 Mbit/s line with 60 ms of delay.
// Runs with the other smokes on every pull request, and against the live site twice a day (.github/workflows/speed.yml).
// Usage: node tests/opening_time_smoke.mjs [https address]   (without one it serves this repository itself)     Exit code = number of limits passed.
// The middle of three openings counts, and the limits leave room for a busy runner: they catch a step back, not a few
// milliseconds. 2,500 ms and 0.1 are what Google calls good for the largest text and for movement.
import {chromium, devices} from 'playwright';
import {createServer} from 'node:http';
import {readFileSync} from 'node:fs';
import {extname, join, normalize} from 'node:path';
import {gzipSync} from 'node:zlib';
import {topStories, topTexts} from '../scripts/top_stories.mjs';

const LOCAL = !/^https:/.test(process.argv[2] || '');
// The public server compresses what it sends, and the test server the smokes share does not, so this test brings its own.
const ROOT = process.env.SERVE_ROOT || process.env.ROOT || process.cwd();
const TYPES = {'.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.svg': 'image/svg+xml', '.woff2': 'font/woff2', '.webp': 'image/webp', '.png': 'image/png'};
const server = LOCAL && createServer((request, response) => {
  const name = normalize(decodeURIComponent(new URL(request.url, 'http://x').pathname)).replace(/^\/$/, '/index.html'), type = TYPES[extname(name)];
  let body;
  try { body = readFileSync(join(ROOT, name)); } catch { response.writeHead(404).end(); return; }
  const small = /text|json|svg/.test(type || '');
  response.writeHead(200, {'content-type': type || 'application/octet-stream', ...(small ? {'content-encoding': 'gzip'} : {})}).end(small ? gzipSync(body) : body);
});
if (server) await new Promise(ready => server.listen(0, '127.0.0.1', ready));
const BASE = server ? `http://127.0.0.1:${server.address().port}/` : process.argv[2];
const LIMITS = {'first paint, ms': 1800, 'largest text or picture, ms': 2500, 'page busy, ms': 3500, 'movement': .1, 'files that hold back the first paint': 5};
const middle = values => values.sort((a, b) => a - b)[Math.floor(values.length / 2)];
const browser = await chromium.launch({...(process.env.CHROMIUM_PATH ? {executablePath: process.env.CHROMIUM_PATH} : {})});
let failed = 0;

async function open(device, slower) {
  const context = await browser.newContext({...device, serviceWorkers: 'block'}), page = await context.newPage();
  const session = await context.newCDPSession(page);
  await session.send('Network.enable');
  await session.send('Network.emulateNetworkConditions', {offline: false, latency: 60, downloadThroughput: 2.5e6, uploadThroughput: 1e6});
  await session.send('Emulation.setCPUThrottlingRate', {rate: slower});
  if (LOCAL) {
    await page.route(url => url.origin !== new URL(BASE).origin, route => route.abort());
    // The data job writes the first headlines with the published code. A checkout's file is hours old and was written by the code
    // before this change, so choose them here from the same wire, by today's rule, and call them fresh.
    const read = name => JSON.parse(readFileSync(new URL('../data/' + name, import.meta.url), 'utf8'));
    const top = {...read('top.json'), ...topStories(read('feed.json')), ...topTexts(read('desk.json'), read('ai-brief.json'), read('taxonomy.json'))};
    await page.route('**/data/top.json*', route => route.fulfill({json: {...top, lastSuccessfulCheck: new Date().toISOString()}}));
  }
  await page.addInitScript(() => {
    const seen = window.__seen = {largest: 0, busy: 0, moved: 0};
    const watch = (type, use) => new PerformanceObserver(list => list.getEntries().forEach(use)).observe({type, buffered: true});
    watch('largest-contentful-paint', entry => { seen.largest = entry.startTime; });
    watch('longtask', entry => { seen.busy += Math.max(0, entry.duration - 50); });
    watch('layout-shift', entry => { if (!entry.hadRecentInput) seen.moved += entry.value; });
  });
  await page.goto(BASE, {waitUntil: 'load', timeout: 60000});
  await page.waitForTimeout(6000);
  const result = await page.evaluate(() => {
    const first = performance.getEntriesByName('first-contentful-paint')[0]?.startTime ?? Infinity;
    const before = document.querySelectorAll('link[rel="stylesheet"], head script[src]:not([defer]):not([async]):not([type="module"])').length;
    return [first, __seen.largest || Infinity, __seen.busy, __seen.moved, before];
  });
  await context.close();
  return result;
}

for (const [name, device, slower] of [['computer', {viewport: {width: 1440, height: 900}}, 1], ['phone', devices['iPhone 13'], 4]]) {
  const runs = [];
  for (let i = 0; i < 3; i++) runs.push(await open(device, slower));
  Object.entries(LIMITS).forEach(([what, limit], i) => {
    const value = middle(runs.map(run => run[i])), ok = value <= limit;
    if (!ok) failed++;
    console.log(`${ok ? 'PASS' : 'FAIL'} ${name}: ${what} ${limit < 1 ? value.toFixed(3) : Math.round(value)} (limit ${limit})${ok && value > .8 * limit ? ', close to it' : ''}`);
  });
}
await browser.close();
if (server) server.close();
process.exit(failed);
