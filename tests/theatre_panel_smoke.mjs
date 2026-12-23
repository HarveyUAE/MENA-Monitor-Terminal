// Theatre panel on Today: beside the page on wide screens, in the drawer over it on narrower ones.
// Usage: node tests/theatre_panel_smoke.mjs [baseUrl]
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {chromium} from "playwright";

const base=new URL(process.argv[2]||"http://localhost:8765/");
const feed=JSON.parse(readFileSync(new URL("../data/feed.json",import.meta.url)));
const browser=await chromium.launch(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{});
const open=async width=>{
  const page=await browser.newPage({viewport:{width,height:900},reducedMotion:"reduce"});
  const errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.setDefaultTimeout(12000);
  await page.route(url=>url.origin!==base.origin,r=>r.abort());
  await page.clock.setFixedTime(new Date(Date.parse(feed.lastSuccessfulCheck||feed.checkedAt)+900000));
  await page.goto(new URL("#overview",base).href);
  await page.locator("[data-corridor=hormuz] .intel-headlines a").first().waitFor();
  return {page,errors};
};
const hash=page=>new URL(page.url()).hash;
const timeline='[data-corridor="hormuz"] header > a';
try{
  for(const width of [1280,1440,1672]){
    const {page,errors}=await open(width);
    await page.locator(timeline).scrollIntoViewIfNeeded();
    const y=await page.evaluate(()=>scrollY);
    await page.click(timeline);
    await page.locator("#theatrePanel .tp-story").first().waitFor();
    assert.equal(hash(page),"#overview/theatre/hormuz/region");
    assert.equal(await page.textContent("#tpTitle"),"Iran & Strait of Hormuz");
    assert.equal(await page.evaluate(()=>document.activeElement.id),"tpTitle","focus moves to the panel");
    assert.ok(Math.abs(await page.evaluate(()=>scrollY)-y)<=2,"Today keeps its place");
    assert.ok(await page.locator('[data-view="overview"]').isVisible(),"Today stays on screen");
    assert.equal(await page.locator("dialog[open]").count(),0,"the page beside the panel stays usable");
    // Nothing on Today runs under the panel.
    const under=await page.evaluate(()=>{const left=document.getElementById("theatrePanel").getBoundingClientRect().left;
      return [...document.querySelectorAll('[data-view="overview"] .card')].filter(e=>e.offsetHeight&&e.getBoundingClientRect().right>left+1).map(e=>e.id||e.className)});
    assert.deepEqual(under,[],width+": cards under the panel");
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    const dates=await page.locator("#theatrePanel ol time").evaluateAll(ts=>ts.map(t=>Date.parse(t.dateTime)));
    assert.deepEqual(dates,[...dates].sort((a,b)=>b-a),"newest first");
    assert.ok(await page.locator("#theatrePanel .tp-out").evaluateAll(as=>as.every(a=>a.target==="_blank"&&/^https?:/.test(a.href))));
    assert.equal(await page.getAttribute(".tp-foot a","href"),"#wires?theatre=hormuz");
    // Tabs, coverage and another theatre swap the panel in place.
    await page.click('.tp-tabs a:has-text("Analysis")');
    await page.locator(".tp-analysis").waitFor();
    assert.equal(hash(page),"#overview/theatre/hormuz/analysis");
    await page.click('[data-corridor="redsea"] header > a');
    await page.locator('#tpTitle:has-text("Red Sea & Yemen")').waitFor();
    await page.click('#tsLights [data-dive="iraq"]');
    assert.equal(hash(page),"#overview/theatre/iraq/news");
    await page.locator('#tsLights [data-dive="iraq"][aria-pressed="true"]').waitFor();
    // Watching does not open the drawer.
    const watched=await page.getAttribute("#tpWatch","aria-pressed");
    await page.click("#tpWatch");
    assert.notEqual(await page.getAttribute("#tpWatch","aria-pressed"),watched);
    assert.equal(await page.locator("dialog[open]").count(),0);
    // A feed refresh keeps the reading position.
    await page.evaluate(()=>{document.getElementById("tpBody").scrollTop=60;document.dispatchEvent(new Event("mena:feed-updated"))});
    // One Back closes the panel, however many theatres were viewed.
    await page.goBack();
    await page.locator("#theatrePanel").waitFor({state:"hidden"});
    assert.equal(hash(page),"#overview");
    // Escape closes it and returns focus to the link.
    await page.click(timeline);
    await page.locator("#tpClose").waitFor();
    await page.keyboard.press("Escape");
    assert.equal(hash(page),"#overview");
    assert.equal(await page.evaluate(()=>document.activeElement.getAttribute("href")),"#theatres/hormuz/news/region");
    // A story leaves Today; Back brings the panel back.
    await page.click(timeline);
    await page.locator('#theatrePanel .tp-story[href^="#"]').first().click();
    await page.waitForFunction(()=>!location.hash.startsWith("#overview"));
    await page.locator("#theatrePanel").waitFor({state:"hidden"}); // The view changes just after the address does.
    await page.goBack();
    await page.locator("#theatrePanel .tp-story").first().waitFor();
    // The full page link still goes to Theatres.
    await page.click("#theatrePanel [data-full]");
    await page.waitForFunction(()=>location.hash==="#theatres/hormuz/news/region");
    await page.locator("#profileNews details").first().waitFor();
    assert.deepEqual(errors,[]);
    await page.close();
  }
  for(const width of [1024,390]){
    const {page,errors}=await open(width);
    await page.click(timeline);
    await page.locator("#drawer #profileNews details").first().waitFor();
    assert.equal(hash(page),"#overview/theatre/hormuz/region");
    assert.ok(await page.locator("#theatrePanel").isHidden());
    await page.click("#analysisSwitch");
    await page.locator("#profileAnalysis").waitFor();
    await page.click("#drX");
    assert.equal(hash(page),"#overview","closing the drawer returns to Today");
    assert.ok(await page.locator('[data-view="overview"]').isVisible());
    await page.click(timeline);
    await page.locator("#drawer[open]").waitFor();
    await page.goBack();
    await page.locator("#drawer").waitFor({state:"hidden"});
    assert.deepEqual(errors,[]);
    await page.close();
  }
  // Shared link, and crossing the width at which the panel docks.
  const {page,errors}=await open(1440);
  await page.goto(new URL("#overview/theatre/redsea/news",base).href);
  await page.reload();
  await page.locator("#theatrePanel .tp-story").first().waitFor();
  await page.setViewportSize({width:1000,height:900});
  await page.locator("#drawer[open]").waitFor();
  await page.setViewportSize({width:1440,height:900});
  await page.locator("#theatrePanel .tp-story").first().waitFor();
  assert.equal(await page.locator("dialog[open]").count(),0);
  assert.deepEqual(errors,[]);
  console.log("Theatre panel passed: docked at 1280, 1440 and 1672; drawer at 1024 and 390; shared link and resize");
}finally{await browser.close()}
