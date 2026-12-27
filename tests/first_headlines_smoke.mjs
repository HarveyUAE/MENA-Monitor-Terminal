// The first headlines on Today come from data/top.json while the full wire is still downloading, and the full wire then
// takes over without dropping or reordering them. Usage: node tests/first_headlines_smoke.mjs [baseUrl]
import {openRest} from './lib/today_panels.mjs';
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
import {modules, topStories, topTexts} from '../scripts/top_stories.mjs';
const require = createRequire(import.meta.url);
let chromium; try { ({chromium} = require('playwright')); } catch { ({chromium} = require('/opt/node-tools/node_modules/playwright/index.js')); }
const base = new URL(process.argv[2] || 'http://localhost:8765/');
let failed = 0;
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) failed++; };
// The data files are dated: the page clock is set 15 minutes after the feed was checked.
const feed = JSON.parse(readFileSync(new URL('../data/feed.json', import.meta.url), 'utf8'));
const now = Date.parse(feed.lastSuccessfulCheck) + 15 * 60e3;
const read = name => JSON.parse(readFileSync(new URL('../data/' + name, import.meta.url), 'utf8'));
const top = {...topStories(feed, modules(), now), ...topTexts(read('desk.json'), null, read('taxonomy.json')), brief: {date: new Date(now + 4 * 36e5).toISOString().slice(0, 10), title: 'A <b>briefing</b> title', text: 'An <i>opening</i>.'}};
const browser = await chromium.launch();

async function open(body, {hash = '', hold = true, late = 0} = {}) {
  const page = await browser.newPage({viewport: {width: 390, height: 844}});
  const seen = {errors: [], asked: false};
  let release; const held = new Promise(resolve => { release = resolve; });
  page.on('pageerror', e => seen.errors.push(e.message));
  await page.clock.install({time: now});
  await page.route(u => u.origin !== base.origin, r => r.abort());
  await page.route('**/data/top.json*', async r => { seen.asked = true; await new Promise(done => setTimeout(done, late)); return body ? r.fulfill({json: body}) : r.fulfill({status: 404, body: ''}); });
  await page.route('**/data/feed.json*', async r => { if (hold) await held; await r.continue(); });
  await page.goto(base.href + hash, {waitUntil: 'commit'});
  return {page, seen, release};
}
const titles = page => page.locator('#g60List .g60-t').allTextContents();
const expected = top.rows.map(row => row.title);

let {page, seen, release} = await open(top);
const early = await page.waitForSelector('#g60List .is-early', {timeout: 10000}).then(() => titles(page), () => []);
check(early.length > 0 && early.join('|') === expected.join('|'), `${early.length} headlines show before the full wire has arrived`);
await page.waitForFunction(() => window.MenaEvents && document.readyState === 'complete');
await page.waitForTimeout(800);
check((await titles(page)).join('|') === expected.join('|'), 'they stay while the rest of the page starts');
const href = await page.locator('#g60List .g60-t').first().getAttribute('href');
check(href === top.rows[0].href && href.startsWith('#event/'), 'each opens inside the site');
check((await page.locator('#leadTitle').textContent()) === 'A <b>briefing</b> title' && (await page.locator('#leadText').textContent()) === 'An <i>opening</i>.', 'the lead shows the title and opening at once, as text');
check((await page.locator('#todayEditorial .is-early .minute-line').textContent()) === 'A <b>briefing</b> title', "the briefing's title shows with them, as text");
check((await page.locator('#intelBoard .intel-line').allTextContents()).join('|') === top.corridors.map(row => row.line).join('|') && top.corridors.length > 0, 'and so do the lines on the featured theatres');
const third = await page.locator('#g60List .g60-t').nth(2).evaluate(el => { el.focus(); return el.textContent; });
release();
await page.waitForFunction(() => !document.querySelector('#g60List .is-early') && document.querySelector('#g60List .g60-dev'), null, {timeout: 20000});
check((await titles(page)).join('|') === expected.join('|'), 'the full wire replaces them with the same stories in the same order');
check(await page.evaluate(() => document.activeElement?.closest('#g60List li')?.querySelector('.g60-t')?.textContent) === third, 'keyboard focus stays on the same story');
check(await page.waitForFunction(() => !document.querySelector('#todayEditorial .is-early, #intelBoard .is-early') && document.querySelector('#intelBoard .intel-facts'), null, {timeout: 15000}).then(() => true, () => false), 'the full briefing and theatre cards take their places');
check(!seen.errors.length, 'no script errors' + (seen.errors.length ? ': ' + seen.errors.join(' | ') : ''));
await page.close();

// The desk file is held back, so that the early blocks can be focused before the full ones replace them.
for (const [what, selector, same] of [['the briefing', '#todayEditorial summary', () => document.activeElement.matches('#todayEditorial summary')],
  ['a theatre', '#intelBoard h3 a', () => document.activeElement.matches('#intelBoard h3 a')]]) {
  page = await browser.newPage({viewport: {width: 1280, height: 900}});
  let sendDesk; const desk = new Promise(resolve => { sendDesk = resolve; });
  await page.clock.install({time: now});
  await page.route(u => u.origin !== base.origin, r => r.abort());
  await page.route('**/data/top.json*', r => r.fulfill({json: top}));
  await page.route('**/data/desk.json*', async r => { await desk; await r.continue(); });
  await page.goto(base.href, {waitUntil: 'commit'});
  await page.waitForFunction(() => window.MenaTodayHub && document.readyState === 'complete');
  await page.waitForTimeout(800);
  await openRest(page);
  await page.locator(selector).first().focus();
  sendDesk();
  await page.waitForFunction(() => !document.querySelector('#todayEditorial .is-early, #intelBoard .is-early') && document.querySelector('#intelBoard .intel-facts'), null, {timeout: 15000});
  check(await page.evaluate(same), `keyboard focus stays on ${what} when the full one arrives`);
  await page.close();
}

({page, seen, release} = await open(top, {late: 2000}));
check(await page.waitForSelector('#g60List .is-early', {timeout: 8000}).then(() => true, () => false), 'headlines that arrive after the page has started still show');
await page.close();

const hostile = {...top, brief: {...top.brief, title: {}}, corridors: [null, {id: 'x'}], rows: [
  {...top.rows[0], title: '<img src=x onerror=window.hit=1>'}, {...top.rows[0], title: 'Off site', href: 'https://example.org/'},
  {...top.rows[0], title: 'Script', href: 'javascript:window.hit=1'}, {...top.rows[0], title: 'Old', last: new Date(now - 40 * 36e5).toISOString()}]};
({page, seen, release} = await open(hostile));
await page.waitForSelector('#g60List .is-early');
check((await titles(page)).join('|') === hostile.rows[0].title && !await page.locator('#g60List img').count(), 'markup is shown as text; outside links and old stories are left out');
check(!await page.locator('#todayEditorial .is-early, #intelBoard .is-early').count(), 'malformed briefing and theatre rows are left out');
await page.close();

({page, seen, release} = await open({...top, brief: {...top.brief, date: new Date(now + 4 * 36e5 - 864e5).toISOString().slice(0, 10)}}));
await page.waitForSelector('#intelBoard .is-early', {state: 'attached'});
check(!await page.locator('#todayEditorial .is-early').count() && /briefing/.test(await page.locator('#leadTitle').textContent())
  && /^Yesterday's brief/.test(await page.locator('#leadBy').textContent()) && /yesterday/.test(await page.locator('#leadLink').textContent()), "yesterday's briefing leads only when it says it is yesterday's");
await page.close();

for (const [name, body] of [['a copy more than two hours old', {...top, lastSuccessfulCheck: new Date(now - 3 * 36e5).toISOString()}], ['a missing file', null]]) {
  ({page, seen, release} = await open(body));
  await page.waitForFunction(() => window.MenaEvents && document.readyState === 'complete');
  await page.waitForTimeout(500);
  check(!await page.locator('#g60List .is-early').count(), `${name} is not shown`);
  release();
  check(await page.waitForSelector('#g60List .g60-dev', {timeout: 20000}).then(() => true, () => false), 'and the full wire still fills the list');
  await page.close();
}
// The wire cannot be read: the early headlines stay, and without them Today says so rather than "nothing happened".
for (const [body, name] of [[{...top, lastSuccessfulCheck: new Date().toISOString(), rows: top.rows.map(row => ({...row, last: new Date(Date.now() - 36e5).toISOString()}))},
  'the early headlines stay when the full wire fails'], [null, 'a failed wire is not reported as a quiet day']]) {
  page = await browser.newPage({viewport: {width: 1280, height: 900}});
  await page.route(u => u.origin !== base.origin, r => r.abort());
  await page.route('**/data/top.json*', r => body ? r.fulfill({json: body}) : r.fulfill({status: 404, body: ''}));
  await page.route('**/data/feed.json*', r => r.fulfill({status: 503, body: ''}));
  await page.goto(base.href, {waitUntil: 'commit'});
  await page.waitForFunction(() => window.MenaEvents?.ready(), null, {timeout: 20000});
  await page.waitForTimeout(2500);
  const text = await page.locator('#g60List').innerText();
  check(body ? (await titles(page)).join('|') === expected.join('|') : /unavailable/.test(text) && !/No material/.test(text), name);
  if (body) {
    check(await page.getByText(/^The full wire is unavailable right now\. These headlines were checked \d/).isVisible() && await page.evaluate(() => {
      const note = document.querySelector('.g60-note').getBoundingClientRect();
      return document.elementFromPoint(note.left + 5, note.top + note.height / 2)?.closest('.g60-note') != null;
    }), 'and a note in plain sight says the full wire is unavailable');
    await page.locator('#g60List .g60-t').first().focus();
    let covered = 0;
    for (let i = 0; i < 7; i++) {
      await page.keyboard.press('Tab');
      covered += await page.evaluate(() => {
        const link = document.activeElement.closest('#g60List') && document.activeElement.getBoundingClientRect();
        return link && link.bottom > document.querySelector('.g60-note').getBoundingClientRect().top + 1 ? 1 : 0;
      });
    }
    check(!covered, 'and it does not cover a headline reached with the keyboard');
    const later = async hours => {
      await page.evaluate(ms => { window.__now = window.__now || Date.now; Date.now = () => window.__now() + ms; document.dispatchEvent(new Event('mena:events-updated')); }, hours * 36e5);
      await page.waitForTimeout(1200);
    };
    await later(1);
    check(await page.locator('#g60List time').first().innerText() === '2h', 'their ages keep counting');
    await later(3);
    const old = await page.locator('#g60List').innerText();
    check(!await page.locator('#g60List .is-early').count() && /unavailable/.test(old) && !/No material/.test(old), 'and they go once their own check is over two hours old');
  }
  await page.close();
}
({page, seen} = await open(top, {hash: '#markets', hold: false}));
await page.waitForFunction(() => window.MenaEvents && document.readyState === 'complete');
check(await page.evaluate(() => window.menaTop === undefined), 'a direct visit to another page does not ask for it before its own content');
await browser.close();
process.exit(failed ? 1 : 0);
