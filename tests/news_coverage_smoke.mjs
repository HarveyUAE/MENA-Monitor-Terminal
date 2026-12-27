// A chart selection opens the corresponding reports, including low-severity stories.
// Time, theatre and topic must survive a round trip through the story reader.
import {chromium} from "playwright";
import assert from "node:assert/strict";
import {routeNewsFixtures, fixtureText, NEWS_FIXTURE_NOW} from "./lib/news_fixtures.mjs";
const base = new URL(process.argv[2]||"http://localhost:8765/");
const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try {
  for (const width of [1440,390,320]) {
    const page = await browser.newPage({viewport:{width,height:900}});
    const errors = [];
    page.on("pageerror",e=>errors.push(e.message));
    await routeNewsFixtures(page,base);
    const feed = JSON.parse(fixtureText("feed.json"));
    const items = [["ar","ارتفاع أسعار النفط في إيران"],["fa","تجارت دریایی در ایران"],["fr","Les négociations en Iran"],["tr","İran'da diplomasi"]]
      .map(([lang,title])=>({lang,title,source:"Publisher "+lang,place:"Iran",t:NEWS_FIXTURE_NOW.toISOString(),url:"https://example.com/"+lang}));
    feed.sources = {...feed.sources,standby:1};
    feed.health = {...feed.health, standby:{name:"Idle backup",standby:true}, blocked:{name:"Test publisher", status:"failed", error:"HTTPError 403",
      fallback:{status:"ok",candidates:5,wire:1,added:0}},
      missing:{name:"Test local desk",status:"invalid-links"},
      supplemental:{name:"Regional publisher",status:"ok",candidates:3,
        recovery:{areas:["Sudan"],triggers:["Test local desk"],wire:2,added:1}}};
    feed.regional = {
      items:[...items, {...items[0],url:"javascript:alert(1)"}, {...items[0],t:"2020-01-01"}, {...items[0],t:"2030-01-01"}],
      health:[...items.map(({lang,source})=>({lang,source,status:"ok",count:1})),{lang:"ar",source:"Example feed",status:"failed"}]
    };
    await page.route("**/data/feed.json", r=>r.fulfill({json:feed}));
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
    await page.click('[data-coverage="languages"]');
    await checkDialog();
    assert.equal(await page.locator(".original-title").count(),4);
    assert.match(await page.innerText("#coverageBody"),/5 checked · 1 failed/);
    await page.selectOption("#coverageLanguage","ar");
    await page.click(".original-health summary");
    assert.match(await page.innerText("#coverageBody"),/Example feed/);
    assert.equal(await page.locator(".original-title").count(),1);
    const arabic = page.locator(".original-title");
    assert.equal(await arabic.getAttribute("href"),items[0].url);
    assert.equal(await arabic.getAttribute("lang"),"ar");
    assert.equal(await arabic.evaluate(el=>getComputedStyle(el).direction),"rtl");
    await checkDialog();
    await page.click('[data-coverage="sources"]');
    await checkDialog();
    await page.fill("#coverageQuery","backup");
    assert.match(await page.innerText("#coverageBody"),/Backup feeds on standby · 1/);
    assert.doesNotMatch(await page.innerText("#coverageBody"),/Idle backup/);
    assert.match(await page.innerText("#coverageBody"),/Google News backup · 5 candidates · 1 on wire, 0 new this check/);
    assert.match(await page.innerText("#coverageBody"),/HTTP 403/);
    await page.fill("#coverageQuery","test local desk");
    const sources = page.locator("#coverageBody tbody tr");
    assert.equal(await sources.count(),2);
    assert.match(await sources.first().innerText(),/No valid links/);
    assert.match(await sources.last().innerText(),/Regional publisher/);
    assert.match(await sources.last().innerText(),/Area backup · Sudan · Triggered by Test local desk · 2 on wire, 1 new this check/);
    assert.match(await page.innerText("#coverageBody"),/do not establish corroboration/);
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
    await page.click("#newsPulse");
    await page.click('[data-coverage="languages"]');
    await page.selectOption("#coverageLanguage","tr");
    await page.click(".original-search");
    assert.match(page.url(),/#wires\/wire\?triage=all&q=Iran$/);
    assert.equal(await page.locator("#newsCoverage").isVisible(),false);
    if (width===1440) {
      const archive = [];
      await page.route("**/wire/search?*",r=>{
        archive.push(new URL(r.request().url()).searchParams.get("q"));
        return r.fulfill({json:{items:[]}});
      });
      feed.coverage.servedStale = true;
      await page.goto(new URL("#wires?q=tanker",base).href);
      await page.reload();
      await page.waitForSelector("#feed .sc,#feed .empty");
      await page.click("#newsPulse");
      await page.click('[data-coverage="languages"]');
      assert.match(await page.innerText("#coverageBody"),/unavailable/);
      assert.equal(await page.locator(".original-title").count(),0);
      await page.click('[data-coverage="sources"]');
      await page.fill("#coverageQuery","backup");
      assert.match(await page.innerText("#coverageBody"),/Wire count unavailable/);
      assert.doesNotMatch(await page.innerText("#coverageBody"),/new this check/);
      await page.keyboard.press("Escape");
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
