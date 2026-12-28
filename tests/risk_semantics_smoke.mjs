import {chromium} from "playwright";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";

const base=new URL(process.argv[2]||"http://localhost:8765/");
const desk=JSON.parse(readFileSync(new URL("../data/desk.json",import.meta.url)));
const scores=desk.cols.scorecards[0][1],snapshot=desk.cols.snapshot[0][1];
const fixtures={
  SA:[[3,8,5,2,5,3],"4.4",3], OM:[[3,4,4,3,3,4],"3.6",2],
  IL:[[7,8,5,4,4,4],"5.6",3], TR:[[5,4,6,7,6,6],"5.6",3],
  SY:[[7,7,8,7,7,8],"7.4",4], LY:[[7,7,6,7,6,6],"6.6",4]
};
scores.weights={political:.2,security:.2,macro:.15,fx:.15,energy:.1,credit:.2};
scores.dims=Object.keys(scores.weights);
for(const [id,[values]] of Object.entries(fixtures)){
  const country=scores.countries.find(c=>c.id===id);
  scores.dims.forEach((key,i)=>country[key]=values[i]);
}
scores.asOf="2026-12-20T17:32:27Z";
scores.history=[{d:"2026-11-27",o:{SA:4.2,OM:3.6}},{d:"2026-12-20",o:{SA:4.35,OM:3.55}}];
for(const id of ["redsea","hormuz"])snapshot.theatres[id].level=5;
Object.assign(snapshot.theatres.gulf,{level:5,prev:4,trend:"flat",changedAt:new Date(Date.now()-3600000).toISOString()});

const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:["--disable-webgl"]});
try{
  for(const width of [1440,320]){
    const page=await browser.newPage({viewport:{width,height:900}});
    const errors=[];
    page.on("pageerror",e=>errors.push(e.message));
    page.setDefaultTimeout(12000);
    await page.route(url=>url.origin!==base.origin,r=>r.abort());
    await page.route("**/data/desk.json*",r=>r.fulfill({json:desk}));
    await page.goto(new URL("#map",base).href);
    await page.waitForSelector('#mapFallback a[href="#country/SA"] title',{state:"attached"});
    await page.waitForSelector("#rankMini [data-c=SA]",{state:"attached"});
    // The country scores are one layer of the full map.
    await page.waitForSelector("#mapPresetSel option[value=risk]",{state:"attached"});
    await page.evaluate(()=>{const el=document.getElementById("mapPresetSel");el.value="risk";el.dispatchEvent(new Event("change",{bubbles:true}))});
    await page.locator('#mapFallback a[href="#country/SA"] title',{hasText:"/10"}).waitFor({state:"attached"});
    for(const [id,[,value,band]] of Object.entries(fixtures)){
      const path=page.locator(`#mapFallback a[href="#country/${id}"] path`).first();
      assert.equal((await path.locator("title").textContent()).includes(value+"/10"),true,id);
      assert.match(await path.getAttribute("class"),new RegExp("risk-"+(band-1)));
      assert.equal(await page.locator(`#rankMini [data-c="${id}"] b`).textContent(),value);
    }
    // The risk table is drawn when its page opens.
    await page.evaluate(()=>{location.hash="#scorecards"});
    for(const [id,[,value]] of Object.entries(fixtures))
      assert.equal(await page.locator(`#heat tr:has([data-c="${id}"]) .ov`).textContent(),value);
    await page.evaluate(()=>{location.hash="#overview"});
    assert.equal(await page.locator("#rankMini [data-c=SA] .rk-d").textContent(),"+0.2");
    await page.waitForFunction(()=>window.MenaEvents?.ready());
    await page.evaluate(()=>{
      const now=new Date().toISOString();
      const events=["redsea","hormuz"].map(theatre=>({
        first:now,last:now,key:theatre,eventId:"x-"+theatre,theatre,severity:4,
        title:theatre==="redsea"?"Jazan port attacked":"Tanker damaged in Strait of Hormuz"
      }));
      MenaEvents.today=limit=>MenaEvents.todayRows({events},limit);
      MenaGulfNow.render();
    });
    for(const id of ["redsea","hormuz"])
      assert.match(await page.locator(`#gnChanges [data-event-id="x-${id}"] .gn-tags`).innerText(),/Serious/);
    assert.match(await page.locator("#tsLights").textContent(),/Active conflict, up from 4 on \d+ [A-Z][a-z]+/);
    await page.goto(new URL("#theatres",base).href);
    const row=page.locator("#thGrid [data-th=gulf]");
    assert.match(await row.innerText(),/Since /);
    assert.match(await row.innerText(),/Unchanging/);
    assert.match(await row.innerText(),/Up from 4 in the last 24h/);
    await page.goto(new URL("#exposure",base).href);
    const sa=page.locator('.ex-table tr:has(a[href="#scorecards/SA"])');
    assert.equal(await sa.locator(".n").innerText(),"4.4");
    assert.match(await sa.locator(".ex-change").innerText(),/\+0\.2/);
    assert.deepEqual(errors,[]);
    console.log(width+"px country score consistency, fallback map, event and theatre labels passed");
    await page.close();
  }
}finally{await browser.close()}
