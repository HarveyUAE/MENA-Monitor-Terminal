import {chromium} from "playwright";
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";

const base=new URL(process.argv[2]||"http://localhost:8765/");
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try{
  const page=await browser.newPage({viewport:{width:390,height:900}});
  await page.clock.setFixedTime(new Date("2026-12-22T13:30:00Z"));
  await page.route(url=>url.origin!==base.origin,route=>route.abort());
  await page.goto(new URL("#markets/commodities",base).href,{waitUntil:"domcontentloaded"});
  await page.locator("#mkCom [data-commodity-chart=brent]").waitFor();
  await page.locator("#marketEventStudy > summary").click();
  const brent=page.locator("#marketStudyResults tr").filter({hasText:"Brent crude"});
  await brent.waitFor();
  assert.match(await brent.textContent(),/27 Feb 2026/);
  assert.match(await brent.textContent(),/2 Mar 2026/);
  assert.match(await brent.textContent(),/9 Mar 2026/);
  // Instruments with nothing after the event are named once, not drawn as rows of dashes.
  assert.equal(await page.locator("#marketStudyResults td").filter({hasText:/^—$/}).count(),0);
  assert.match(await page.locator("[data-study-missing]").innerText(),/^No comparable reading: TASI/);
  await page.locator("#marketStudyDate").fill("2026-12-22");
  await page.locator("#marketStudyResults tr").filter({hasText:/^TASI/}).getByText("21 Dec 2026").waitFor();
  // Every period stands side by side, against the fixed pre-war date. A phone keeps the move since the war and the month.
  const row=text=>page.locator("#mkCom tr:has(.market-name)").filter({hasText:text}).first();
  assert.match(await row("Brent crude").locator(".mkt-move").innerText(),/[+\u2212]\d+\.\d%/);
  assert.match(await row("Brent crude").locator(".mkt-before").getAttribute("title"),/27 Feb 2026/);
  assert.match(await row("Dutch TTF gas").innerText(),/EUR\/MWh[\s\S]*%/);
  assert.match(await page.locator("#commodityBasis").innerText(),/27 Feb 2026[\s\S]*1M/);
  const shown=()=>page.locator("#mkCom thead th:visible").allInnerTexts();
  assert.deepEqual(await shown(),["Price","Latest","Since the war","1M"]);
  await page.setViewportSize({width:1440,height:900});
  assert.deepEqual(await shown(),["Price","Before the war","Latest","Since the war","1D","1W","1M","YTD","1Y","Latest reading"]);
  await page.setViewportSize({width:390,height:900});
  // Shipping: one row a strait holds its status and its ships; the counts are not repeated below.
  const {through}=JSON.parse(await readFile(new URL("../data/portwatch.json",import.meta.url)));
  await page.clock.setFixedTime(new Date(Date.parse(through)+3*864e5));   // the published count is never from the future
  await page.reload({waitUntil:"domcontentloaded"});
  await page.goto(new URL("#markets/chokepoints",base).href,{waitUntil:"domcontentloaded"});
  await page.locator("#cpLadder .cprow").nth(2).waitFor();
  await page.locator("#marketSub").filter({hasText:/week to \d+ \S+, IMF PortWatch/}).waitFor();
  await page.locator("#chokepointDetails .pw-ports").waitFor({state:"attached"});
  assert.equal(await page.locator('#marketChokepoints table[aria-label="Estimated weekly ship transits"]').count(),0);
}finally{
  await browser.close();
}
