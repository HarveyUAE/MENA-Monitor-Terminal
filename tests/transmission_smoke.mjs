// Serve the repository and run node tests/transmission_smoke.mjs [baseUrl].
// All reports and scores used for assertions are fixtures. No external links are fetched.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createRequire} from "node:module";
const {chromium}=createRequire(import.meta.url)("playwright");
const base = new URL(process.argv[2] || "http://localhost:8765/");
const read = file => JSON.parse(readFileSync(new URL("../data/"+file+".json",import.meta.url)));
const now = new Date("2026-12-26T21:00:00Z");
const ago = h => new Date(+now-h*3600000).toISOString();
const sourceURL = "https://example.org/egypt-energy";

function deskFixture(mode) {
  const desk = read("desk");
  const cols = desk.cols;
  const eg = Object.fromEntries(cols.profiles).EG;
  eg.assessedAt=eg.asOf=ago(2);
  eg.exposure = {hormuz:"low: imported fuel costs",redsea:"high: canal toll revenue",oilPrice:"hurt: import costs"};
  eg.exposureEvidence = {
    hormuz:{status:"cited",basisAt:ago(2),reviewedOn:"2026-12-26",supportedOn:"2026-12-26",
      refs:[{title:"Egypt monitors cost of fuel passing through Hormuz",url:sourceURL,publisher:"Energy desk",publishedAt:ago(3)}]},
    redsea:{status:"carried",basisAt:ago(32*24),reviewedOn:"2026-12-26",refs:[]},
    oilPrice:{status:"withdrawn",refs:[]}
  };
  delete eg.exposure.oilPrice;
  if(mode==="missing") cols.scorecards=[];
  const snap = cols.snapshot[0][1];
  snap.chokepointsAssessedAt=ago(2);
  for (const route of Object.values(snap.chokepoints)) route.assessedAt=ago(2);
  for (const [key,set] of cols.scenarios) {
    set.title = key==="iran"?"Iran fixture":"Red Sea fixture";
    set.assessedAt=set.asOf=ago(mode==="stale"?120:2);
    set.textAssessedAt=ago(mode==="old-impact"?8*24:2);
    for (const [i,c] of set.cases.entries()) {
      c.prob=[61,29,10][i];
      c.impact={FX:"Currency pressure from "+key, Banks:"Counterparty exposure from "+key};
    }
    if (mode==="invalid") set.cases[0].prob=90;
  }
  return desk;
}

const feed = read("feed");
const source = feed.events.find(e=>e.eventId && e.severity>=3 && e.items.length);
const event = (id,title,countries,age) => ({
  ...source,entities:[],digestEligible:true,key:id,eventId:id,incidentKey:id,title,countries,first:ago(age),newFactAt:ago(age),last:ago(1),
  theatre:"nile",origin:"nile",tag:"Energy",severity:4,summary:"",relatedEvents:[]
});
feed.events=[
  event("facade0001","Port authority issues a transit notice",["EG"],3),
  event("facade0002","Cairo and Egypt mentioned in unrelated coverage",["KW"],2),
  event("facade0003","Egypt in a report with no tags",[],1),
  event("facade0004","Reprinted Egyptian notice",["EG"],90),
  event("facade0005","Future Egyptian development",["EG"],-3),
  {...event("facade0006","Bab el-Mandeb passage notice",[],3),newFactAt:null},
  {...event("facade0007","Unverified transit report",["EG"],2),digestEligible:false}
];
feed.items=[{...feed.items[0],title:"Standalone Egypt wire item",countries:["EG"],publishedAt:ago(1)}];
feed.updated=feed.lastSuccessfulCheck=feed.checkedAt=ago(.25);

const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:["--disable-webgl"]});
try {
  for (const width of [1440,390]) {
    const page=await browser.newPage({viewport:{width,height:844},reducedMotion:"reduce",hasTouch:width<500});
    const errors=[];
    let mode="missing";
    page.on("pageerror",e=>errors.push(e.message));
    page.setDefaultTimeout(18000);
    await page.clock.setFixedTime(now);
    await page.addInitScript(()=>{
      if(!localStorage.getItem("menaExposure.v1"))
        localStorage.setItem("menaExposure.v1",JSON.stringify({countries:["EG"],sectors:["FX"],chokes:["hormuz","redsea"]}));
    });
    await page.route(url=>url.origin!==base.origin,r=>r.abort());
    await page.route("**/data/desk.json*",r=>r.fulfill({json:deskFixture(mode)}));
    await page.route("**/data/feed.json*",r=>r.fulfill({json:feed}));
    await page.route("**/data/market-quotes.json*",r=>r.fulfill({json:{BZ:{symbol:"BZ=F",at:Date.parse(ago(3))/1000,price:74.25}}}));
    const root=page.locator("#exposureMount");
    const route=id=>root.locator('.ex-route[data-route="'+id+'"]');
    const fits=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),
      width+"px page overflow in "+mode);
    const open=async next=>{
      mode=next;
      await page.goto(new URL("?fixture="+mode+"#exposure",base).href,{waitUntil:"domcontentloaded"});
      await root.locator(".ex-table").waitFor({state:"attached"});
      await page.evaluate(()=>document.fonts.ready);
      await fits();
    };
    async function reveal(link) {
      const closed=link.locator('xpath=ancestor::*[@data-pf="closed"][1]');
      if(await closed.count()) await closed.locator(":scope > .pf-btn").click();
      await link.waitFor();
    }
    await open("missing");
    const egypt=root.locator(".ex-table tbody tr").filter({hasText:"Egypt"});
    assert.match(await egypt.textContent(),/n\/a|not assessed|unavailable/i,"profile survives score outage");
    assert.match(await root.textContent(),/imported fuel costs/);
    assert.doesNotMatch(await root.textContent(),/canal toll revenue/i,"a new profile date cannot renew expired carried evidence");
    assert.ok(await root.locator('a[href="'+sourceURL+'"],[data-url="'+sourceURL+'"]').count(),"cited mechanism needs a source");
    for(const id of ["hormuz","babelmandeb","suez"]) assert.equal(await route(id).count(),1,id+" route migration");
    assert.match(await root.locator(".ex-market summary").innerText(),/Brent futures.*Stale.*74\.25 USD\/bbl/i);
    const wire=root.locator(".ex-wire");
    assert.equal(await wire.locator('a[href="#wires/story/facade0001"]').count(),1);
    assert.equal(await route("babelmandeb").locator('a[href="#wires/story/facade0006"]').count(),1,"route-only report uses first publication");
    assert.doesNotMatch(await wire.textContent(),/unrelated coverage|no tags|Reprinted|Future Egyptian|Standalone Egypt|passage notice|Unverified/);
    const sets=root.locator(".ex-set");
    const scenarios=async()=> (await sets.allTextContents()).join(" ");
    assert.match(await scenarios(),/61%/);
    assert.match(await scenarios(),/Iran base case/i);
    assert.match(await scenarios(),/Currency pressure/);
    assert.doesNotMatch(await scenarios(),/Counterparty exposure/);

    const alert=route("suez").locator("[data-route-alert]");
    await reveal(alert);
    await alert.click();
    await page.waitForFunction(()=>location.hash.startsWith("#alerts")&&document.querySelector("#afMetric")?.value==="choke:suez");
    await page.locator("#afMetric").waitFor();
    assert.equal(await page.evaluate(()=>localStorage.getItem("menaUserAlerts")),null,"prefill must not save a rule");
    await page.goBack();
    await route("suez").waitFor({state:"attached"});
    assert.equal(await root.locator('[data-id="EG"][aria-pressed=true]').count(),1);
    await fits();

    for(const kind of ["stale","invalid","old-impact"]){
      await open(kind);
      const text=await scenarios();
      assert.match(text,kind==="invalid"?/unavailable/i:/outdated/i);
      assert.doesNotMatch(text,/Currency pressure/);
      if(kind==="old-impact") assert.match(text,/61%/);
      else assert.doesNotMatch(text,/\d+\s*%/);
    }
    await page.goto(new URL("#exposure?route=suez",base).href);
    await route("suez").waitFor();
    await root.locator('[data-ex-act="clear"]').click();
    await page.goto(new URL("#markets/chokepoints",base).href);
    await page.goto(new URL("#exposure?route=suez",base).href);
    await route("suez").waitFor();
    assert.equal(await root.locator(".ex-route").count(),1);
    assert.equal(await root.locator(".ex-table").count(),0);
    assert.deepEqual(errors,[]);
    console.log(width+"px transmission checks passed");
    await page.close();
  }
} finally { await browser.close(); }
