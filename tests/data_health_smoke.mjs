import assert from "node:assert/strict";
import {chromium} from "playwright";
import {readFileSync} from "node:fs";

const base = new URL(process.argv[2] || "http://localhost:8765/");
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
  await page.route("**/data/situation.json*", route => route.fulfill({json:situation}));
  await page.goto(new URL("#situation/sanctions/7d",base).href);
  await page.locator("#sitSanctionsWarning").filter({hasText:"OFAC"}).waitFor();
  await page.goto(new URL("#overview",base).href);
  const warning = page.locator("#todaySanctionsWarning");
  await warning.waitFor();
  assert.match(await warning.getAttribute("title"), /OFAC/);
  await warning.click();
  const center = page.locator("#dataHealthCenter");
  await center.locator("summary").filter({hasText:/\d+\/\d+ usable/}).waitFor();
  await center.locator("summary").filter({hasText:"official source checks"}).click();
  const ofac = center.getByRole("row",{name:/OFAC/});
  await ofac.waitFor();
  assert.match(await ofac.innerText(), /Previous data retained.*Checked .*Last success/s);
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  assert.deepEqual(errors,[]);
  console.log("Data health and sanctions warnings passed at mobile width");
} finally {
  await browser.close();
}
