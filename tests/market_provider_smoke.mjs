import {chromium} from "playwright";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";

const base=new URL(process.argv[2]||"http://localhost:8765/");
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
const history=JSON.parse(readFileSync("data/commodities.json"));
const jkm=history.series.find(row=>row.id==="jkm");
const label="Yahoo Finance · USD inferred from prior closes";
Object.assign(jkm,{sourceLabel:label,source:label,observations:[["2026-12-24",20.74]]});
try{
  for(const status of ["ok","retained"]){
    const page=await browser.newPage({viewport:{width:390,height:860}});
    const errors=[];
    page.on("pageerror",e=>errors.push(e.message));
    await page.clock.setFixedTime(new Date("2026-12-27T03:32:00Z"));
    jkm.status=status;
    await page.route(u=>u.origin!==base.origin,r=>r.abort());
    await page.route("**/data/commodities.json*",r=>r.fulfill({json:history}));
    await page.goto(new URL("#markets/commodities",base).href);
    const row=page.locator("#commodityRows tr:has([data-commodity-chart=jkm])");
    await row.waitFor();
    assert.match(await row.locator(".mkt-src").textContent(),/Yahoo Finance$/);
    assert.match(await page.locator("#commodityBasis").innerText(),/Asian LNG: the dollar unit is inferred from earlier closes/);
    const obs=await page.evaluate(()=>marketObservation("jkm"));
    assert.equal(obs.usable,status==="ok");
    assert.equal(obs.observedAt,"2026-12-24");
    assert.equal(obs.source,label);
    assert.equal(obs.value,20.74);
    const records=await page.evaluate(()=>buildRefs("Asian LNG"));
    assert.ok(records.some(r=>r.s===label&&r.at==="2026-12-24"&&r.status===(status==="ok"?"Latest observation":"Retained")));
    await page.goto(new URL("#scenarios?set=iran",base).href);
    const reference=page.locator("#ranges .row").filter({hasText:"JKM"});
    await reference.filter({hasText:label}).waitFor({state:"attached"});
    assert.equal((await reference.textContent()).includes("Retained"),status==="retained");
    assert.deepEqual(errors,[]);
    await page.close();
    console.log("JKM source and date preserved in Markets, scenario, rules and Ask:",status);
  }
}finally{await browser.close()}

