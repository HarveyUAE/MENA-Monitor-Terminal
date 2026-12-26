// Three days after the last review the theatre levels stop being shown as today's assessment. Usage: node tests/old_levels_smoke.mjs BASE OUT
import { readFileSync } from 'node:fs';
import { chromium } from 'playwright';
const base = new URL(process.argv[2] || 'http://localhost:8765/');
let failed = 0;
const check = (ok, msg) => { console.log((ok ? 'PASS ' : 'FAIL ') + msg); if (!ok) failed++; };
const desk = JSON.parse(readFileSync(new URL('../data/desk.json', import.meta.url), 'utf8'));
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? {executablePath: process.env.CHROMIUM_PATH} : {});
async function open(hours, width, change = () => {}, alerts = []) {
  const copy = structuredClone(desk), snap = copy.cols.snapshot.find(([id]) => id === 'latest')[1];
  const at = new Date(Date.now() - hours * 3600e3).toISOString();
  snap.levelsAssessedAt = at;
  for (const t of Object.values(snap.theatres)) if (t.assessedAt) t.assessedAt = at;
  change(snap);
  const page = await (await browser.newContext({viewport: {width, height: 900}})).newPage(), errors = [];
  await page.addInitScript(rules => localStorage.setItem('menaUserAlerts', JSON.stringify(rules)), alerts);
  page.on('pageerror', e => errors.push(e.message));
  await page.route(u => u.origin !== base.origin, r => r.abort());
  await page.route(u => u.pathname.endsWith('/data/desk.json'), r => r.fulfill({json: copy}));
  await page.goto(base.href);
  await page.waitForFunction(() => document.querySelectorAll('#tsLights [data-dive]').length > 3);
  await page.waitForTimeout(1500);
  return {page, errors};
}
for (const width of [390, 1440]) {
  let {page, errors} = await open(70, width);
  check(/^[1-5]$/.test((await page.locator('#tsLights [data-dive] b').first().textContent()).trim()), `${width}: at 70 hours a level is still shown`);
  await page.context().close();
  ({page, errors} = await open(73, width));
  const levels = await page.locator('#tsLights [data-dive] b').allTextContents();
  check(levels.length > 3 && levels.every(x => x.trim() === '–'), `${width}: at 73 hours no level is shown`);
  check(await page.locator('#threatChip').isHidden(), `${width}: nothing is called the highest risk`);
  await page.evaluate(() => { location.hash = '#theatres/hormuz'; });
  await page.waitForFunction(() => /Not currently assessed\. Last level [1-5] of 5/.test(document.querySelector('[data-view="theatres"]')?.textContent), null, {timeout: 8000}).catch(() => {});
  check(/Not currently assessed\. Last level [1-5] of 5, [\w ]+, on \d/.test(await page.locator('[data-view="theatres"]').textContent()), `${width}: the theatre page gives the last level and its date`);
  const filters = await page.locator('#theatreFilters').textContent();
  check(/All \(\d+\)/.test(filters) && !/(Level 4–5|Worsening) \(/.test(filters), `${width}: the filters give no count that would read as calm`);
  await page.evaluate(() => { location.hash = '#today'; });
  await page.waitForTimeout(800);
  check(!/Not currently assessed[^]*?AI-drafted/.test((await page.locator('.intel-line').allTextContents()).join('')) && !(await page.locator('.intel-line:has-text("Not currently assessed") + small').count()), `${width}: the note on an ended level is not called AI-drafted`);
  check(!errors.length, `${width}: no script errors ${errors.join(' | ')}`);
  await page.context().close();
}
// One ended theatre: a "more than" rule that is already met stays on, and a "fewer than" rule cannot be judged.
{
  const {page, errors} = await open(1, 1440, snap => {
    const ids = Object.keys(snap.theatres); ids.slice(0, 5).forEach(id => { snap.theatres[id].level = 5; });
    for (const id of ids.slice(5)) snap.theatres[id].level = 2;
    snap.theatres[ids[5]].assessedAt = new Date(Date.now() - 80 * 3600e3).toISOString();
  }, [['Zed more', '>'], ['Zed fewer', '<']].map(([id, op]) => ({id, label: id, metric: 'theatre:count5', op, value: op === '>' ? 3 : 9})));
  await page.evaluate(() => { location.hash = '#alerts'; });
  await page.waitForTimeout(1500);
  const rows = await page.locator('[data-view="alerts"] li:has-text("Zed more"), [data-view="alerts"] tr:has-text("Zed more")').allTextContents();
  const low = await page.locator('[data-view="alerts"] li:has-text("Zed fewer"), [data-view="alerts"] tr:has-text("Zed fewer")').allTextContents();
  check(rows.some(x => /Breached/.test(x)), `a met "more than" rule stays on with one theatre ended ${JSON.stringify(rows.slice(0, 2))}`);
  check(low.length && !low.some(x => /Breached/.test(x)), `a "fewer than" rule is not judged ${JSON.stringify(low.slice(0, 2))}`);
  check(!errors.length, `alerts: no script errors ${errors.join(' | ')}`);
}
await browser.close();
process.exit(failed ? 1 : 0);
