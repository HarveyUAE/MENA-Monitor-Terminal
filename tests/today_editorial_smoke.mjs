import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {chromium} from "playwright";

const base = new URL(process.argv[2] || "http://localhost:8765/");
const fixture = name => JSON.parse(readFileSync(new URL("../data/" + name + ".json",import.meta.url)));
const feed = fixture("feed");
const now = new Date().toISOString();
const match = "Testwatchword freight update " + "with a source update ".repeat(11) + "in context";
const desk = fixture("desk");
const assessmentDate = new Date(Date.now()-3*864e5).toISOString().slice(0,10);
desk.cols.briefs = [[assessmentDate,{date:assessmentDate,bottomLine:"Prior desk assessment",
  implications:{policy:["A dated policy assessment."]}}]];
feed.items.unshift({...feed.items[0],title:match,t:now,publishedAt:now,url:"https://example.com/freight-update"});
const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try {
  for (const width of [1440,390]) {
    const page = await browser.newPage({viewport:{width,height:900}});
    const errors = [];
    page.on("pageerror",error => errors.push(error.message));
    await page.route(url => url.origin !== base.origin,route => route.abort());
    await page.route("**/data/feed.json*",route => route.fulfill({json:feed}));
    await page.route("**/data/desk.json*",route => route.fulfill({json:desk}));
    await page.route("**/data/ai-brief.json*",route => route.fulfill({json:{}}));
    await page.goto(new URL("#overview",base).href);
    const brief = page.locator("#todayEditorial");
    await brief.getByRole("heading",{name:"60-second briefing"}).waitFor();
    const order = await page.locator("#todayFirst, .pulse-grid, #todayEditorial, #todayStrip").evaluateAll(
      panels => panels.map(panel => panel.id || "markets-and-scenarios")
    );
    assert.deepEqual(order, ["todayFirst", "markets-and-scenarios", "todayEditorial", "todayStrip"]);
    await page.locator("#jumpBrief").click();
    assert.ok(await brief.evaluate(el => el === document.activeElement && el.getBoundingClientRect().top < innerHeight));
    assert.deepEqual(await brief.locator(".today-editorial-grid h3").allTextContents(),
      ["What changed","Desk assessment","Watch next"]);
    const assessment = brief.getByRole("link",{name:"A dated policy assessment."});
    await assessment.waitFor();
    assert.equal(await assessment.getAttribute("href"),"#brief/"+assessmentDate);
    await brief.locator(`time[datetime="${assessmentDate}"]`).waitFor();
    await page.evaluate(() => window.MenaWatchlist.add("keywords","Testwatchword"));
    await brief.getByRole("link",{name:match,exact:true}).waitFor({timeout:12000});
    await page.evaluate(() => window.MenaWatchlist.remove("keywords","Testwatchword"));
    await brief.getByRole("link",{name:match}).waitFor({state:"hidden"});
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    assert.deepEqual(errors,[]);
    await page.close();
  }
  console.log("Today editorial briefing passed at desktop and mobile widths");
} finally {
  await browser.close();
}
