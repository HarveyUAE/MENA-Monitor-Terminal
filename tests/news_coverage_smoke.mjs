// A chart selection opens the corresponding reports, including low-severity stories.
// Time, theatre and topic must survive a round trip through the story reader.
import {chromium} from "playwright";
import assert from "node:assert/strict";
import {routeNewsFixtures} from "./lib/news_fixtures.mjs";
const base = new URL(process.argv[2]||"http://localhost:8765/");
const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try {
  for (const width of [1440,390,320]) {
    const page = await browser.newPage({viewport:{width,height:900}});
    const errors = [];
    page.on("pageerror",e=>errors.push(e.message));
    await routeNewsFixtures(page,base);
    await page.goto(new URL("#wires",base).href);
    await page.waitForSelector("#feed .sc");
    await page.click("#newsPulse");
    await page.addScriptTag({path:new URL("../vendor/axe-core/axe.min.js",import.meta.url).pathname});
    async function checkDialog() {
      assert.ok(await page.locator("#newsCoverage").evaluate(el=>el.open && el.scrollWidth <= el.clientWidth+1));
      const violations = await page.evaluate(async()=> (await window.axe.run(document.querySelector("#newsCoverage"),
        {resultTypes:["violations"]})).violations.filter(v=>["critical","serious"].includes(v.impact))
        .map(v=>[v.id, v.nodes[0].target, v.nodes[0].failureSummary]));
      assert.deepEqual(violations,[]);
    }
    await checkDialog();
    await page.click('[data-coverage="sources"]');
    await checkDialog();
    await page.fill("#coverageQuery","absent publisher 101");
    assert.match(await page.innerText("#coverageBody"),/No matching/);
    await page.keyboard.press("Escape");
    assert.equal(await page.evaluate(()=>document.activeElement.id),"newsPulse");
    await page.click("#newsPulse");
    await page.selectOption("#coverageWindow","72");
    const cell=page.locator('#coverageBody td a[href*="topic="]').first();
    const n=await cell.innerText();
    await cell.click();
    await page.waitForSelector('#feed[data-news-mode="live"] .sc');
    const url=page.url();
    assert.match(url,/theatre=.+topic=.+hours=72&start=/);
    assert.ok((await page.innerText("#newsCount")).includes("from "+n+" report"));
    await page.locator("#feed .sc-title").first().click();
    await page.waitForSelector("#storyReader .rd");
    await page.keyboard.press("Escape");
    await page.waitForURL(url);
    await page.click("#newsPulse");
    const bar = page.locator('.cov-bars a:not([aria-label*="· 0 reports"])').first();
    const count=await bar.textContent();
    await bar.click();
    assert.match(page.url(),/hours=(6|12)&start=/);
    assert.ok((await page.innerText("#newsCount")).includes("from "+count+" report"));
    if (width===1440) {
      const archive = [];
      await page.route("**/wire/search?*",r=>{
        archive.push(new URL(r.request().url()).searchParams.get("q"));
        return r.fulfill({json:{items:[]}});
      });
      await page.goto(new URL("#wires?q=tanker",base).href);
      await page.reload();
      await page.waitForSelector("#feed .sc,#feed .empty");
      assert.deepEqual(archive,[]);
      await page.click("#newsArchive");
      await page.locator("#archiveStatus").filter({hasText:"0 matching"}).waitFor();
      assert.deepEqual(archive,["tanker"]);
      await page.click("#cmdClose");
    }
    assert.deepEqual(errors,[]);
    console.log("Coverage explorer passed at",width);
    await page.close();
  }
} finally {await browser.close()}
