// Temporary: screenshots of Today and the brief with the real desk data, for review. Removed before merge.
import { chromium } from 'playwright';
const BASE = 'http://localhost:8765/', OUT = process.argv[2] + '/';
const browser = await chromium.launch();
for (const [name, vp, mobile] of [['desktop', { width: 1440, height: 900 }, false], ['mobile', { width: 390, height: 844 }, true]]) {
  const ctx = await browser.newContext({ viewport: vp, isMobile: mobile, hasTouch: mobile });
  await ctx.addInitScript(() => { try { localStorage.setItem('menaSeen.v1', '1'); localStorage.setItem('menaStartView.v1', 'default'); } catch (e) {} });
  const page = await ctx.newPage();
  page.on('pageerror', e => console.log('pageerror', e.message));
  await page.goto(BASE, { waitUntil: 'domcontentloaded' });
  await page.locator('#todayBrief').waitFor({ state: 'visible', timeout: 30000 }).catch(() => console.log('panel not visible'));
  await page.waitForTimeout(2500);
  await page.screenshot({ path: OUT + `real-today-${name}.jpg`, type: 'jpeg', quality: 70, fullPage: true });
  if (await page.locator('#todayBrief').isVisible()) await page.locator('#todayBrief').screenshot({ path: OUT + `real-panel-${name}.png` });
  await page.goto(BASE + '#brief', { waitUntil: 'domcontentloaded' });
  await page.locator('#bBody .bl').waitFor();
  await page.waitForTimeout(1500);
  await page.screenshot({ path: OUT + `real-brief-${name}.jpg`, type: 'jpeg', quality: 70, fullPage: true });
  console.log(name, JSON.stringify(await page.locator('#bBody h3').allTextContents()));
  await ctx.close();
}
await browser.close();
