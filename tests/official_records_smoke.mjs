// The two official-record cards on the Sources page: what they say, that publisher text cannot run, and what shows without data.
// Usage: node tests/official_records_smoke.mjs [baseUrl]
import {createRequire} from 'node:module';
import assert from 'node:assert/strict';
const require = createRequire(import.meta.url);
let chromium; try { ({chromium} = require('playwright')); } catch { ({chromium} = require('/opt/node-tools/node_modules/playwright/index.js')); }
const base = new URL(process.argv[2] || 'http://localhost:8765/');
const time = hours => new Date(Date.now() - hours * 36e5).toISOString();
const list = (by, over) => ({by, name: by + ' list', url: 'https://example.org/' + by, ok: true, checkedAt: time(1), total: 10, regional: 5, ...over});
const group = (n, over) => ({list: 'SDN', date: time(24 * n).slice(0, 10), op: 'listed', subject: 'Iran', count: 1, types: {vessel: 1}, countries: {AE: 1}, names: [{name: 'Ship ' + n, type: 'vessel'}], ...over});
const data = {version: 1, generatedAt: time(1),
  sanctions: {days: 45, lists: {SDN: list('OFAC SDN', {held: 12}), 'uk-fcdo': list('UK', {ok: false, checkedAt: time(80)}), 'un-sc': list('UN', {url: 'javascript:alert(1)'}), 'eu-oj': list('EU', {ok: false, additionsOnly: true, unread: [{celex: '32026R9', title: 'Regulation concerning restrictive measures in view of the situation in Guatemala'}]})},
    groups: [group(1, {count: 60, types: {entity: 57, vessel: 3}, countries: {AE: 40, IR: 20}, names: [{name: '<img src=x onerror=window.hacked=1>', type: 'entity'}]}), ...[2, 3, 4, 5, 6, 7].map(n => group(n)), group(1, {op: 'edited', count: 9, names: [{name: 'Old entry', type: 'entity'}]})]},
  warnings: {name: 'US NGA', url: 'https://msi.nga.mil/NavWarnings', ok: true, checkedAt: time(1), items: [
    {id: 'HYDROPAC 1/2026', area: 'hormuz', areaName: 'Gulf and Hormuz', kind: 'threat', issuedAt: time(48), text: 'STRAIT OF HORMUZ.\nOMAN.\n1. MINE REPORTED IN 26-24.58N 056-20.67E. <b>X</b>'},
    {id: 'HYDROPAC 2/2026', area: 'hormuz', areaName: 'Gulf and Hormuz', kind: 'threat', issuedAt: time(90), until: time(2), text: 'EXPIRED'},
    {id: 'HYDROPAC 3/2026', area: 'redsea', areaName: 'Red Sea and Gulf of Aden', kind: 'hazard', issuedAt: time(90), text: 'RED SEA.\nLIGHT UNLIT.'}]}};
const on = {by: 'OFAC SDN', name: 'Old Name', programs: ['IRAN-EO13902'], since: '2026-04-24'};
const near = {version: 2, generatedAt: time(1), days: 7, source: 'https://hormuz.data-tracking.net/', listsRead: [{by: 'OFAC SDN', url: 'https://example.org/ofac', readOn: time(2).slice(0, 10)}, {by: 'UK', url: 'https://example.org/uk', readOn: time(200).slice(0, 10)}],
  crossings: {ok: true, checkedAt: time(1), checked: 150, unchecked: 3, tracker: {listingsTo: '2026-12-21', nameOnly: 4, untied: ['BREEZ']}, rows: [{name: '<b>NEWNAME</b>', flag: 'KM', type: 'Crude Oil Tanker', basis: 'mmsi', at: time(30), direction: 'out', lists: [on]}, {name: 'LONG GONE', flag: 'KM', type: 'Tanker', basis: 'mmsi', at: time(300), direction: 'out', lists: [on]}]},
  transfers: {ok: true, checkedAt: time(1), checked: 5, unchecked: 2, rows: [{at: time(20), area: 'Muscat', ships: [{name: 'LISTED ONE', flag: 'PA', type: 'Tanker', basis: 'imo', imo: '9187629', lists: [on]}, {name: 'OTHER SHIP', flag: 'LR', imo: '1087512'}]}]},
  loadings: {ok: false, checkedAt: time(80), checked: 1, unchecked: 6, rows: []},
  area: {ok: true, checkedAt: time(1), total: 1, checked: 1900, unchecked: 40, rows: [{name: 'ANCHORED', flag: 'IR', type: 'Tanker', basis: 'mmsi', area: 'Gulf of Oman', at: time(1), lists: [on]}]}};
const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH});
try {
  for (const width of [1440, 390, 320]) {
    const page = await browser.newPage({viewport: {width, height: 860}});
    const errors = []; page.on('pageerror', e => errors.push(e.message));
    await page.route(u => u.origin !== base.origin, r => r.abort());
    await page.route('**/data/official-records.json*', r => r.fulfill({json: data}));
    await page.route('**/data/listed-ships.json*', r => r.fulfill({json: near}));
    await page.goto(new URL('#signals', base).href);
    const [ships, lists, nav] = [0, 1, 2].map(n => page.locator('#officialRecords > .card').nth(n));
    await nav.waitFor();
    assert.match(await ships.innerText(), /LISTED ONE \(listed as Old Name\)[^]*Side by side at sea with OTHER SHIP, Muscat · Tanker, Panama flag · OFAC SDN[^]*<b>NEWNAME<\/b>[^]*Left the Gulf · Crude Oil Tanker, Comoros flag/);
    assert.ok(!(await ships.textContent()).includes('LONG GONE'), 'an old file does not go on naming ships');
    assert.match(await ships.locator('.ch + .official-first').innerText(), /^Partial coverage, not a screening result\./, 'the limits come before any ship');
    assert.match(await page.locator('#sourcesTitle').innerText(), /ships? on a sanctions list crossed Hormuz in the past 7 days; \d+ security warnings? (?:is|are) in force at sea\.$/, 'the page opens on its answer');
    const said = (await ships.locator('.official-note').allTextContents()).join(' ');
    assert.match(said, /150 of 153 ships that crossed, 5 of 7 ships in oil transfers, 1 of 7 tankers loading at Fujairah, 1,900 of 1,940 ships in the area\. 4 ships that share only a name[^]*Left open: BREEZ/);
    for (const part of [/listings to 21 Dec(?: 2026)? \(CC BY-NC 4\.0\)/, /Fujairah loadings last read/, /the UK list was last read/i]) assert.match(said, part);
    await ships.locator('summary').nth(1).click();
    assert.match(await ships.locator('.official-text').nth(1).innerText(), /OFAC SDN: listed as Old Name on 24 Apr 2026 \(IRAN-EO13902\)\s+Broadcasts the radio number/);
    assert.ok(await ships.getByText('ANCHORED').isHidden(), 'ships in the area wait behind a tap');
    await ships.getByText('Show 1 listed ship in the area').click();
    assert.ok(await ships.getByText('ANCHORED').isVisible());
    assert.match(await lists.locator('summary').first().innerText(), /OFAC SDN · Iran[^]*Listed · 57 organizations, 3 ships · United Arab Emirates, Iran/);
    assert.equal(await lists.locator('ol').first().locator(':scope > li').count(), width < 840 ? 3 : 5);
    await lists.locator('summary').first().click();
    assert.match(await lists.locator('.official-names').first().innerText(), /<img src=x[^]*and 59 more/);
    assert.equal(await page.evaluate(() => window.hacked), undefined);
    assert.equal(await lists.locator('a[href^="javascript"]').count(), 0);
    await lists.getByText(`Show ${width < 840 ? 4 : 2} earlier`).click();
    assert.ok(await lists.getByText('Ship 7').count());
    assert.ok(await lists.getByText('Old entry').isHidden(), 'edits wait behind a tap');
    await lists.getByText('Show edits to older entries (9 names)').click();
    const stale = await lists.locator('.official-stale').innerText();
    assert.match(stale, /UK list last read \d+ \w+(?: \d{4})?\.[^]*OFAC SDN list: 12 removals are being confirmed/);
    assert.match((await lists.locator('.official-how').textContent()), /names that a law adds and ties to this region\. EU removals are not covered/);
    assert.match(stale, /One recent EU law could not be read: the situation in Guatemala\./);
    assert.match(await nav.locator('summary').first().innerText(), /Mine reported[^]*Gulf and Hormuz · Security/, 'a notice in capitals reads as a sentence');
    assert.ok(!(await nav.textContent()).includes('EXPIRED'));
    await nav.getByText('Show 1 routine notice').click();
    assert.ok(await nav.locator('summary').filter({hasText: 'Light unlit'}).first().isVisible(), 'a routine notice reads as a sentence too');
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'no sideways scrolling at ' + width);
    if (width < 840) for (const box of await page.locator('#officialRecords summary:visible').evaluateAll(all => all.map(s => s.getBoundingClientRect().height))) assert.ok(box >= 44, 'touch target ' + box);
    assert.deepEqual(errors, []);
    await page.close();
  }
  const blind = await browser.newPage();
  await blind.route(u => u.origin !== base.origin, r => r.abort());
  await blind.route('**/data/official-records.json*', r => r.fulfill({json: {...data, warnings: {name: 'US NGA', url: data.warnings.url, ok: false, items: []}}}));
  await blind.route('**/data/listed-ships.json*', r => r.fulfill({json: {...near, crossings: undefined, area: undefined, transfers: undefined, loadings: undefined}}));
  await blind.goto(new URL('#signals', base).href);
  await blind.getByText('Warnings could not be read').waitFor();
  assert.ok(!(await blind.locator('#officialRecords').innerText()).includes('No security warnings'), 'a failed read is not an all-clear');
  assert.match(await blind.locator('.official-ships').innerText(), /Crossings could not be read; oil transfers could not be read/);
  assert.ok(!(await blind.locator('.official-ships').innerText()).includes('No listed ship'), 'nor is one here');
  assert.ok(!(await blind.locator('.official-ships').innerText()).includes('OpenSanctions'), 'credited only when used');
  await blind.close();
  const page = await browser.newPage();
  await page.route(u => u.origin !== base.origin, r => r.abort());
  await page.route('**/data/official-records.json*', r => r.fulfill({status: 404, body: ''}));
  await page.goto(new URL('#signals', base).href);
  await page.waitForSelector('#osRows li');
  assert.ok(await page.locator('#officialRecords').isHidden(), 'nothing is shown until there is data');
  console.log('official records: passed');
  // Nothing changed, one list failed an hour ago: the page must not say that list is clear.
  const quiet = await browser.newPage();
  await quiet.route(u => u.origin !== base.origin, r => r.abort());
  await quiet.route('**/data/official-records.json*', r => r.fulfill({json: {...data, sanctions: {days: 45, groups: [], lists: {SDN: list('OFAC SDN'), 'uk-fcdo': list('UK'), 'eu-oj': list('EU', {ok: false, additionsOnly: true, error: 'timeout'})}}}}));
  await quiet.goto(new URL('#signals', base).href);
  const card = quiet.locator('section[aria-labelledby="officialSanctions"]'); await card.waitFor();
  assert.match(await card.innerText(), /No new regional listings or removals in the last 45 days on: OFAC SDN, UK\.[^]*EU list could not be read at the last check; last read/);
  await quiet.close();
} finally { await browser.close(); }
