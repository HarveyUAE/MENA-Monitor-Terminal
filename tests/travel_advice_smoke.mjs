// Official travel advice on the country card and in the full profile. Usage: node tests/travel_advice_smoke.mjs [baseUrl]
import {createRequire} from 'node:module';
const require = createRequire(import.meta.url);
let chromium; try { ({chromium} = require('playwright')); } catch { ({chromium} = require('/opt/node-tools/node_modules/playwright/index.js')); }
const base = new URL(process.argv[2] || 'http://localhost:8765/');
let failed = 0;
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) failed++; };
const day = n => new Date(Date.now() - n * 864e5).toISOString();
const row = (us, uk, checked = day(0)) => ({
  us: {date: '2026-12-21', url: 'https://travel.state.gov/x.html', checkedAt: checked, ...us},
  uk: {date: '2026-11-18', url: 'https://www.gov.uk/foreign-travel-advice/x', checkedAt: checked, ...uk}});
const data = {version: 1, checkedAt: day(0), countries: {
  AE: {...row({level: 3, was: 2}, {status: []}),
    ca: {state: 1, regional: true, date: '2026-12-01', url: 'https://travel.gc.ca/destinations/x', checkedAt: day(15)},
    de: {advice: [1, 0], date: '2026-11-13', url: 'https://www.auswaertiges-amt.de/x', checkedAt: day(0)},
    alerts: {checkedAt: day(0), items: [{kind: 'Security alert', date: day(2).slice(0, 10), url: 'https://ae.usembassy.gov/x/', text: 'Exercise vigilance <b>now</b>.'},
      {kind: 'Security alert', date: day(40).slice(0, 10), url: 'https://ae.usembassy.gov/old/', text: 'Too old'}, {kind: 'Bad', date: day(1).slice(0, 10), url: 'javascript:1', text: 'Unsafe'}]},
    health: {checkedAt: day(0), items: [{level: 2, title: 'Global Polio', date: '2026-12-01', url: 'https://wwwnc.cdc.gov/x'}]}},
  IR: {...row({level: 4}, {status: ['avoid_all_travel_to_whole_country']}, day(6)), alerts: {checkedAt: day(6), items: []},
    de: {advice: [0, 0], date: '2026-11-13', url: 'https://www.auswaertiges-amt.de/x', checkedAt: day(0)}},
  LB: row({level: 4, url: 'javascript:alert(1)'}, {status: ['avoid_all_but_essential_travel_to_whole_country', 'avoid_all_travel_to_parts']}),
  LY: row({level: 4}, {status: ['avoid_all_travel_to_whole_country', 'avoid_all_but_essential_travel_to_parts']}),
  EG: row({level: 9}, {status: ['avoid_all_travel_to_parts', 'avoid_all_but_essential_travel_to_parts']})}};
const browser = await chromium.launch();
async function open(body, hash = '#scorecards') {
  const page = await browser.newPage({viewport: {width: 390, height: 844}});
  const seen = {asked: 0, errors: []};
  page.on('pageerror', e => seen.errors.push(e.message));
  await page.route(u => u.origin !== base.origin, r => r.abort());
  await page.route('**/data/travel-advice.json*', r => { seen.asked++; return body ? r.fulfill({json: body}) : r.fulfill({status: 404, body: ''}); });
  await page.goto(base.href + hash);
  return {page, seen};
}
const pick = async (page, id) => {
  await page.locator(`#heat button[data-c="${id}"]`).evaluate(el => el.closest('tr').querySelectorAll('td')[2].click());
  await page.waitForSelector(`#prof [data-travel-advice="${id}"]`, {state: 'attached'});
  await page.waitForTimeout(100);
  await page.locator('#prof [data-advice]').evaluate(el => { el.open = true; });
  return page.locator('#prof [data-travel-advice]').innerText();
};
let {page, seen} = await open(data);
await page.waitForSelector('#heat button[data-c]');
const uae = await pick(page, 'AE');
check(/US Level 3 of 4: reconsider travel \(raised from Level 2\)/.test(uae) && /21 Dec/.test(uae), 'US level, its date and what it was before');
check(/UK has no warning against travel, but gives safety advice/.test(uae), 'no UK warning is stated as that, not as safe');
check(/Not part of the risk score/.test(uae), 'says it is not part of the score');
const fatf = async id => { await pick(page, id); return page.locator('#prof [data-fatf]').innerText(); };
check(/on neither of its lists · as of 30 Oct/.test(await fatf('AE')), 'a country on neither FATF list says so, with the date');
check(/subject to a call for action, with countermeasures/.test(await fatf('IR')) && /call-for-action/.test(await page.locator('#prof [data-fatf] a').getAttribute('href')), 'FATF call for action, linked to its statement');
check(/under increased monitoring since 13 Feb/.test(await fatf('KW')) && /increased monitoring · as of/.test(await fatf('LB')), 'FATF increased monitoring, with a start only where it was checked');
await pick(page, 'AE');
{
  const broken = await open(data); await broken.page.unroute('**/data/fatf.json*').catch(() => {});
  await broken.page.route('**/data/fatf.json*', r => r.fulfill({json: {version: 1, plenary: '2026-10-30', nextPlenary: '2027-02', sources: {}, countries: {AE: {list: 'neither'}, KW: {list: 'monitoring'}}}}));
  await broken.page.reload(); await broken.page.waitForSelector('#heat button[data-c]'); await pick(broken.page, 'IR');
  check(/status not available here/.test(await broken.page.locator('#prof [data-fatf]').innerText()), 'an incomplete FATF file never reads as "on neither list"');
  await pick(broken.page, 'AE');
  check(/on neither of its lists/.test(await broken.page.locator('#prof [data-fatf]').innerText()), 'a country looked up and on neither list still says so');
  await broken.page.close();
}
check(/Canada exercise a high degree of caution, with stronger advice for some areas/.test(uae) && /last checked/.test(uae), 'Canada, and that its file is old');
check(/Germany advises against non-essential travel \(page in German\)/.test(uae), 'Germany by its words, not only its formal warnings');
check(/Security alert Exercise vigilance <b>now<\/b>\./.test(uae) && !/Too old|Unsafe/.test(uae), 'a recent embassy alert as plain text; old and unsafe ones left out');
check(/Level 2 of 4 Global Polio/.test(uae), 'the health notice');
const iran = await pick(page, 'IR');
check(/advises against all travel/.test(iran) && /last checked/.test(iran), 'an answer not checked for days says so');
const lebanon = await pick(page, 'LB');
check(!/US/.test(lebanon) && /all but essential travel, and all travel to some areas/.test(lebanon), 'an unsafe link is dropped; a mixed UK warning is complete');
check(/against all travel, with some places where it is all but essential/.test(await pick(page, 'LY')), 'a warning for the whole country with exceptions says so');
const egypt = await pick(page, 'EG');
check(!/Level/.test(egypt) && /all travel to some areas, and all but essential travel to others/.test(egypt), 'an unknown level is not shown');
await page.locator('#adviceCard > summary').click();
await page.waitForSelector('#adviceTable tbody tr');
const table = await page.locator('#adviceTable').innerText();
check(await page.locator('#adviceTable tbody tr').count() === 5 && /High caution \+/.test(table) && /Security alert, /.test(table), 'the table compares every country');
const cells = await page.locator('#adviceTable tr:has(a[href="#country/IR"]) td').allInnerTexts();
check(/Level 4 \d+ \w+/.test(cells[0]) && cells[3] === 'See its page' && cells[4] === '—', `old, unread and unclear answers say so (${cells.join(' | ')})`);
check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'the table scrolls inside itself');
await page.locator('#profOpen').click();
check(await page.waitForSelector('#drawer .travel-advice li').then(() => true, () => false), 'the full profile shows it too');
const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
check(wide <= 0, 'nothing overflows on a phone');
check(!seen.errors.length && seen.asked === 1, `one request, no script errors (${seen.asked}) ${seen.errors.join(' | ')}`);
await page.close();
({page, seen} = await open(null));
await page.waitForSelector('#heat button[data-c]');
check(await pick(page, 'AE') === '' && !seen.errors.length, 'without the file the card is unchanged');
await page.close();
// One failed request is tried again at the next country, and a status this page does not know is not "no warning".
({page, seen} = await open(null));
await page.waitForSelector('#heat button[data-c]');
await pick(page, 'SA');
await page.route('**/data/travel-advice.json*', r => r.fulfill({json: {...data, countries: {...data.countries, KW: row({level: 3}, {status: ['avoid_everything_new']})}}}));
await pick(page, 'QA');
await page.waitForTimeout(200);
check(/Level 3/.test(await pick(page, 'AE')), 'a failed request is tried again');
const kuwait = await pick(page, 'KW');
check(/US/.test(kuwait) && !/UK/.test(kuwait), 'an unknown UK status is left out');
await page.close();
({page, seen} = await open(data, ''));
await page.waitForSelector('#gnChanges li > a');
await page.waitForTimeout(800);
check(!seen.asked, 'Today does not ask for it');
await browser.close();
process.exit(failed ? 1 : 0);
