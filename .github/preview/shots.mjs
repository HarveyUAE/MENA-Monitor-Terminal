// Temporary: screenshots of Today and a story reader for review. Removed before merge.
import { chromium } from 'playwright';
const BASE = 'http://localhost:8765/', OUT = process.argv[2] + '/';
const browser = await chromium.launch();
for (const [name, vp, mobile] of [['desktop', { width: 1440, height: 900 }, false], ['mobile', { width: 390, height: 844 }, true]]) {
  const ctx = await browser.newContext({ viewport: vp, isMobile: mobile, hasTouch: mobile });
  await ctx.addInitScript(() => { try { localStorage.setItem('menaSeen.v1', '1'); localStorage.setItem('menaStartView.v1', 'default'); } catch (e) {} });
  const page = await ctx.newPage();
  page.on('pageerror', e => console.log('pageerror', e.message));
  await page.goto(BASE, { waitUntil: 'domcontentloaded' });
  await page.locator('#scMini .scm').first().waitFor({ timeout: 30000 }).catch(() => console.log('no scenarios'));
  await page.waitForTimeout(3000);
  await page.screenshot({ path: OUT + `today-${name}.jpg`, type: 'jpeg', quality: 70, fullPage: true });
  const lower = page.locator('#todayBrief');
  await lower.scrollIntoViewIfNeeded();
  const box = await page.evaluate(() => { const a = document.getElementById('todayBrief').getBoundingClientRect(), b = document.querySelector('.today-pair').getBoundingClientRect(); return { y: a.top + scrollY, h: b.bottom - a.top }; });
  await page.screenshot({ path: OUT + `today-lower-${name}.png`, clip: { x: 0, y: box.y, width: vp.width, height: Math.min(box.h, 3000) }, fullPage: true });
  const lead = page.locator('#g60List h3 a').first();
  await lead.click();
  await page.locator('.rd').first().waitFor().catch(() => {});
  await page.waitForTimeout(1500);
  await page.screenshot({ path: OUT + `story-${name}.png` });
  console.log(name, 'basis:', JSON.stringify(await page.locator('.report-basis').allTextContents()));
  await ctx.close();
}
await browser.close();
