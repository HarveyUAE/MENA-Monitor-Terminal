// Run against the local static server with CHROMIUM_PATH set when needed.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {chromium} from "playwright";

const base=new URL(process.argv[2]||"http://localhost:8765/");
const feed=JSON.parse(readFileSync(new URL("../data/feed.json",import.meta.url)));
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
    await page.waitForSelector("#tsLights button");
    assert.equal(await page.locator(".intel-card:visible").count(),2);
    for(const [key,label] of [["hormuz","Iran & Strait of Hormuz"],["redsea","Red Sea & Yemen"]]){
      await page.click(`[data-corridor="${key}"] header > a`);
      await page.waitForSelector('#profileNews details');
      assert.equal(await page.textContent("#drTitle"),label);
      assert.equal(await page.getAttribute("#profileCopy","data-copylink"),"theatres/"+key+"/news/region");
      assert.equal(await page.locator("#groupStatus .badge").count(),key==="hormuz"?2:1);
      await page.click("#analysisSwitch");
      assert.equal(await page.isVisible("#profileAnalysis"),true);
      await page.click("#drX");
      await page.goto(base.href+"#overview");
    }
    const compact=await page.evaluate(()=>document.body.scrollHeight);
    for(const key of ["brief","indicators","regional","all","theatres"]){
      await page.click('[data-panel="'+key+'"]');
      for(const panel of ["#intelBoard","#todayRisk","#todayNext","#todayWatchlist"])assert(await page.isVisible(panel),panel);
      const groups=await page.locator("[data-panel-group]:visible").evaluateAll(nodes=>[...new Set(nodes.map(n=>n.dataset.panelGroup))]);
      assert.deepEqual(groups,key==="all"?["theatres","brief","indicators","regional"]:[key]);
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      if(key==="all")assert(await page.evaluate(()=>document.body.scrollHeight)>compact);
    }
    await page.locator('#todayFirst a[aria-label="Strait of Hormuz context"]:visible').first().click();
    await page.waitForURL("**/#theatres/hormuz");
    await page.click("#profileLead");
    await page.waitForSelector("#profileNews details");
    const dates=await page.locator("#profileNews time").evaluateAll(nodes=>nodes.map(n=>Date.parse(n.dateTime)));
    assert.deepEqual(dates,[...dates].sort((a,b)=>b-a));
    await page.locator("#profileNews summary").first().click();
    await page.evaluate(()=>document.dispatchEvent(new Event("mena:feed-updated")));
    await page.click("#profileNews details[open] a[href^='#event/']");
    await page.waitForSelector(".rd-links a[href='#theatres/hormuz/news']");
    await page.goBack();
    await page.waitForSelector("#profileNews:visible");
    await page.click(".profile-tools a");
    await page.click("#newsActive a[href='#theatres/hormuz/news']");
    await page.click('[data-profile="analysis"]');
    await page.waitForSelector("#profileLead");
    await page.click("#drX");
    assert.equal(new URL(page.url()).hash,"#theatres");
    await page.click('#thGrid [data-th="hormuz"] a[href="#theatres/hormuz/news"]');
    await page.waitForSelector('#profileNews:visible');
    await page.click("#drX");
    const ids=await page.locator("#divePick option").evaluateAll(options=>options.map(o=>o.value));
    assert.equal(ids.length,11);
    for(const id of ids){
      await page.goto(base.href+"#theatres/"+id+"/news");
      await page.waitForSelector('#profileNews[data-theatre="'+id+'"] .profile-tools');
      assert.equal(await page.getAttribute(".profile-tools a","href"),"#wires?theatre="+id);
      assert(await page.locator("#profileAssessment").textContent());
      await page.click("#drX");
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
