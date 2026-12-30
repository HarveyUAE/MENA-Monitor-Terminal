// A ship incident sits where UKMTO says it was, on the map and in the news that reports it. Without a position it stays approximate.
// Usage: node tests/incident_positions_smoke.mjs [baseUrl]
import {createRequire} from 'node:module';
import assert from 'node:assert/strict';
const require = createRequire(import.meta.url);
let chromium; try { ({chromium} = require('playwright')); } catch { ({chromium} = require('/opt/node-tools/node_modules/playwright/index.js')); }
const base = process.argv[2] || 'http://localhost:8765/';
const now = new Date().toISOString();
const key = n => `196978a0-18e1-4505-b734-00000000000${n}`;
const event = (n, position) => ({id: 'e' + n, scope: 'hormuz', title: `UKMTO #${n} · Attack · Strait of Hormuz`, leadId: 'r' + n, firstSeenAt: now, updatedAt: now, publishedAt: now,
  latestReportAt: now, materialReportAt: now, status: 'official', evidenceVersion: 'v' + n, origins: ['UKMTO'], reports: [{id: 'r' + n, title: `UKMTO #${n} · Attack · Strait of Hormuz`,
    url: 'https://www.ukmto.org/recent-incidents#' + key(n), publisher: 'UKMTO', origin: 'UKMTO', source: 'ukmto', scope: 'hormuz', publishedAt: now, language: 'en', kind: 'official', excerpt: 'A tanker was struck.', ...(position ? {position} : {})}]});
const wire = n => ({t: now, firstSeenAt: now, storyFirstSeenAt: now, title: `UKMTO #${n} · Attack · Strait of Hormuz`, source: 'UKMTO', tag: 'Shipping', label: 'official', grade: 'A1', theatre: 'hormuz',
  severity: 4, eventKey: 'k' + n, eventId: 'k' + n, story: 's' + n, url: 'https://www.ukmto.org/recent-incidents?incident=' + key(n)});
// One notice reissued: a second record with its own key and a corrected position. And one news group about two incidents.
const again = {...wire(1), url: wire(1).url.replace(/1$/, '7'), eventKey: 'k7', eventId: 'k7', story: 's7', t: new Date(Date.now() - 6e5).toISOString()};
const mixed = [{...wire(5), eventKey: 'mix', eventId: 'mix', story: 'mix'}, {...wire(2), url: wire(2).url.replace(/2$/, '6'), title: 'UKMTO #6 · Attack · Strait of Hormuz', eventKey: 'mix', eventId: 'mix', story: 'mix', t: again.t}];
const events = [event(1, [56.533, 26.4]), event(2, [56.533, 24.967]), event(3), event(4, [999, 26]), event(6, [56.1, 26.2]), event(7, [56.6, 26.5])];
const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH});
try {
  const page = await browser.newPage({viewport: {width: 390, height: 844}});
  const errors = []; page.on('pageerror', e => errors.push(e.message));
  await page.route('**/*', route => {
    const url = route.request().url();
    if (!url.startsWith(base) || url.includes('maplibre-gl.js')) return route.abort();
    if (url.includes('data/feed.json')) return route.fulfill({json: {checkedAt: now, items: [...[1, 2, 3].map(wire), again, ...mixed], events: []}});
    if (url.includes('data/situation.json')) return route.fulfill({json: {checkedAt: now, events}});
    return route.continue();
  });
  const labels = async layer => {
    await page.goto('about:blank');
    await page.goto(`${base}#map/7d/${layer}/26.5,56.3,5`);
    await page.locator('#mapFallback circle title').first().waitFor({state: 'attached', timeout: 15000});
    return page.locator('#mapFallback circle').evaluateAll(all => all.map(c => [c.querySelector('title')?.textContent || '', +c.getAttribute('cx'), +c.getAttribute('cy')]).filter(([t]) => /UKMTO notice \d/.test(t)).sort());
  };
  const pins = await labels('maritime'), news = await labels('w-shipping');
  assert.equal(pins.length, 6, 'an incident without a usable position is still shown');
  assert.match(pins[0][0], /notice 1 [^]*Position given by UKMTO: 26\.40N 56\.53E/);
  assert.match(pins[1][0], /notice 2 [^]*Position given by UKMTO: 24\.97N 56\.53E/);
  assert.ok(![pins[2][0], pins[3][0]].some(t => /Position given/.test(t)), 'a missing or impossible position is not claimed');
  assert.ok(Math.abs(pins[0][1] - pins[1][1]) < 0.01 && pins[1][2] > pins[0][2], 'same longitude, further south, with no random offset');
  assert.equal(news.filter(([t]) => /UKMTO notice 1 /.test(t)).length, 1, 'a reissued notice stays one pin');
  assert.ok(news.filter(([t]) => /UKMTO notice 5 /.test(t)).every(([t]) => !/Position given/.test(t)), 'one incident never takes the position of another');
  for (const n of [0, 1]) assert.deepEqual(news[n].slice(1), pins[n].slice(1), 'the news pin and the incident pin agree');
  assert.deepEqual(errors, []);
  console.log('incident positions: passed');
} finally { await browser.close(); }
