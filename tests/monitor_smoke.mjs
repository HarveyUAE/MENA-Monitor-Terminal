import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

const base=new URL(process.argv[2]||'http://localhost:8765/');
const browser=await chromium.launch(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{});
const fixture=name=>JSON.parse(readFileSync(new URL('../data/'+name+'.json',import.meta.url)));
const snapshot=fixture('situation'),feed=fixture('feed');
const time=mins=>new Date(Date.now()-mins*60000).toISOString();
snapshot.checkedAt=time(45);
snapshot.curatedOnly=true;
Object.values(snapshot.sources)[0].status='retained';
snapshot.events[0].materialReportAt=time(60);
feed.items=[0,1].map(i=>({...feed.items[0],title:'Exampleword report '+i,t:time(i+1),
  url:'https://example.com/'+i,eventKey:'shared'}));
try{
  for(const width of [1440,390,320]){
    const page=await browser.newPage({viewport:{width,height:900}});
    page.setDefaultTimeout(12000);
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.route(url=>url.origin!==base.origin,r=>r.abort());
    await page.route('**/data/situation.json*',r=>r.fulfill({json:snapshot}));
    await page.route('**/data/feed.json*',r=>r.fulfill({json:feed}));
    const fits=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),page.url());
    await page.goto(new URL('#situation',base).href);
    await page.waitForSelector('#sitStatus[data-level="limited"]');
    assert.match(await page.innerText('#sitStatus'),/feeds read .*: .* ago/);
    await page.waitForSelector('#sitList .sit-day');
    assert.equal(await page.getAttribute('#timelineMap','href'),'#map/7d');
    await page.click('#sitSources');
    await page.waitForSelector('#sitCoverage :text("Previous data retained")');
    await fits();
    await page.click('#sitSources');
    if(width<760){
      await page.click('#sitJump');
      await page.waitForSelector('#sitInsightTitle:focus');
    }
    await page.goto(new URL('#following',base).href);
    await page.fill('#wlInput','Exampleword');
    await page.press('#wlInput','Enter');
    const matches=page.locator('#watchMatches [data-kind=wire]');
    await matches.first().waitFor();
    assert.equal(await matches.count(),1);
    assert.match(await matches.innerText(),/report 0/);
    await fits();
    await page.click('#followingSavedTab');
    await page.waitForSelector('#watchMatches',{state:'hidden'});
    await page.click('#followingTopicsTab');
    await matches.first().waitFor();
    await page.click('[data-wl-remove]');
    await page.waitForSelector('#watchMatches',{state:'hidden'});
    await page.goto(new URL('#map/48h',base).href);
    await page.waitForSelector('#mapTimeline[href="#situation/all/48h"]');
    await page.waitForSelector('#mapSearch');
    assert.equal(await page.locator('#mapRange:visible,#mapWindowSel:visible').count(),1);
    const search=await page.locator('#mapSearch').boundingBox();
    const proj=await page.locator('#mapProj').boundingBox();
    assert.ok(search.x+search.width<=proj.x);
    await fits();
    assert.deepEqual(errors,[]);
    await page.close();
    console.log('Monitor passed at',width);
  }
}finally{await browser.close()}
