import assert from "node:assert/strict";
import {chromium} from "playwright";
import {readFileSync} from "node:fs";

const base = new URL(process.argv[2] || "http://localhost:8765/");
const feed = JSON.parse(readFileSync(new URL("../data/feed.json", import.meta.url)));
const situation = JSON.parse(readFileSync(new URL("../data/situation.json", import.meta.url)));
situation.curatedOnly = true;
situation.checkedAt = new Date().toISOString();
situation.sources.ofac.status = "retained";
const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try {
  const page = await browser.newPage({viewport:{width:390,height:850}});
  page.setDefaultTimeout(12000);
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.route(url => url.origin !== base.origin, route => route.abort());
  await page.route("**/data/feed.json*", route => route.fulfill({json:feed}));
  await page.route("**/data/situation.json*", route => route.fulfill({json:situation}));
  await page.goto(new URL("#situation/sanctions/7d",base).href);
  await page.locator("#sitSanctionsWarning").filter({hasText:"OFAC"}).waitFor();
  await page.goto(new URL("#overview",base).href);
  await page.locator("#gulfNow").waitFor();
  assert.equal(await page.locator(".today-head").getByText(/Sanctions coverage|Sanctions feed/).count(),0);
  await page.goto(new URL("#method/freshness",base).href);
  const center = page.locator("#dataHealthCenter");
  const news = center.locator("summary").filter({hasText:"usable at the last check"});
  await news.waitFor();
  const {attempted, reachable, usable} = feed.sources, configured = feed.sources.configured - (feed.sources.standby || 0);   // a feed on standby is not asked
  assert.match(await news.innerText(), new RegExp(`${usable} of ${configured} usable at the last check`));
  const meter = news.locator("meter");
  assert.equal(await meter.getAttribute("max"), String(configured));
  assert.equal(await meter.getAttribute("value"), String(usable));
  assert.equal(await meter.getAttribute("aria-hidden"), "true");
  await news.focus();
  await page.keyboard.press("Enter");
  const coverage = center.getByRole("region",{name:"News coverage"});
  assert.match(await coverage.getByRole("row",{name:/Reachable feeds/}).innerText(), new RegExp(`${reachable} of ${attempted} attempted feeds`));
  await news.press("Enter");
  const checks = center.locator("summary").filter({hasText:"Timeline and official sources"});
  const sources = Object.values(situation.sources);
  assert.ok((await checks.innerText()).includes(`${sources.filter(s=>s.status==="ok").length} of ${sources.length} read at the last check`));
  await checks.click();
  const ofac = center.getByRole("row",{name:/OFAC/});
  await ofac.waitFor();
  assert.match(await ofac.innerText(), /Previous data retained.*Checked .*Last success/s);
  assert.match(await center.locator("summary").filter({hasText:"Notes on the timeline"}).innerText(),
    new RegExp(`of ${situation.events.length} events have a note written from their current reports`));
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  assert.deepEqual(errors,[]);
  console.log("Data health and sanctions warnings passed at mobile width");
} finally {
  await browser.close();
}
