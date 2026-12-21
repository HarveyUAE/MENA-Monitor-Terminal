// Temporary: screenshots of Today for review, with a map of its sections. Removed before merge.
import { chromium } from 'playwright';
import fs from 'fs';
const BASE = 'http://localhost:8765/', OUT = process.argv[2] + '/';
const browser = await chromium.launch();
for (const [name, vp, mobile] of [['wide', { width: 1920, height: 1080 }, false], ['desktop', { width: 1440, height: 900 }, false], ['mobile', { width: 390, height: 844 }, true]]) {
  const ctx = await browser.newContext({ viewport: vp, isMobile: mobile, hasTouch: mobile });
  await ctx.addInitScript(() => { try { localStorage.setItem('menaSeen.v1', '1'); localStorage.setItem('menaStartView.v1', 'default'); } catch (e) {} });
  const page = await ctx.newPage();
  page.on('pageerror', e => console.log('pageerror', e.message));
  await page.goto(BASE, { waitUntil: 'domcontentloaded' });
  await page.locator('#scMini .scm').first().waitFor({ timeout: 30000 }).catch(() => console.log('no scenarios'));
  await page.waitForTimeout(3500);
  const map = await page.evaluate(() => {
    const view = document.querySelector('.view[data-view="overview"]');
    const out = [];
    const walk = (el, depth) => {
      for (const c of el.children) {
        const r = c.getBoundingClientRect();
        if (!r.height || getComputedStyle(c).display === 'none') continue;
        const h = c.querySelector('h2,h3,.ch,summary');
        out.push({ depth, tag: c.tagName.toLowerCase(), id: c.id, cls: String(c.className).slice(0, 60), y: Math.round(r.top + scrollY), x: Math.round(r.left), w: Math.round(r.width), h: Math.round(r.height), head: h ? h.textContent.trim().replace(/\s+/g, ' ').slice(0, 60) : '' });
        if (depth < 2 && r.height > 300) walk(c, depth + 1);
      }
    };
    walk(view, 0);
    return { pageH: document.documentElement.scrollHeight, out };
  });
  fs.writeFileSync(OUT + `map-${name}.json`, JSON.stringify(map, null, 1));
  const total = map.pageH;
  for (let y = 0, i = 0; y < total && i < 8; y += 2400, i++) {
    await page.screenshot({ path: OUT + `today-${name}-${i}.png`, clip: { x: 0, y, width: vp.width, height: Math.min(2400, total - y) }, fullPage: true });
  }
  await ctx.close();
}
await browser.close();
