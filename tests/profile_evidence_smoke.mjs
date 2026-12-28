// Run with a local server. Every consumer reads the same profile fixture.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {chromium} from "playwright";

const base=new URL(process.argv[2]||"http://127.0.0.1:8765/");
const desk=JSON.parse(readFileSync(new URL("../data/desk.json",import.meta.url)));
const scores=desk.cols.scorecards.find(([id])=>id==="latest")[1];
scores.asOf="2026-12-24T12:21:58Z";
const now="2026-12-27T12:00:00Z";
const assessedAt="2026-12-26T12:00:00Z";
const withdrawn="Evidence withdrawn pending review";
const ref={url:"https://example.org/cited",publisher:"Channel source",publishedAt:"2026-12-25T10:00:00Z"};
function profile(id,review={},stamp=assessedAt){
  const name=scores.countries.find(c=>c.id===id).name;
  return [id,{id,name,asOf:"26 Dec 2026",assessedAt:stamp,review,
    summary:id+"SummaryMarker",politics:id+"PoliticsMarker",watch:[id+"WatchMarker"],
    keyActors:[{name:"Named actor",stance:id+"StanceMarker"}],whatMoves:[{driver:"Policy",why:id+"ReasonMarker"}],
    economy:{notes:id+"NotesMarker"},exposure:{hormuz:"high: "+id+"Supported",redsea:"high: "+id+"Removed",oilPrice:"mixed: "+id+"Uncited"},
    exposureEvidence:{hormuz:{status:"cited",basisAt:assessedAt,refs:[ref]},redsea:{status:"withdrawn",refs:[ref]}}
  }];
}
desk.cols.profiles=[
  profile("JO",{status:withdrawn,withdrawalScope:"general"}),
  profile("SA",{status:withdrawn,withdrawalScope:"channels"}),
  profile("QA",{status:withdrawn}),
  profile("AE",{},"2026-12-27T12:00:01Z"),
  profile("EG",{},"2026-11-20T12:00:00Z"),
  profile("KW",{},"2026-11-31T00:00:00Z")
];
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try{
  for(const width of [390,1360]){
    const page=await browser.newPage({viewport:{width,height:900}});
    page.setDefaultTimeout(6000);
    const errors=[];
    page.on("pageerror",e=>errors.push(e.message));
    await page.clock.setFixedTime(new Date(now));
    await page.route(u=>u.origin!==base.origin,r=>r.abort());
    await page.route("**/data/desk.json*",r=>r.fulfill({json:desk}));
    for(const id of ["JO","SA","QA","AE","EG","KW"]){
      await page.goto(new URL("#country/"+id,base).href);
      await page.locator('#profileFollow[data-country="'+id+'"]').waitFor({state:"attached"});
      const drawer=page.locator("#drB");
      await drawer.locator("[data-score-date]").waitFor();
      assert.match(await drawer.locator("[data-score-date]").textContent(),/24 Dec 2026 16:21 Dubai/);
      await drawer.locator("[data-profile-notice]").waitFor();
      const text=await drawer.textContent();
      assert.doesNotMatch(text,/Removed/);
      if(id==="SA"){
        assert.match(text,/SASummaryMarker/);
        assert.match(text,/SAWatchMarker/);
        assert.match(text,/SAUncited/);
      }else assert.doesNotMatch(text,/Marker|Uncited/);
      if(["JO","SA","QA"].includes(id)){
        assert.match(text,/Supported/);
        assert.equal(await drawer.locator('a[href="https://example.org/cited"]').count(),1);
      }else assert.doesNotMatch(text,/Supported/);
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      await page.keyboard.press("Escape");
    }
    await page.evaluate(()=>openCmd());
    await page.locator("#cmdIn").fill("SummaryMarker");
    const results=await page.locator("#cmdRes").innerText();
    assert.match(results,/SASummaryMarker/);
    assert.doesNotMatch(results,/(JO|QA|AE|EG|KW)SummaryMarker/);
    await page.keyboard.press("Escape");
    for(const id of ["JO","SA","AE"]){
      await page.goto(new URL("#exposure?country="+id,base).href);
      const cell=page.locator('.ex-table tr:has(a[href="#scorecards/'+id+'"]) .ex-detail');
      await cell.waitFor();
      const text=await cell.textContent();
      assert.doesNotMatch(text,/Removed/);
      if(id==="SA")assert.match(text,/SAWatchMarker/);
      else assert.doesNotMatch(text,/Marker|Uncited/);
      if(id==="AE")assert.doesNotMatch(text,/Supported/);
      else assert.match(text,/Supported/);
    }
    const exposure=await page.evaluate(async()=>JSON.stringify((await MenaImplications.compute({title:"Oil shipments",theatre:"hormuz"})).exposure));
    assert.match(exposure,/JOSupported/);
    assert.doesNotMatch(exposure,/(AE|KW|EG)Supported|JOUncited|QAUncited/);
    assert.deepEqual(errors,[]);
    await page.close();
    console.log(width+"px profile withdrawal, time, search, exposure and implications passed");
  }
}finally{await browser.close()}
