import {chromium} from "playwright";
import {readFileSync} from "node:fs";
import assert from "node:assert/strict";

const base=new URL(process.argv[2]||"http://localhost:8765/");
const desk=JSON.parse(readFileSync("data/desk.json"));
const set=Object.fromEntries(desk.cols.scenarios).redsea;
const point=(d,base)=>({d,p:{base,esc:95-base,settle:5}});
set.history=[null,point("2026-12-21",47),point("2026-12-22",46),point("2026-12-23",45),
  point("2026-12-24",44),point("2026-12-24",43),point("2099-01-01",90)];
const ref={title:"New report on Red Sea shipping",publisher:"Test publisher",publishedAt:"2026-12-24T20:40:00Z",url:"https://example.org/status"};
const original="https://example.org/original";
const sign={text:"Original signpost wording",status:"seen",direction:"weakens",url:original,
  statusEvidence:{reviewedAt:"2026-12-26T07:00:00Z",refs:[ref]}};
set.cases[0].signposts=[sign,{...sign,text:"Bad link",statusEvidence:{...sign.statusEvidence,refs:[{...ref,url:"javascript:bad"}]}},
  {...sign,text:"Future",statusEvidence:{...sign.statusEvidence,reviewedAt:"2099-12-26T07:00:00Z"}}];
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try{
  for(const width of [390,1360]){
    const page=await browser.newPage({viewport:{width,height:900}});
    const errors=[];
    page.on("pageerror",e=>errors.push(e.stack));
    await page.clock.setFixedTime(new Date("2026-12-27T01:00:00Z"));
    await page.route(u=>u.origin!==base.origin,r=>r.abort());
    await page.route("**/data/desk.json*",r=>r.fulfill({json:desk}));
    await page.goto(new URL("#scenarios?set=redsea",base).href);
    const card=page.locator("#scCases article").first(),details=card.locator(".status-evidence");
    await card.locator(".case-more > summary").click();
    await details.locator("summary").click();
    assert.equal(await details.count(),1);
    assert.equal(await card.getByText(sign.text,{exact:true}).getAttribute("data-url"),original);
    assert.equal(await details.getByText(ref.title).getAttribute("data-url"),ref.url);
    assert.match(await details.innerText(),/Weakens this case.*26 Dec[\s\S]*Test publisher.*25 Dec/);
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    assert.equal(await page.locator("#ledger tbody tr").count(),3);
    assert.match(await page.locator("#ledger").textContent(),/Conflicting dates excluded.*2026-12-24/);
    assert.match(await page.locator("#resCrit").textContent(),/Other · 0% assigned/);
    assert.match(await page.locator("#scHist svg").getAttribute("aria-label"),/45%/);
    const refs=await page.evaluate(()=>buildRefs("wording"));
    assert.ok(refs.some(r=>r.u===ref.url&&r.at===ref.publishedAt));
    const caseLink=refs.find(r=>r.u?.includes("set=redsea&case="+set.cases[0].id));
    assert.ok(caseLink);
    await page.goto(new URL(new URL(caseLink.u).hash,base).href);
    await page.waitForFunction(()=>document.activeElement?.dataset.caseKey?.startsWith("redsea|"));
    assert.equal(await card.evaluate(el=>el===document.activeElement),true);
    assert.deepEqual(errors,[]);
    await page.close();
    console.log(width+"px original source and review citations passed");
  }
}finally{await browser.close()}

