import {openMenu} from './lib/today_panels.mjs';
import { chromium } from "playwright";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";

const base = new URL(process.argv[2] || "http://localhost:8765/");
const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
const original = JSON.parse(readFileSync(new URL("../data/desk.json",import.meta.url)));
// The page clock is pinned below, so pin the wire's fetch times too: a stamp more than an hour after the pinned
// clock reads as "Date unavailable", and the committed wire moves forward every 15 minutes.
const wireAt = "2026-12-20T16:50:00Z";
const pinWire = name => {
  const doc = JSON.parse(readFileSync(new URL(`../data/${name}`,import.meta.url)));
  for (const key of ["updated","checkedAt","lastSuccessfulCheck"]) if (key in doc) doc[key] = wireAt;
  return doc;
};
const wire = {"feed.json": pinWire("feed.json"), "news.json": pinWire("news.json")};
try {
  for (const width of [1440,390]) {
    const page = await browser.newPage({viewport:{width,height:920}});
    const errors=[];
    page.on("pageerror", e=>errors.push(e.message));
    page.setDefaultTimeout(15000);
    const doc=structuredClone(original);
    const set=doc.cols.scenarios.find(([id])=>id==="iran")[1];
    const bad=width===390;
    const views=doc.cols.context.find(([id])=>id==="theatres")[1].theatres;
    // Theatre context older than 30 days is hidden, so the fixture is dated a few days back.
    const recent=new Date(Date.now()-3*864e5).toUTCString().slice(5,16); // "19 Dec 2026"
    for(const id of ["sudan","libya","iran","redsea"]){
      views[id]={...views[id],asOf:recent,assessedAt:undefined,disagree:[
        {who:"Local report",stance:"neutral",view:"Local evidence",supports:"base"},
        {who:"Other report",stance:"neutral",view:"Another account",supports:"unknown-case"}
      ]};
    }
    const red=doc.cols.scenarios.find(([id])=>id==="redsea")[1];
    red.method="Cases are conditional on the Iran set's current base case.";
    doc.cols.scorecards[0][1].asOf="27 Nov 2026";
    if(bad){
      set.cases[0].prob=120;
      delete set.asOf;
      delete doc.cols.scorecards[0][1].asOf;
    }
    doc.cols.snapshot[0][1].updated="2026-12-20T16:00:00Z";
    doc.cols.snapshot[0][1].levelsAssessedAt="2026-12-19T11:40:00Z";
    await page.clock.setFixedTime(new Date("2026-12-20T17:00:00Z"));
    await page.route(url=>url.origin!==base.origin,r=>r.abort());
    await page.route("**/data/desk.json*",r=>r.fulfill({json:doc}));
    for (const [name,json] of Object.entries(wire)) await page.route(`**/data/${name}*`,r=>r.fulfill({json}));
    await page.goto(new URL("#overview",base).href,{waitUntil:"domcontentloaded"});
    await page.locator('#riskClock[data-state="dated"]').waitFor();
    assert.match(await page.locator("#riskClock").innerText(),/19 Dec 2026 11:40 UTC/);
    for(const stamp of [null,"2026-02-31","31 Nov 2026","2027-01-03"]){
      assert.equal(await page.evaluate(v=>MenaProv.stale("scores",v),stamp),"unknown");
    }
    assert.equal(await page.evaluate(()=>MenaProv.stale("scores","14 Dec 2026")),"aging");
    assert.equal(await page.evaluate(()=>MenaEnglish.sportsFeature("Iran girl hailed over Tehran pitch invasion to hug player")),true);
    if(!bad){
      await openMenu(page,"mapMenu");
      await page.locator("#columnMode").press("Space");
      assert.equal(await page.locator("#columnMode").getAttribute("aria-pressed"),"true");
      await page.locator("#columnMode").press("Enter");
    }
    await page.locator("#riskClock").press("Enter");
    await page.locator("#dataUpdateRows").waitFor();
    assert.match(await page.locator("#dataUpdateRows").innerText(),/Last successful fetch/i);
    await page.goto(new URL("#scenarios?set=iran",base).href);
    await page.locator("#scCases .case").first().waitFor();
    assert.match(await page.locator("#scMethod").innerText(),bad?/unavailable/i:/automated judgments/i);
    const pct=await page.locator("#scCases .pp-pct").allTextContents();
    assert.equal(pct.reduce((a,x)=>a+parseFloat(x),0),bad?0:100);
    const trigger=page.locator(".case-triggers summary").first();
    // Wait for the live wire and the phone layout before simulating a second redraw.
    await page.waitForFunction(()=>window.MenaEvents?.ready() && document.querySelector("#scCases .case[data-pf]"));
    await trigger.scrollIntoViewIfNeeded();
    const focus = await trigger.evaluate(el=>{
      el.focus();
      const before=el===document.activeElement;
      renderScenarios();
      return {before,after:document.activeElement===document.querySelector(".case-triggers summary")};
    });
    assert.deepEqual(focus,{before:true,after:true});
    await trigger.press("Enter");
    assert.match(await page.locator(".case-triggers").first().innerText(),/More likely[\s\S]*Less likely/i);
    await page.locator("#scBasis summary").first().press("Space");
    assert.ok(await page.locator("#scKac li").count());
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    await page.locator("#scPick [data-scs=redsea]").click();
    assert.equal(new URL(page.url()).hash,"#scenarios?set=redsea");
    assert.match(await page.locator("#scQ").innerText(),/Assumes the Iran base case/);
    await page.locator("#scPick [data-scs=iran]").click();
    assert.equal(new URL(page.url()).hash,"#scenarios?set=iran");
    await page.goto(new URL("#overview",base).href);
    for(const id of ["sudan","libya","iran","redsea"]){
      await page.selectOption("#divePick",id);
      await page.locator('#diveDetail [data-dive-tab="disagree"]').click();
      await page.locator("#ddPanel-disagree").waitFor({state:"visible"});
    }
    await page.goto(new URL("#theatres",base).href);
    await page.locator("#thGrid").waitFor({state:"visible"});
    await page.goto(new URL("#scorecards",base).href);
    await page.locator("#scoreDate").waitFor();
    assert.match(await page.locator("#scoreDate").innerText(),bad?/unavailable/i:/Out of date/i);
    assert.deepEqual(errors,[]);
    console.log("Passed",width);
    await page.close();
  }
} finally {await browser.close()}
