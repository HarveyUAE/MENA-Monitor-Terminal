import {chromium} from "playwright";
import assert from "node:assert/strict";

const base=new URL(process.argv[2]||"http://localhost:8765/");
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try{
  const page=await browser.newPage({viewport:{width:390,height:900}});
  await page.clock.setFixedTime(new Date("2026-12-22T13:30:00Z"));
  await page.route(url=>url.origin!==base.origin,route=>route.abort());
  await page.goto(new URL("#markets",base).href,{waitUntil:"domcontentloaded"});
  await page.locator("#marketEventStudy .pf-btn").click(); // starts closed on a phone (phone-folds.js)
  const brent=page.locator("#marketStudyResults tr").filter({hasText:"Brent crude"});
  await brent.waitFor();
  assert.match(await brent.textContent(),/27 Feb 2026/);
  assert.match(await brent.textContent(),/2 Mar 2026/);
  assert.match(await brent.textContent(),/9 Mar 2026/);
  // Instruments with nothing after the event are named once, not drawn as rows of dashes.
  assert.equal(await page.locator("#marketStudyResults td").filter({hasText:/^—$/}).count(),0);
  assert.match(await page.locator("[data-study-missing]").innerText(),/^No reading in the week after this date: TASI/);
  // A dated reading still compares with the fixed pre-war date; a rolling change from it stays blank.
  assert.match(await page.locator("#commodityRows tr").filter({hasText:"Brent crude"}).locator("td").last().innerText(),/%[\s\S]*vs 27 Feb 2026/);
  await page.locator("#marketStudyDate").fill("2026-12-22");
  await page.locator("#marketStudyResults tr").filter({hasText:/^TASI/}).getByText("21 Dec 2026").waitFor();
  await page.locator("#commodityPeriod").selectOption("7");
  assert.equal(await page.locator("#marketCommodities thead th").last().textContent(),"1W change");
  const spot=page.locator("#commodityRows tr").filter({hasText:"Brent crude"});
  const eia=page.locator("#commodityRows tr").filter({hasText:"Dutch TTF gas"});
  await eia.waitFor();assert.match(await spot.locator("td").last().innerText(),/%/);
  await page.locator("#commodityPeriod").selectOption("30");
  const gas=page.locator("#commodityRows tr").filter({hasText:/TTF/});
  assert.match(await gas.innerText(),/EUR\/MWh[\s\S]*Dec 2026[\s\S]*%[\s\S]*vs \d+ Nov 2026/);
  await page.locator("#indexPeriod").selectOption("1");
  assert.equal(await page.locator("#mkIdx thead th").last().textContent(),"1D return");
  await page.goto(new URL("#markets/chokepoints",base).href,{waitUntil:"domcontentloaded"});
  const portwatch=page.locator("#chokepointDetails [data-portwatch]");
  await portwatch.getByText("All tracked vessel transits / week").waitFor();
  assert.match(await portwatch.textContent(),/7 Dec 2026 – 13 Dec 2026/);
}finally{
  await browser.close();
}
