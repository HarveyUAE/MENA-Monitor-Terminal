import {openPanel} from './lib/today_panels.mjs';
import { chromium } from "playwright";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const base=new URL(process.argv[2]||"http://localhost:8765/");
const browser=await chromium.launch(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{});
const now=new Date("2026-12-21T11:30:00Z");
const desk=JSON.parse(await readFile(new URL("../data/desk.json",import.meta.url),"utf8"));
const cases=[
  ["hormuz","26+",[["2026-10",24],["2026-11",26]],"26+"],
  ["egp","56+",[["2026-02-27",47.72],["2026-11",56]],"56+"],
  ["warrisk","7.5–10",[["2026-06",3.5],["2026-07",8.75]],"7.5–10 (est. midpoint 8.75)"],
  ["jkm","~27",[["2026-11-27",28.4],["2026-12-04",27]],"~27"],
];
const kpis=desk.cols.snapshot[0][1].kpis;
for(const [id,value,spark] of cases)Object.assign(kpis.find(x=>x.id===id),{value,spark});
Object.assign(kpis.find(x=>x.id==="strikes"),{label:"Ships struck in Hormuz (1–14 Dec)",value:"15",spark:[["2026-11-14",10],["2026-12-14",15]]});
Object.assign(kpis.find(x=>x.id==="gccgdp"),{spark:[]});
Object.assign(kpis.find(x=>x.id==="hormuz"),{delta:"Crude, fuels and LNG, 7-day avg (Vortexa)"});
// Pin the Hormuz tile to the older tanker figure so the check does not move when PortWatch refreshes desk.json.
{const hz=kpis.find(x=>x.id==="hormuz");for(const k of ["asOf","observedAt","date","note","share"])delete hz[k];Object.assign(hz,{label:"Hormuz tanker transits",unit:"/day",source:"Vortexa via Bloomberg"});}
try {
  for(const futures of [false,true]){
    const page=await browser.newPage({viewport:{width:futures?1440:390,height:900}});
    await page.clock.setFixedTime(now);
    await page.route(url=>url.origin!==base.origin,r=>r.abort());
    await page.route("**/data/desk.json*",r=>r.fulfill({json:desk}));
    await page.route("**/data/market-quotes.json*",r=>r.fulfill({json:futures?
      {BZ:{symbol:"BZ=F",price:87.97,change:.19,at:now.getTime()/1000-600}}:{}}));
    await page.route("**/data/commodities.json*",r=>r.fulfill({json:{version:1,series:[
      {id:"brent",title:"Brent",unit:"USD/bbl",sourceLabel:"Yahoo Finance",observations:[["2026-02-27",71.32],["2026-12-15",83.33]]},
      {id:"japan-lng",title:"Japan LNG imports",unit:"USD/MMBtu",frequency:"Monthly",observations:[
        ["2026-01-01",11.25],["2026-10-01",16.2],["2026-11-01",16.66]]}
    ]}}));
    await page.goto(base.href);
    await openPanel(page,"indicators");
    const spot=page.locator("#tsBrent [data-kpi=brent]");
    await spot.filter({hasText:/83\.33/}).waitFor();
    const front=page.locator("#tsBrent a");
    if(futures){
      assert.equal(await front.getAttribute("href"),"https://finance.yahoo.com/quote/BZ%3DF/");
      assert.match(await front.innerText(),/Brent futures[\s\S]*87\.97/);
      assert.equal(await front.getAttribute("data-kpi"),null);
    } else assert.equal(await front.count(),0);
    assert.match(await spot.innerText(),/15 Dec/);
    await spot.click();
    await page.locator("#marketChartBody svg").waitFor();
    assert.equal(await page.locator("#drTitle").textContent(),"Brent");
    assert.match(await page.locator("#marketChartBody").textContent(),/83\.33/);
    await page.click("#drX");
    if(!futures){await page.close();continue}
    await page.locator("#regionalTape [data-kpi=jkm]").filter({hasText:"Asian LNG (JKM)"}).waitFor();
    assert.match(await page.locator("#regionalTape [data-kpi=hormuz]").textContent(),/Nov 2026 · 7-day avg/);
    assert.doesNotMatch(await page.locator("#regionalTape [data-kpi=egp]").textContent(),/monthly/i);
    assert.equal(await page.evaluate(()=>marketLabel({id:"hormuz",label:"Hormuz transits",source:"IMF PortWatch"})),"Hormuz transits, all ships");
    await page.goto(new URL("#markets",base).href);
    await page.locator(".market-snapshots-summary").click();
    assert.match(await page.locator("#tape [data-kpi=strikes]").textContent(),/Ships struck[\s\S]*1–14 Dec/);
    assert.equal(await page.locator("#tape [data-kpi=gccgdp]").count(),0);
    // The war-risk premium was last entered for July: over 30 days old, so it is not shown.
    assert.equal(await page.locator("#tape [data-kpi=warrisk]").count(),0);
    for(const [id,,spark,expected] of cases.filter(([id])=>id!=="warrisk")){
      await page.locator(`#tape [data-kpi=${id}]`).click();
      const svg=page.locator("#marketChartBody svg");
      await svg.waitFor();
      assert.ok((await svg.textContent()).includes(expected));
      assert.ok(await page.locator("#marketChartScale").isDisabled());
      await svg.press("End");
      assert.ok((await page.locator(".mc-live").textContent()).includes(expected));
      const day=spark.at(-1)[0];
      if(day.length===7)assert.doesNotMatch(await page.locator("#marketChartBasis").innerText(),/1 (Nov|Jul) 2026/);
      await page.selectOption("#marketChartView","table");
      assert.equal(await page.locator(".market-chart-table tbody tr:first-child td:last-child").textContent(),expected);
      const [download]=await Promise.all([page.waitForEvent("download"),page.click("#marketChartCsv")]);
      const csv=await readFile(await download.path(),"utf8");
      assert.ok(csv.includes(`"${expected}"`)&&csv.includes(`"${day}"`));
      await page.click("#drX");
    }
    await page.goto(new URL("#markets/chart/japan-lng",base).href);
    await page.locator("#marketChartBody svg").waitFor();
    assert.match(await page.locator("#marketChartBody").textContent(),/Nov 2026 · ~16.66/);
    assert.ok(await page.locator("#marketChartScale").isDisabled());
    await page.close();
  }
  console.log("Passed futures and spot routing, quoted bounds, estimates, dates and exports");
} finally { await browser.close() }
