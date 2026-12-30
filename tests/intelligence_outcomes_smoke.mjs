// Serve the repo root locally, then run node tests/intelligence_outcomes_smoke.mjs [baseUrl].
// Exercise the reader's controls with a deterministic desk and no external requests.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {createRequire} from "node:module";
const {chromium}=createRequire(import.meta.url)("playwright");
const base=new URL(process.argv[2]||"http://localhost:8765/");
const now=new Date("2026-12-26T19:00:00Z");
const ago=hours=>new Date(+now-hours*3600000).toISOString();
const source="https://example.org/field-report";
const countrySource="https://example.org/security-review";

function fixture(age){
  const desk=JSON.parse(readFileSync(new URL("../data/desk.json",import.meta.url)));
  const {alerts,scorecards,scenarios,snapshot}=desk.cols;
  alerts[0][1].rules=[
    {id:"fx",metric:"score:EG:fx",op:">=",value:9,label:"FX warning"},
    {id:"war",metric:"scen:esc",op:">=",value:35,label:"Escalation warning"},
    {id:"levels",metric:"theatre:count5",op:">",value:1,label:"Regional warning"}
  ];
  const scores=scorecards[0][1],egypt=scores.countries.find(c=>c.id==="EG");
  const stamp=h=>age==="unknown"?"":age==="stale"?ago(h+1):ago(2);
  scores.asOf=stamp(7*24);
  Object.assign(egypt,{
    fx:9,src:{security:countrySource,fx:"https://example.org/currency"},
    revisedDimensions:["security"],restatedDimensions:["credit","fx"],
    dimensionEvidence:{
      energy:{status:"uncited",reviewedOn:"2026-12-26",supportedOn:"2026-12-11",lastSource:{url:"https://example.org/old"}}
    },
    basisDates:{credit:"2026-12-26",security:"2026-12-25",fx:"2026-12-25"}
  });
  const iran=Object.fromEntries(scenarios).iran;
  iran.assessedAt=stamp(48);
  iran.asOf=iran.assessedAt;
  const esc=iran.cases.find(c=>c.id==="esc");
  iran.cases.find(c=>c.id==="base").prob+=esc.prob-41;
  esc.prob=41;
  const p=Object.fromEntries(iran.cases.map(c=>[c.id,c.prob]));
  iran.history=[{d:"2026-12-25",p:{...p,base:p.base+3,esc:38}},{d:"2026-12-26",p}];
  iran.changes=[{
    d:"2026-12-26",text:"Whole-set review",src:["https://example.org/set-review"],
    moves:[{id:"base",before:p.base+3,after:p.base,note:"Reduced outlook",src:["https://example.org/base"]},
      {id:"esc",before:38,after:41,note:"Additional route closure",src:["https://example.org/move"]}]
  }];
  iran.textAssessedAt=ago(72);
  esc.signposts=[
    {text:"Port closed",status:"seen",url:source},
    {text:"Negotiations resumed",status:"seen",direction:"weakens",url:"https://example.org/diplomacy"},
    {text:"Further strikes",status:"watch"},
    {text:"Reported shipping disruption",status:"seen",direction:"supports",url:"https://example.org/shipping"}
  ];
  const snap=snapshot[0][1];
  snap.levelsAssessedAt=ago(1);
  for(const [key,t] of Object.entries(snap.theatres)){
    t.level=["gulf","hormuz","redsea","levant","iraq","sudan"].includes(key)?5:3;
    t.assessedAt=ago(1);
    t.reasons=key==="hormuz"?["held at 5: criterion last met 2026-12-24, hold until 2026-12-29"]:["criterion "+t.level+" met"];
    t.lastMet={[t.level]:key==="hormuz"?ago(48):ago(1)};
    delete t.ended;
  }
  return desk;
}

const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:["--disable-webgl"]});
try{
  for(const width of [1440,390,320]){
    const page=await browser.newPage({viewport:{width,height:844},reducedMotion:"reduce"});
    const errors=[];
    page.on("pageerror",e=>errors.push(e.message));
    await page.clock.setFixedTime(now);
    page.setDefaultTimeout(9000);
    await page.addInitScript(()=>{
      window.notifications=[];
      localStorage.setItem("menaScen",JSON.stringify("redsea"));
      window.Notification=class {static permission="granted";constructor(title,opts){notifications.push(opts.body)}};
    });
    await page.route(url=>url.origin!==base.origin,r=>r.abort());
    let desk;
    await page.route("**/data/desk.json*",r=>r.fulfill({json:desk}));
    const fits=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),width+"px overflow "+page.url());
    const row=id=>page.locator('#alertList [data-alert-id="'+id+'"]');
    for(const age of ["stale","unknown","current"]){
      desk=fixture(age);
      await page.goto(new URL("?test="+age+"#alerts",base).href);
      await row("levels").filter({hasText:/Breached/i}).waitFor();
      for(const id of ["fx","war"]){
        const item=row(id);
        await item.waitFor();
        if(age==="current"){
          assert.match(await item.innerText(),/Breached/i);
        }else{
          const text=await item.innerText();
          assert.match(text,/paused/i);
          assert.match(text,age==="stale"?/outdated|overdue/i:/unknown|unavailable/i);
          assert.doesNotMatch(text,/Breached|\bOK\b/i);
        }
      }
      const notes=await page.evaluate(()=>notifications.filter(s=>/FX warning|Renewed full-scale war at/.test(s)));
      assert.equal(notes.length,age==="current"?2:0,age+" alerts "+notes);
      await fits();
    }
    await row("levels").locator("summary").click();
    const regions=await row("levels").locator(".actx > ul > li").allInnerTexts();
    assert.equal(regions.length,6);
    assert.equal(regions.filter(s=>/so it holds until 29 Dec/i.test(s)).length,1);
    assert.equal(regions.filter(s=>!/holds until/i.test(s)).length,5);
    await fits();
    await row("war").locator("summary").click();
    await row("war").locator('a[href="#scenarios?set=iran&case=esc"]').click();
    const card=page.locator('#scCases [data-case-key="iran|esc"]');
    await card.waitFor();
    if(width<760) await card.locator(".pf-btn[aria-expanded=false]").click();
    assert.equal(await card.locator(".case-more").evaluate(el=>el.open),true);
    assert.equal(await card.locator(".meter").count(),0);
    assert.deepEqual((await card.locator(".sp li .pill").allTextContents()).map(t=>t.trim()),["Observed","Weakens","Watch","Supports"]);
    await page.evaluate(()=>document.fonts.ready);
    assert.ok(await card.locator(".sp li .pill").evaluateAll(items=>items.every(badge=>
      badge.getBoundingClientRect().right<=badge.nextElementSibling.getBoundingClientRect().left)),
      "status badge overlaps the signpost");
    const review=card.locator(".case-review");
    assert.match(await review.innerText(),/Latest review.*38% to 41%/);
    assert.match(await review.innerText(),/Additional route closure/);
    assert.deepEqual(await review.locator("a").evaluateAll(links=>links.map(a=>a.href)),["https://example.org/move"]);
    if(!await card.locator(".case-more").evaluate(el=>el.open))await card.locator(".case-more > summary").click();
    assert.match(await card.innerText(),/Background.*23 Dec/i);
    assert.match(await card.innerText(),/Further strikes/);
    assert.doesNotMatch(await card.innerText(),/Signposts observed|3 of 4/i);
    await fits();
    async function verifySource(container,url){
      await container.locator('[data-url="'+url+'"]').click();
      await page.locator('#drawer[open] a[href="'+url+'"]').first().waitFor();
      await fits();
      await page.locator("#drX").click();
      await page.locator("#drawer").waitFor({state:"hidden"});
    }
    await verifySource(card,source);
    await page.goto(new URL("#alerts",base).href);
    if(!(await row("fx").locator("details[open]").count())) await row("fx").locator("summary").click();
    await row("fx").locator('a[href="#scorecards/EG"]').click();
    await page.locator('#drawer[open] [data-gosc="EG"]').click();
    await page.locator("#detT").filter({hasText:"Egypt"}).waitFor();
    await page.locator("#dimt").waitFor();
    const table=page.locator("#dimt");
    assert.match(await table.locator("caption").innerText(),/2\s*(?:of|\/)\s*6/i);
    const credit=table.locator("tbody tr").filter({hasText:/^Credit/});
    assert.match(await credit.innerText(),/judgment|no direct|unsourced/i);
    assert.equal(await credit.locator("[data-url],a").count(),0);
    assert.match(await table.locator("tbody tr").filter({hasText:/^Security/}).innerText(),/Changed.*Evidence of 25 Dec/);
    const energy=table.locator("tbody tr").filter({hasText:/^Energy/});
    assert.match(await energy.innerText(),/No new citation.*Last supported 11 Dec/);
    assert.equal(await energy.locator('a[href="https://example.org/old"]').count(),1);
    await verifySource(table,countrySource);
    const rules=await page.locator("#alertList [data-alert-id]").count();
    await credit.locator("[data-risk-alert]").click();
    await page.waitForFunction(()=>location.hash==="#alerts"&&document.querySelector("#afMetric").value==="score:EG:credit");
    assert.equal(await page.locator("#alertList [data-alert-id]").count(),rules);
    assert.ok(Number(await page.locator("#afVal").inputValue())>=1);
    await fits();
    assert.deepEqual(errors,[]);
    console.log(width+"px passed risk alerts, theatre context, scenario evidence and country sources");
    await page.close();
  }
}finally{await browser.close()}
