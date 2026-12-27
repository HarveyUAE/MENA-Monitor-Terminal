// Run against the local static server with CHROMIUM_PATH set when needed.
import {openRest} from "./lib/today_panels.mjs";
import {openPanel} from './lib/today_panels.mjs';
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {chromium} from "playwright";

const base=new URL(process.argv[2]||"http://localhost:8765/");
const feed=JSON.parse(readFileSync(new URL("../data/feed.json",import.meta.url)));
// Where a story is filed: its event takes the theatre most of its reports share, so a story listed under Hormuz
// for one report can be filed elsewhere.
const filedUnder=href=>{
  const url=decodeURIComponent(href.replace("#event/wire/","")),report=feed.items.find(x=>x.url===url);
  assert(report,"the opened story is in the feed: "+href);
  return feed.events.find(e=>e.key===report.eventKey)?.theatre||report.theatre;
};
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try {
  for(const width of [1440,390]){
    const page=await browser.newPage({viewport:{width,height:900},reducedMotion:"reduce"});
    const errors=[];
    page.on("pageerror",e=>errors.push(e.message));
    page.setDefaultTimeout(12000);
    page.setDefaultNavigationTimeout(30000);
    await page.route(url=>url.origin!==base.origin,r=>r.abort());
    await page.clock.setFixedTime(new Date(Date.parse(feed.lastSuccessfulCheck||feed.checkedAt)+900000));
    await page.goto(base.href);
    await openRest(page);
    await page.waitForSelector("#tsLights button");
    assert.equal(await page.locator(".intel-card:visible").count(),2);
    for(const [key,label] of [["hormuz","Iran & Strait of Hormuz"],["redsea","Red Sea & Yemen"]]){
      assert.equal(await page.getAttribute(`[data-corridor="${key}"] h3 a`,"href"),"#theatres/"+key+"/news/region");
      await page.goto(base.href+"#theatres/"+key+"/news/region"); // Opening it from Today: theatre_panel_smoke.mjs
      await page.waitForSelector("#theatrePanel .tp-story");
      assert.equal(await page.textContent("#tpTitle"),label);
      assert.equal(await page.getAttribute("#tpCopy","data-copylink"),"theatres/"+key+"/news/region");
      assert.equal(await page.locator(".tp-levels .badge").count(),key==="hormuz"?2:1);
      if(key==="redsea")assert.equal(await page.locator('.tp-more a[href="#wires?country=YE"]').count(),1);
      await page.click('.tp-tabs a:has-text("Analysis")');
      assert.equal(await page.isVisible(".tp-analysis"),true);
      await page.click("#tpClose");
      await page.goto(base.href+"#overview");
    }
    // Every lower panel opens from one of the four tabs.
    for(const [tab,panels] of Object.entries({brief:["#todayImpl"],indicators:["#todayChokeFreight","#todayBreakevens","#watchBroadcastCard","#todayRisk","#todayNext","#todayWatchlist",".pulse-impact"],regional:[".today-briefing"],theatres:["#intelBoard","#todayStrip"]})){
      await openPanel(page,tab);
      for(const panel of panels)assert(await page.locator(panel).first().isVisible(),tab+" "+panel);
    }
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    const compact=await page.evaluate(()=>document.body.scrollHeight);
    await page.locator('.today-map a[aria-label^="Strait of Hormuz context"]:visible').first().waitFor();
    await page.goto(base.href+"#theatres/hormuz");
    await page.waitForSelector(".tp-analysis");
    await page.click('.tp-tabs a:has-text("News timeline")');
    await page.click('.tp-scope a:has-text("Hormuz")');
    assert.equal(new URL(page.url()).hash,"#theatres/hormuz/news");
    const dates=await page.locator("#theatrePanel ol time").evaluateAll(nodes=>nodes.map(n=>Date.parse(n.dateTime)));
    assert(dates.length);
    assert.deepEqual(dates,[...dates].sort((a,b)=>b-a));
    await page.evaluate(()=>document.dispatchEvent(new Event("mena:feed-updated")));
    const story=page.locator("#theatrePanel .tp-story[href^='#event/']").first(),filed=filedUnder(await story.getAttribute("href"));
    await story.click();
    await page.waitForSelector(`.rd-links a[href='#theatres/${filed}/news']`);
    // Beside the page the story opens as a side card; under the sheet it opens its own page.
    if(width>=1280)await page.click("#storyReaderClose");
    else await page.goBack();
    await page.waitForSelector("#theatrePanel .tp-story");
    await page.click(".tp-foot a");
    await page.click("#newsActive a[href='#theatres/hormuz/news']");
    await page.click('.tp-tabs a:has-text("Analysis")');
    await page.waitForSelector(".tp-analysis");
    assert.equal(new URL(page.url()).hash,"#theatres/hormuz");
    await page.click("#tpClose");
    assert.equal(new URL(page.url()).hash,"#theatres");
    // From the table: a link, then a row; focus returns to what opened it.
    await page.click('#thGrid [data-th="hormuz"] a[href="#theatres/hormuz/news"]');
    await page.waitForSelector("#theatrePanel .tp-story");
    await page.click("#tpClose");
    assert.equal(await page.evaluate(()=>document.activeElement.getAttribute("href")),"#theatres/hormuz/news");
    await page.locator('#thGrid [data-th="iran"] .theatre-name').click();
    await page.waitForSelector(".tp-analysis");
    assert.equal(new URL(page.url()).hash,"#theatres/iran");
    assert.equal(await page.locator("#theatrePanel [data-full]").count(),0);
    await page.goBack();
    await page.waitForSelector("#theatrePanel",{state:"hidden"});
    assert.equal(new URL(page.url()).hash,"#theatres");
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    const ids=await page.locator("#divePick option").evaluateAll(options=>options.map(o=>o.value));
    assert.equal(ids.length,11);
    for(const id of ids){
      await page.goto(base.href+"#theatres/"+id+"/news");
      await page.waitForSelector("#theatrePanel .tp-list-head");
      assert.equal(await page.getAttribute(".tp-foot a","href"),"#wires?theatre="+id);
      await page.click('.tp-tabs a:has-text("Analysis")');
      assert(await page.locator(".tp-analysis").textContent());
      await page.click("#tpClose");
    }
    for(const [route,target] of [["live-tv","#watchBroadcastCard"],["next","#todayNext"]]){
      await page.goto(base.href+"#overview/"+route);
      await page.waitForSelector(target);
    }
    assert.deepEqual(errors,[]);
    console.log(width,"passed",dates.length,"stories",compact,"px");
    await page.close();
  }
} finally { await browser.close(); }
