// Loads the site at its public address and counts data downloads: opening the page must not fetch any file twice.
// Usage: node tests/single_download_smoke.mjs   (files are served from the repository, no server or network needed)
// Exit code = number of failed checks.
import {chromium} from 'playwright';
import fs from 'node:fs';
import path from 'node:path';

const ROOT = process.env.SERVE_ROOT || process.env.ROOT || process.cwd();
const SITE = 'https://harveyuae.github.io/MENA-Monitor-Terminal/';
const MAIN = 'https://raw.githubusercontent.com/HarveyUAE/MENA-Monitor-Terminal/main/data/';
const TYPES = {'.html':'text/html', '.js':'text/javascript', '.css':'text/css', '.json':'application/json', '.svg':'image/svg+xml'};
const fails = [];
const check = (ok, message) => { console.log((ok ? 'PASS ' : 'FAIL ') + message); if (!ok) fails.push(message); };
const feed = JSON.parse(fs.readFileSync(path.join(ROOT, 'data/feed.json'), 'utf8'));
/* The day's wire moved to `ms`, reports and all, so an old checkout still shows headlines. */
const collected = Date.parse(feed.checkedAt), text = JSON.stringify(feed);
const dated = ms => {
  const doc = JSON.parse(text.replace(/"(20\d\d-\d\d-\d\dT[\d:.]+(?:Z|[+-]\d\d:\d\d))"/g, (_, at) => `"${new Date(Date.parse(at) + ms - collected).toISOString()}"`));
  const at = new Date(ms).toISOString();
  return {...doc, checkedAt:at, lastSuccessfulCheck:at, updated:at};
};

const browser = await chromium.launch({...(process.env.CHROMIUM_PATH ? {executablePath:process.env.CHROMIUM_PATH} : {})});
/* Published copy `age` minutes old; main holds one `mainAge` minutes old. Returns the files sent and the wire state shown. */
async function open(age, mainAge, stampStatus = 200) {
  const now = Date.now(), sent = {}, main = [];
  const context = await browser.newContext({viewport:{width:1280, height:800}, serviceWorkers:'block'});
  const page = await context.newPage();
  await context.route('**/*', route => {
    const url = route.request().url().split(/[?#]/)[0];
    if (url.startsWith(MAIN)) {
      const name = url.slice(MAIN.length);
      main.push(name);
      const doc = dated(now - mainAge * 60e3);
      if (name === 'feed-stamp.json' && stampStatus !== 200) return route.fulfill({status:stampStatus, body:''});
      return route.fulfill({json:name === 'feed.json' ? doc : {checkedAt:doc.checkedAt, lastSuccessfulCheck:doc.lastSuccessfulCheck},
        headers:{'access-control-allow-origin':'*'}});
    }
    if (!url.startsWith(SITE)) return route.abort();
    const name = decodeURIComponent(url.slice(SITE.length)) || 'index.html', file = path.join(ROOT, name);
    if (!file.startsWith(ROOT + path.sep) || !fs.existsSync(file)) return route.fulfill({status:404, body:''});
    const headers = route.request().headers(), etag = `"${name}"`;
    if (headers['if-none-match'] === etag) return route.fulfill({status:304, headers:{etag}});
    if (name.startsWith('data/')) sent[name] = (sent[name] || 0) + 1;
    const body = name === 'data/feed.json' ? JSON.stringify(dated(now - age * 60e3)) : fs.readFileSync(file);
    return route.fulfill({body, contentType:TYPES[path.extname(file)] || 'application/octet-stream', headers:{etag, 'cache-control':'max-age=600'}});
  });
  await page.goto(SITE);
  await page.waitForFunction(() => document.querySelector('#gnChanges li > a'), null, {timeout:15000});
  await page.waitForTimeout(3000);
  const shown = await page.locator('[data-wire-state]').first().textContent();
  await context.close();
  return {sent, main, shown};
}

const [aging, fresh, lagging, blind, unstamped] = await Promise.all(
  [open(14, 14), open(2, 2), open(40, 1), open(40, 1, 404), open(14, 14, 404)]);
const twice = Object.entries(aging.sent).filter(([, count]) => count > 1).map(([name]) => name);
check(Object.keys(aging.sent).length > 10 && !twice.length, `no data file is sent twice on opening${twice.length ? ': ' + twice.join(', ') : ''}`);
check(aging.main.includes('feed-stamp.json'), 'an aging wire is compared with the small stamp on main');
check(!aging.main.includes('feed.json'), 'the wire is not downloaded again when main holds the same copy');
check(!fresh.main.length, 'a fresh wire asks main for nothing');
check(lagging.main.filter(name => name === 'feed.json').length === 1, 'a published wire behind main is downloaded once');
const recent = /^Updated (?:just now|[12]\s?m)/;
check(recent.test(lagging.shown), `the page then shows the newer wire (${lagging.shown})`);
check(blind.main.includes('feed.json') && recent.test(blind.shown), `an overdue wire is replaced even when the stamp cannot be read (${blind.shown})`);
check(!unstamped.main.includes('feed.json') && /1[4-6]\s?m/.test(unstamped.shown), `an ordinary wire is not, when the stamp cannot be read (${unstamped.shown})`);
await browser.close();
console.log(fails.length ? `${fails.length} failed` : 'All checks passed');
process.exit(fails.length);
