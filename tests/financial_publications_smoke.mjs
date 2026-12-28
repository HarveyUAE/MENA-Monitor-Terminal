// Run against a local server. Delay the first request across a country switch.
import assert from "node:assert/strict";
import {chromium} from "playwright";

const base=new URL(process.argv[2]||"http://127.0.0.1:8765/");
const checkedAt="2026-12-27T10:00:00Z";
const source=(country,id,publisher,status="ok",lastSuccessAt=checkedAt)=>({country,id,publisher,status,lastSuccessAt,checkedAt});
const release={country:"AE",sourceId:"ae-news",title:"Policy <decision>",url:"https://centralbank.ae/en/news-and-publications/news-and-insights/press-release/decision",kind:"release",publishedAt:"2026-12-25"};
const json={version:1,sources:[
  source("AE","ae-news","Central Bank of the UAE","retained","2026-12-27T04:00:00Z"),
  source("AE","ae-publications","Central Bank of the UAE"),source("IL","il","Bank of Israel"),
  source("BH","bh","Central Bank of Bahrain","unavailable",null),
  source("KW","kw","Central Bank of Kuwait","retained","2026-12-26T11:59:59Z"),
  source("TR","tr-data","Central Bank of the Republic of Türkiye"),source("TR","tr-press","Central Bank of the Republic of Türkiye"),
  source("SA","sa-energy","Saudi Aramco"),source("SA","sa","Spoofed issuer")
],records:[release,
  ...[{url:"https://centralbank.ae.bad.example/"},{url:"http://centralbank.ae/"},{country:"BH"},
    {publishedAt:"2026-12-28"},{publishedAt:"2026-12-27T07:00:00Z"},{publishedAt:"2026-11-31"},
    {publishedAt:"2026-11-11"}].map(x=>({...release,title:"Invalid",...x})),
  {...release,country:"BH",sourceId:"bh",url:"https://www.cbb.gov.bh/media-center/decision"},
  {...release,country:"KW",sourceId:"kw",url:"https://www.cbk.gov.kw/en/cbk-news/announcements-and-press-releases/press-releases/decision"},
  {...release,country:"TR",sourceId:"tr-data",url:"https://www.tcmb.gov.tr/wps/wcm/connect/en/tcmb+en/main+menu/statistics/weekly",title:"Weekly reserves",kind:"statistics",publishedAt:"2026-12-24T08:30:00Z"},
  {...release,country:"TR",sourceId:"tr-data",url:"https://www.tcmb.gov.tr/wps/wcm/connect/en/tcmb+en/main+menu/statistics/monthly",title:"Monthly reserves",kind:"statistics",summary:"Reserves <b>rose</b> 3%."},
  {...release,country:"SA",sourceId:"sa",url:"https://www.ndmc.gov.sa/en/w/decision",title:"Untrusted title"},
  {...release,country:"SA",sourceId:"sa-energy",kind:"company",url:"https://www.aramco.com/en/other"},
  {...release,country:"SA",sourceId:"sa-energy",kind:"company",url:"https://www.aramco.com/en/news-media/news/2026/decision"}
]};
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try{
  for(const width of [390,1360]){
    const page=await browser.newPage({viewport:{width,height:900}});
    page.setDefaultTimeout(30000);
    const errors=[];
    page.on("pageerror",e=>errors.push(e.message));
    await page.clock.setFixedTime(new Date("2026-12-27T12:00:00Z"));
    await page.route(u=>u.origin!==base.origin,r=>r.abort());
    let resume;
    const blocked=new Promise(resolve=>{resume=resolve});
    const route="**/data/financial-records.json*";
    await page.route(route,async r=>{await blocked;await r.fulfill({json})});
    const open=async id=>{
      await page.goto(new URL("#country/"+id,base).href,{waitUntil:"domcontentloaded"});
      await page.locator('#financialPublications[data-country="'+id+'"]').waitFor({state:"attached"});
    };
    const panel=page.locator("#financialPublications");
    try{await open("AE");await open("IL")}finally{resume()}
    await panel.getByText("Bank of Israel").waitFor();
    assert.doesNotMatch(await panel.textContent(),/Central Bank of the UAE/);
    await open("AE");
    await panel.getByText("Central Bank of the UAE · News").waitFor();
    await page.locator("#profileJump").selectOption({label:"Financial publications"});
    const content=await panel.textContent();
    assert.match(content,/Retained · Last successful check 27 Dec 2026 08:00 Dubai · Checked 27 Dec 2026 14:00 Dubai/);
    assert.match(content,/Release · 25 Dec 2026Policy <decision>/);
    assert.match(content,/No eligible publications/);
    assert.doesNotMatch(content,/Invalid/);
    assert.equal(await panel.locator("li a").getAttribute("href"),release.url);
    assert.equal(await panel.locator("li a").getAttribute("rel"),"noopener noreferrer");
    assert.equal(await panel.getByRole("link",{name:/Visit publisher/}).getAttribute("href"),"https://centralbank.ae/en/news-and-publications/news-and-insights/");
    assert(await panel.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    for(const [id,label] of [["BH","Source unavailable"],["KW","Out of date"],["SA","Company release"],["TR","Statistical release notice · 24 Dec 2026 12:30 Dubai"]]){
      await open(id);
      await panel.getByText(label).waitFor();
      assert.equal(await panel.locator("a").count(),id==="TR"||id==="SA"?2:1);
      if(id==="BH"||id==="KW"){
        const visit=panel.getByRole("link",{name:/Visit publisher/});
        assert.equal(await visit.getAttribute("href"),id==="BH"?"https://www.cbb.gov.bh/media-center/":
          "https://www.cbk.gov.kw/en/cbk-news/announcements-and-press-releases/press-releases");
        assert.equal(await visit.getAttribute("rel"),"noopener noreferrer");
        assert.doesNotMatch(await panel.textContent(),/Policy/);
      }
      if(id==="SA"){
        assert.doesNotMatch(await panel.textContent(),/Spoofed issuer|Untrusted title/);
        assert.match(await panel.textContent(),/National Debt Management CenterSource unavailable/);
      }
      if(id==="TR"){
        const monthly=panel.locator("li").filter({hasText:"Monthly reserves"});
        assert.match(await monthly.innerText(),/Statistical release · 25 Dec 2026/);
        assert.match(await monthly.innerText(),/Reserves <b>rose<\/b> 3%/);
      }
    }
    await page.route(route,r=>r.fulfill({status:503}));
    await page.reload();
    await panel.getByText("Financial publications could not be loaded.").waitFor();
    for(const [id,urls] of Object.entries({
      TR:["https://www.tcmb.gov.tr/wps/wcm/connect/en/tcmb+en/main+menu/statistics/",
          "https://www.tcmb.gov.tr/wps/wcm/connect/en/tcmb+en/main+menu/announcements/press+releases/"],
      SA:["https://www.ndmc.gov.sa/en/news-and-press-releases","https://www.aramco.com/en/news-media/news"],
      AE:["https://centralbank.ae/en/news-and-publications/news-and-insights/","https://centralbank.ae/en/news-and-publications/publications/"],
      IL:["https://www.boi.org.il/en/communication-and-publications/press-releases/"]
    })){
      if(id!=="TR")await open(id);
      await panel.getByText("Financial publications could not be loaded.").waitFor();
      assert.deepEqual(await panel.getByRole("link",{name:/Visit publisher/}).evaluateAll(links=>links.map(a=>a.href)),urls);
      assert.equal(await panel.locator("li").count(),0);
    }
    assert.deepEqual(errors,[]);
    await page.close();
  }
  console.log("Financial publications smoke passed");
}finally{await browser.close()}
