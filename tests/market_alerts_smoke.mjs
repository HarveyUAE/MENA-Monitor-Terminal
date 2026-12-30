import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {chromium} from "playwright";

const base=new URL(process.argv[2]||"http://localhost:8765/");
const now=Date.parse("2026-12-21T20:45:00Z");
const desk=JSON.parse(readFileSync("data/desk.json"));
const snapshot=desk.cols.snapshot[0][1];
snapshot.kpis.find(k=>k.id==="brent").value="91";
snapshot.theatres.gulf.line="Brent climbed toward $91.";
desk.cols.alerts=[["config",{rules:[
  {id:"spot",label:"Spot above 80",metric:"kpi:brent",op:">",value:80},
  {id:"future",label:"Futures above 88",metric:"kpi:brent-futures",op:">",value:88}
]}]];
const browser=await chromium.launch(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{});
try{
  const page=await browser.newPage({viewport:{width:1022,height:800}});
  await page.clock.setFixedTime(new Date(now));
  const errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  await page.addInitScript(()=>{
    window.notes=[];
    window.Notification=class {static permission="granted";constructor(title,options){notes.push(options.body)}};
  });
  await page.route(u=>u.origin!==base.origin,r=>r.abort());
  await page.route("**/data/desk.json*",r=>r.fulfill({json:desk}));
  await page.route("**/data/commodities.json*",r=>r.fulfill({json:{version:1,series:[{
    id:"brent",quote:"BZ",title:"Brent",sourceLabel:"Yahoo Finance",unit:"USD/bbl",status:"retained",
    checkedAt:"2026-12-21T18:52:59Z",observations:[["2026-12-15",83.33]]
  }]}}));
  let bz={at:now/1000-600,price:88.70};
  await page.route("**/data/market-quotes.json*",r=>bz?r.fulfill({json:{BZ:{symbol:"BZ=F",...bz}}}):r.abort());
  await page.goto(new URL("#alerts",base).href);
  const spot=page.locator("#alertList [data-alert-id=spot]");
  const future=page.locator("#alertList [data-alert-id=future]");
  await spot.filter({hasText:"Retained"}).waitFor();
  await future.filter({hasText:"Breached"}).waitFor();
  const text=await spot.textContent();
  for(const part of ["83.33","Brent futures","$/bbl","Yahoo Finance","15 Dec 2026","Source checked","Rule checked","Evaluation paused"])assert.ok(text.includes(part),text);
  assert.doesNotMatch(text,/\bOK\b|Breached|\$91/);
  assert.match(await future.textContent(),/88\.70[\s\S]+Yahoo Finance[\s\S]+00:35 Dubai/);
  assert.equal(await page.locator('#afMetric option[value="kpi:brent-futures"]').count(),1);
  await page.selectOption("#afMetric","kpi:brent");
  assert.match(await page.textContent("#afCur"),/83\.33.*last check failed/);
  const notes=()=>page.evaluate(()=>window.notes);
  assert.equal((await notes()).length,1);
  assert.match((await notes())[0],/Futures above 88.*Yahoo Finance/);
  await page.waitForFunction(()=>MenaChanges.isReady()); // the digest's own buttons are off until then
  assert.doesNotMatch(await page.evaluate(()=>MenaChanges.digestText()),/Spot above 80/);
  const context=await page.evaluate(()=>JSON.stringify(marketRecords()));
  assert.match(context,/Brent futures.*83\.33.*Yahoo Finance.*2026-12-15.*Retained/);
  assert.match(context,/Brent futures.*88\.7.*Yahoo Finance.*20:35:00/);
  assert.doesNotMatch(context,/\$91/);
  async function poll(minute,price){
    const when=now+minute*60000;
    bz=price?{at:when/1000,price}:null;
    await page.clock.setFixedTime(new Date(when));
    await page.evaluate(()=>document.dispatchEvent(new Event("visibilitychange")));
    await future.filter({hasText:price?price.toFixed(2):"Retained"}).waitFor();
  }
  await poll(2,null);
  assert.match(await future.textContent(),/Paused[\s\S]*88\.70[\s\S]*last check failed[\s\S]*Retained/);
  await poll(4,89);
  assert.equal((await notes()).length,1,"a gap is not a recovery");
  await poll(6,85);
  assert.match(await future.textContent(),/OK/);
  await poll(8,89);
  assert.equal((await notes()).length,2);
  await page.clock.setFixedTime(new Date(now+70*60000));
  await page.evaluate(()=>renderAlerts());
  assert.match(await future.textContent(),/Stale/);
  assert.equal((await notes()).length,2);
  Object.assign(snapshot.kpis.find(k=>k.id==="strikes"),{unit:"named ships",observedAt:"2026-12-21",value:"22"});
  Object.assign(snapshot.kpis.find(k=>k.id==="egp"),{observedAt:"2026-12-21",value:"56+"});
  await page.evaluate(()=>localStorage.setItem("menaUserAlerts",JSON.stringify([
    {id:"bad",metric:"kpi:brent",op:"?",value:100},{id:"empty",metric:"kpi:brent",op:">",value:null}])));
  const series={id:"brent",quote:"BZ",title:"Brent",sourceLabel:"Yahoo Finance",unit:"USD/bbl",status:"ok",
    namedHistory:{from:"2026-12-21",through:"2026-12-21",contract:"Feb 2027",sourceUrl:"https://finance.yahoo.com/quote/BZG27.NYM/"},
    observations:[["2026-12-21",83.33]]};
  await page.route("**/data/commodities.json*",r=>r.fulfill({json:{version:1,series:[series]}}));
  await page.reload();
  await spot.filter({hasText:"Breached"}).waitFor();
  await future.filter({hasText:"Stale"}).waitFor();
  const inspection=await page.evaluate(()=>({
    rules:evalAlerts().map(({id,v,on})=>[id,v,on]),strike:marketObservation("strikes"),fx:marketObservation("egp"),records:marketRecords()
  }));
  assert.ok(inspection.records.some(row=>row.u.includes("BZG27.NYM")));
  assert.deepEqual(inspection.rules,[["spot",83.33,true],["future",null,false],["bad",null,false],["empty",null,false]]);
  assert.equal(inspection.strike.status,"Incompatible period or unit");
  assert.equal(inspection.fx.usable,false);
  assert.ok(inspection.records.some(row=>row.value==="56+"&&row.status==="Estimate or bound"));
  series.status="unavailable";
  series.observations=[["2026-12-21",0]];
  await page.reload();
  await future.filter({hasText:"Stale"}).waitFor();
  await spot.filter({hasText:"No data"}).waitFor();
  assert.equal(await page.evaluate(()=>marketObservation("brent").usable),false);
  assert.deepEqual(errors,[]);
  console.log("Market rule provenance, distinct Brent references, retention, recovery and expiry passed.");
}finally{await browser.close()}
