// Fixed Dubai midnight fixtures, independent of the live publishing schedule.
import {openPanel} from './lib/today_panels.mjs';
import assert from "node:assert/strict";
import {chromium} from "playwright";
import {readFileSync} from "node:fs";

const base=new URL(process.argv[2] || "http://localhost:8765/");
const desk=JSON.parse(readFileSync("data/desk.json"));
const day="2026-12-22", yesterday="2026-12-21";
const generatedAt="2026-12-21T20:15:00Z";
const wire={date:day,title:"Regional wire brief",bottomLine:"Current wire lead.",
  sections:[{h:"Updates",points:[{t:"Current wire lead.",s:[0]}]}],
  sources:[{t:"Wire record",url:"https://example.test/wire"}]};
const full={...wire,title:"Completed edition",bottomLine:"Completed lead.",aiModel:"test-model"};
desk.cols.briefs=[[yesterday,{...full,date:yesterday}]];
const browser=await chromium.launch(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{});
try {
  const page=await browser.newPage({timezoneId:"America/New_York",viewport:{width:1022,height:800}});
  await page.clock.setFixedTime(new Date(day+"T00:45:00+04:00"));
  await page.route(u=>u.origin!==base.origin,r=>r.abort());
  await page.route("**/data/desk.json",r=>r.fulfill({json:desk}));
  await page.route("**/data/feed.json",r=>r.fulfill({json:{items:[],events:[],briefClaimIds:[]}}));
  await page.route("**/data/ai-brief.json",r=>r.fulfill({json:{version:2,model:"",generatedAt,brief:wire}}));
  await page.goto(base.href);
  for(const link of ["#todayBriefLink","#todayBrief .tab-title"]){
    await openPanel(page,"brief");
    await page.locator("#todayBrief").waitFor();
    assert.equal(await page.textContent("#todayBriefKind"),"Wire brief");
    assert.equal(await page.getAttribute("#todayBriefDate","datetime"),day);
    assert.equal(await page.textContent("#todayBrief .tab-title"),wire.title);
    assert.equal(await page.textContent("#todayBrief .tab-bl-lead"),wire.bottomLine);
    assert.match(await page.textContent("#todayBrief .tab-foot"),/1 source\b/);
    assert.equal(await page.getAttribute(link,"href"),"#brief/"+day);
    await page.click(link);
    await page.locator("#bBody .bl").waitFor();
    assert.equal(await page.getAttribute("#bDate","datetime"),day);
    assert.equal(await page.textContent("#bTitle"),wire.title);
    assert.equal(await page.textContent("#bBody .bl"),wire.bottomLine);
    assert.equal(await page.textContent("#briefSources"),"Sources (1)");
    assert.match(await page.textContent("#bReview"),/Compiled from source-attributed updates/);
    await page.goto(new URL("#overview",base).href);
  }
  await page.goto(new URL("#method/freshness",base).href);
  const row=page.locator("#dataUpdateRows tr").filter({hasText:"Daily brief"});
  assert.match(await row.innerText(),/Generated 22 Dec, 00:15 Dubai/);
  for(const time of ["23:59","00:00","00:45","03:59","04:00"]){
    const date=time==="23:59"?yesterday:day;
    await page.clock.setFixedTime(new Date(date+"T"+time+":00+04:00"));
    const status=await page.evaluate(date=>briefStatus({date},2*864e5),date);
    assert.deepEqual(status,{text:"Edition "+date.slice(-2)+" Dec 2026",overdue:false});
  }
  for(const b of [null,{date:"2026-02-30"},{date:"2026-12-23"},{date:day,generatedAt:"bad"},
    {date:day,generatedAt:"2026-12-22T05:00:00Z"}]){
    assert.deepEqual(await page.evaluate(b=>briefStatus(b,2*864e5),b),{text:"Date unavailable",overdue:true});
  }
  desk.cols.briefs.unshift([day,full]);
  await page.goto(new URL("#overview",base).href);
  await page.reload();
  await openPanel(page,"brief");
  await page.locator("#todayBrief").waitFor();
  assert.equal(await page.textContent("#todayBrief .tab-title"),full.title);
  assert.equal(await page.textContent("#todayBriefKind"),"AI daily brief");
  console.log("Brief identity, fallback priority, authorship and Dubai freshness passed.");
} finally {
  await browser.close();
}
