import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.argv[2] || "http://localhost:8765/");
const now = new Date("2026-12-03T09:00:00Z");
const titles = [
  "Morocco signs wheat import agreement with Jordan",
  "Morocco and Jordan sign wheat import agreement",
  "Jordan cabinet approves electricity tariff changes",
  "Morning recap",
  "Türkiye, Syria and Jordan sign Ottoman-era rail deal",
  "Omani officials discuss tariffs in Muscat",
];
const items = titles.map((title, index) => ({
  title, t:new Date(+now-60000-index*1000).toISOString(), url:`https://example.test/report-${index}`,
  source:["BBC News", "Reuters", "The National", "Example", "BBC News", "Reuters"][index], grade:"B2",
  tag:"Markets", theatre:"maghreb", label:"regional",
  summary:"Morocco and Jordan officials agreed on wheat import terms and discussed the impact of tariffs.",
}));
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? {executablePath:process.env.CHROMIUM_PATH} : {});
try {
  for (const width of [1440, 390]) {
    const page = await browser.newPage({viewport:{width,height:850}, ignoreHTTPSErrors:true});
    const errors = [];
    page.on("pageerror", error=>errors.push(error.message));
    await page.clock.setFixedTime(now);
    await page.route(url=>url.origin!==base.origin, route=>route.abort());
    await page.route("**/data/feed.json", route=>route.fulfill({json:{
      items, curatedOnly:true, checkedAt:now.toISOString(), lastSuccessfulCheck:now.toISOString(),
    }}));
    await page.goto(new URL("#wires",base).href);
    await page.locator("#feed .item").filter({hasText:"wheat import agreement"}).locator("[data-rd]").click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("heading",{name:"Other reporting on this story"}).waitFor();
    assert.equal(await dialog.locator(".story-reports li").count(),1);
    assert.equal(await dialog.getByText(titles[2],{exact:true}).count(),0);
    assert.equal(await page.locator("#feed").getByText("Morning recap",{exact:true}).count(),0);
    const fonts = await dialog.evaluate(element=>["#drTitle",".story-meta time",".story-summary",
      ".story-actions .btn",".story-reports button"].map(selector=>getComputedStyle(element.querySelector(selector)).fontFamily));
    assert.equal(new Set(fonts).size,1,fonts.join("\n"));
    await dialog.getByRole("button",{name:"Save",exact:true}).click();
    await dialog.getByRole("button",{name:"Saved",exact:true}).waitFor();
    await dialog.getByRole("link",{name:"Full coverage",exact:true}).click();
    await page.getByRole("heading",{name:"Reporting timeline"}).waitFor();
    assert.equal(await page.locator(".event-list li").count(),2);
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await page.getByRole("link",{name:"Back to News"}).click();
    await page.waitForURL("**/#wires");
    await page.locator("#nctry").selectOption("OM");
    assert.deepEqual(await page.locator("#feed .t").allTextContents(), [
      "Omani officials discuss tariffs in Muscat",
    ]);
    assert.deepEqual(errors,[]);
    console.log(`${width}px: reader, fonts, related reports, save, coverage return, and country attribution passed.`);
    await page.close();
  }
} finally {
  await browser.close();
}
