import assert from "node:assert/strict";
import {chromium} from "playwright";
import {readFileSync} from "node:fs";

const base=new URL(process.argv[2]||"http://127.0.0.1:8765/");
const desk=JSON.parse(readFileSync(new URL("../data/desk.json",import.meta.url)));
const score=new Map(desk.cols.scorecards).get("latest");
const now=Date.now(),stamp=offset=>new Date(now+offset).toISOString();
const dimensions=["political","security","macro","fx","energy","credit"];
const cells=Object.fromEntries(score.countries.map(c=>[c.id,{
  eligible:c.id==="JO"?["macro"]:[],cited:[],unknown:dimensions,checked:1,registered:1
}]));
const data={version:1,assessedAt:score.asOf,asOf:stamp(-60000),validUntil:stamp(3600000),cells,
  history:[{day:stamp(0).slice(0,10),eligible:1,cited:0,unknown:120,checked:20,registered:20}]};
const financial={version:1,sources:[{country:"JO",id:"jo-dos",publisher:"Jordan Department of Statistics",
  status:"ok",lastSuccessAt:stamp(-60000),checkedAt:stamp(-60000)}],records:[{
    sourceId:"jo-dos",country:"JO",kind:"release",title:"Unemployment rate for the total population",
    publishedAt:stamp(-3600000),url:"https://dosweb.dos.gov.jo/unemp_122026/"
  }]};
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try{
  for(const width of [390,1360]){
    const page=await browser.newPage({viewport:{width,height:900}});
    const errors=[];
    page.on("pageerror",e=>errors.push(e.message));
    await page.route(u=>u.origin!==base.origin,r=>r.abort());
    await page.route("**/data/issuer-coverage.json*",r=>r.fulfill({json:data}));
    await page.route("**/data/financial-records.json*",r=>r.fulfill({json:financial}));
    await page.goto(new URL("#scorecards",base).href,{waitUntil:"domcontentloaded"});
    await page.locator("#issuerCard > summary").click();
    const host=page.locator("#issuerTable");
    await host.getByText("1 / 120 eligible",{exact:true}).waitFor();
    assert.equal(await host.locator("table").first().locator("tbody tr").count(),20);
    assert.match(await host.textContent(),/Citations unverified/);
    assert(await host.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    const expired=await page.evaluate(d=>issuerCoverageHtml({...d,validUntil:d.asOf}),data);
    assert.match(expired,/unavailable/);
    await host.locator('a[href="#country/JO"]').click();
    await page.locator('#financialPublications[data-country="JO"] a[href^="https://dosweb.dos.gov.jo/"]').first().waitFor({state:"attached"});
    assert.deepEqual(errors,[]);
    await page.close();
  }
}finally{await browser.close();}
