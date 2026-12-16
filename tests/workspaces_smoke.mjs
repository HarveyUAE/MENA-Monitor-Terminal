import { chromium } from 'playwright';
import assert from 'node:assert/strict';

const base=new URL(process.argv[2]||'http://localhost:8765/');
const browser=await chromium.launch(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{});
try {
  for(const width of [1440,390,320]){
    const page=await browser.newPage({viewport:{width,height:900}});
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.route(url=>url.origin!==base.origin,r=>r.abort());
    await page.route('**/data/market-quotes.json*',r=>r.fulfill({json:{
      BZ:{at:Math.floor(Date.now()/1000)-120,price:80,change:null,retained:true}
    }}));
    await page.goto(new URL('#markets',base).href);
    await page.locator('#mkIdx [data-equity-chart]').first().waitFor();
    await page.locator('.futures-strip').getByText(/Last available/).first().waitFor();
    assert.match(await page.locator('.futures-strip .num').first().textContent(),/—/);
    assert.equal(await page.locator('#marketNav [aria-current]').textContent(),'Overview');
    for(const order of ['gain','loss']){
      await page.selectOption('#indexOrder',order);
      const numbers=(await page.locator('#mkIdx tbody td:last-child > span').allTextContents()).map(x=>parseFloat(x)).filter(Number.isFinite);
      assert.ok(numbers.length>1);
      assert.deepEqual(numbers,[...numbers].sort((a,b)=>order==='gain'?b-a:a-b));
    }
    const fits=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    const tablesFit=async()=>assert.ok(await page.locator('.market-panel:visible .scroll').evaluateAll(
      nodes=>nodes.every(n=>n.scrollWidth<=n.clientWidth+1 && n.scrollHeight<=n.clientHeight+1)
    ),"Market tables fit at "+width);
    await fits();
    await tablesFit();
    assert.ok(await page.locator('#mkIdx tbody tr:visible').count()<=5);
    assert.equal(await page.isVisible('#eventCalendar'),false);
    for(const [target,id] of [['indices','marketIndices'],['commodities','marketCommodities'],['calendar','eventCalendar'],['breakevens','mkBreakevenCard'],['chokepoints','chokepointDetails']]){
      if(width<=760)await page.selectOption('#marketPicker','#markets/'+target);
      else await page.locator('#marketNav a[href="#markets/'+target+'"]').click();
      await page.waitForURL('**/#markets/'+target);
      // The URL commits before the hashchange handler switches the section; wait for the switch.
      await page.waitForFunction(t=>document.getElementById('marketNav').closest('.view').dataset.market===t,target);
      assert.equal(await page.isVisible('.futures-board'),false);
      assert.equal(await page.locator('#marketIndices:visible,#marketCommodities:visible,#eventCalendar:visible,#marketFinance:visible,#marketChokepoints:visible').count(),1);
      await page.locator('#'+id+' h2').first().waitFor();
      await tablesFit();
      await page.waitForFunction(id=>document.getElementById(id).getBoundingClientRect().top<innerHeight,id);
      await fits();
    }
    await page.goto(new URL('#scenarios',base).href);
    await page.locator('#scCases .case').first().waitFor();
    const tabs=page.locator(".view:visible .analysis-tabs a");
    assert.equal(await tabs.count(),3);
    assert.equal(await page.locator(".view:visible .analysis-nav select").count(),0);
    assert.equal(await page.locator(".view:visible .analysis-subtabs a").count(),2);
    await tabs.filter({hasText:"Risk"}).click();
    await page.waitForURL("**/#theatres");
    await page.waitForFunction(()=>document.querySelectorAll(".view:not([hidden]) .analysis-subtabs a").length===3);
    await page.locator(".view:visible .analysis-subtabs a",{hasText:"Countries"}).click();
    await page.waitForURL("**/#scorecards");
    await page.waitForSelector('[data-view=scorecards]:not([hidden])');
    await fits();
    await page.locator(".view:visible .analysis-tabs a",{hasText:"Scenarios"}).click();
    await page.waitForURL("**/#scenarios");
    await page.waitForSelector('[data-view=scenarios]:not([hidden])');
    await page.click("#scExtraCard summary");
    await page.waitForSelector("#scExtra table");
    await fits();
    await page.click("#scExtraCard summary");
    assert.match(await page.locator('#scDate').textContent(),/Assessed.*\d/);
    if(width<900){
      await page.locator('#scJump button').last().click();
      assert.equal(await page.locator('#scCases .case:last-child:focus').count(),1);
    }
    await page.locator('#scCases .sp-more summary').first().click();
    assert.ok(await page.locator('#scCases .sp-more[open] li').count());
    await fits();
    assert.deepEqual(errors,[]);
    console.log('Passed',width);
    await page.close();
  }
} finally { await browser.close(); }
