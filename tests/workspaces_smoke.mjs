import {withIndexCloses} from './equity_fixture.mjs';
import { chromium } from 'playwright';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

const base=new URL(process.argv[2]||'http://localhost:8765/');
const browser=await chromium.launch(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{});
try {
  for(const width of [1440,390,320]){
    const page=await browser.newPage({viewport:{width,height:900}});
    await withIndexCloses(page,{anchors:true});
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.route(url=>url.origin!==base.origin,r=>r.abort());
    await page.route('**/data/market-quotes.json*',r=>r.fulfill({json:{
      BZ:{symbol:"BZ=F",at:Math.floor(Date.now()/1000)-120,price:80,change:null,retained:true}
    }}));
    await page.goto(new URL('#markets',base).href);
    await page.locator('#mkIdx [data-equity-chart]').first().waitFor();
    await page.locator('#mkCom button[data-commodity-chart=brent]').waitFor();
    // The title answers the page's question from the same files as the tables.
    await page.locator('#marketTitle').filter({hasText:/before the war|pre-war/}).waitFor();
    assert.match(await page.locator('#marketAlsoList').innerText(),/Shipping[\s\S]*Hormuz[\s\S]*Fiscal and credit[\s\S]*Calendar/);
    assert.equal(await page.locator('#marketNav [aria-current]').textContent(),'Overview');
    assert.match(await page.locator('#mkCom').textContent(),/Brent crude[\s\S]*USD\/bbl/);
    const fits=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    const tablesFit=async()=>assert.deepEqual(await page.locator('.mkt:visible, .mk-be:visible, .mk-straits:visible').evaluateAll(
      nodes=>nodes.flatMap(n=>[...n.querySelectorAll('th,td')].filter(c=>c.offsetWidth&&(c.scrollWidth>c.clientWidth+1||c.getBoundingClientRect().right>n.closest('.card').getBoundingClientRect().right+1)).map(c=>c.textContent.trim().slice(0,40)))
    ),[],"Market tables fit at "+width);
    await fits();
    await tablesFit();
    // One index a market here; Kuwait's second index stays in Indices.
    assert.equal(await page.locator('#mkIdx [data-equity-chart=kw_all]').count(),0);
    assert.equal(await page.isVisible('#eventCalendar'),false);
    for(const [target,id] of [['indices','marketIndices'],['commodities','marketCommodities'],['calendar','eventCalendar'],['breakevens','mkBreakevenCard'],['chokepoints','straitStatus']]){
      if(width<=760)await page.selectOption('#marketPicker','#markets/'+target);
      else await page.locator('#marketNav a[href="#markets/'+target+'"]').click();
      await page.waitForURL('**/#markets/'+target);
      await page.locator('#marketNav a[href="#markets/'+target+'"][aria-current]').waitFor({state:'attached'});
      await page.locator('#'+id+' h2').first().waitFor();
      // This fixture's closes are weeks old, so they answer nothing about now and Indices keeps its name.
      if(target==='indices')assert.equal(await page.locator('#marketTitle').innerText(),'Indices');
      else assert.match(await page.locator('#marketTitle').innerText(),/^.{20,}\.$/,target+' opens on an answer');
      assert.equal(await page.isVisible('#marketNews'),false,'news stays in the overview');
      if(target==='indices'){
        for(const order of ['gain','loss']){
          await page.selectOption('#indexOrder',order);
          const numbers=(await page.locator('#mkIdx .mkt-move > span').allTextContents()).map(x=>parseFloat(x.replace('\u2212','-'))).filter(Number.isFinite);
          assert.ok(numbers.length>1,'the move since the war is there to sort by');
          assert.deepEqual(numbers,[...numbers].sort((a,b)=>order==='gain'?b-a:a-b));
        }
      }
      assert.equal(await page.locator('#marketIndices:visible,#marketCommodities:visible,#eventCalendar:visible,#marketFinance:visible,#marketChokepoints:visible').count(),1);
      if(target==="commodities"){
        await page.locator('#mkCom [data-commodity-chart=sugar]').waitFor();
        await page.selectOption('#commodityFilter','softs');
        assert.equal(await page.locator('#mkCom tbody tr').count(),3);
        for(const id of ['coffee','cocoa','sugar']){
          const row=page.locator(`#mkCom tr:has([data-commodity-chart="${id}"])`);
          assert.match(await row.textContent(),/USD\/kg[\s\S]*Yahoo Finance[\s\S]*(daily close|delayed)/);
          assert.match(await row.locator('small a').getAttribute('href'),/^https:\/\//);
        }
        await page.selectOption('#commodityFilter','all');
      }
      await tablesFit();
      await page.waitForFunction(id=>document.getElementById(id).getBoundingClientRect().top<innerHeight,id);
      await fits();
    }
    await page.goto(new URL('#scenarios',base).href);
    await page.locator('#scCases .case').first().waitFor();
    if (width > 900) {
      const tabs = page.locator(".view:visible .analysis-tabs a");
      assert.equal(await tabs.count(), 7);
      await page.locator('.view:visible .analysis-tabs a[href="#scorecards"]').click();
      await page.waitForURL("**/#scorecards");
      await fits();
      await page.locator('.view:visible .analysis-tabs:has([href="#scorecards"][aria-current="page"]) a[href="#scenarios"]').click();
      await page.waitForURL("**/#scenarios");
    } else {
      const section = page.locator(".view:visible .analysis-nav select");
      assert.equal(await section.locator("option").count(), 7);
      await section.selectOption("scorecards");
      await page.waitForURL("**/#scorecards");
      await fits();
      await section.selectOption("scenarios");
      await page.waitForURL("**/#scenarios");
    }
    await page.click("#scExtraCard summary");
    await page.waitForSelector("#scExtra table");
    await fits();
    await page.click("#scExtraCard summary");
    assert.match(await page.locator('#scDate').textContent(),/Assessed.*\d/);
    if(width<900){
      await page.locator('#scJump button').last().click();
      assert.equal(await page.locator('#scCases .case:last-child:focus').count(),1);
    }
    await page.locator('#scCases .case-more > summary').first().click();
    assert.ok(await page.locator('#scCases .case-more[open] .sp li').count());
    await fits();
    assert.deepEqual(errors,[]);
    console.log('Passed',width);
    await page.close();
  }
  // The chart, observation table and export must use the same reference
  // month. November is 31 days from October and 92 from August.
  {
    const chart=await browser.newPage();
    await chart.clock.setFixedTime(new Date("2026-12-21T10:00:00Z"));
    await chart.route(url=>url.origin!==base.origin,r=>r.abort());
    await chart.route('**/data/commodities.json*',r=>r.fulfill({json:{version:1,series:[
      {id:"coffee",title:"Coffee",frequency:"Monthly",unit:"USD/kg",observations:[
        ["2025-11-01",9.05],["2026-01-01",8.02],["2026-08-01",7.97],["2026-09-01",7.26],
        ["2026-10-01",7.40],["2026-11-01",7.05]
      ]},
      {id:"brent",title:"Brent",frequency:"Daily",unit:"USD/bbl",observations:[
        ["2026-10-01",70],["2026-10-02",77],["2026-11-01",80]
      ]}
    ]}}));
    await chart.goto(new URL("#markets/chart/coffee",base).href);
    const basis=chart.locator("#marketChartBasis");
    await basis.waitFor();
    assert.match(await basis.innerText(),/Last observation Nov 2026.*Jan 2026/);
    await chart.selectOption("#marketChartScale","change");
    for(const [range,month,move] of [["30","Oct 2026","-4.73"],["90","Aug 2026","-11.54"],["365","Nov 2025","-22.1"]]){
      await chart.selectOption("#marketChartRange",range);
      assert.ok((await basis.innerText()).includes(month));
      assert.equal(await chart.locator("#marketChartBody circle title").last().textContent(),"Nov 2026 · "+move);
    }
    await chart.selectOption("#marketChartRange","30");
    await chart.selectOption("#marketChartView","table");
    const cells=chart.locator(".market-chart-table tbody td");
    assert.deepEqual(await cells.allTextContents(),["Nov 2026","Coffee","-4.73","Oct 2026","Coffee","0"]);
    const [download]=await Promise.all([chart.waitForEvent("download"),chart.click("#marketChartCsv")]);
    const csv=await readFile(await download.path(),"utf8");
    assert.deepEqual(csv.trim().split("\n").slice(1),['"2026-10","Coffee","change","0.0000","",""','"2026-11","Coffee","change","-4.7297","",""']);
    await chart.selectOption("#marketChartRange","custom");
    await chart.fill("#marketChartStart","2026-09-01");
    await chart.fill("#marketChartEnd","2026-10-01");
    assert.deepEqual((await cells.allTextContents()).map(s=>s.replace("Sept ","Sep ")),["Oct 2026","Coffee","1.93","Sep 2026","Coffee","0"]);
    // Daily series keep the original 30-day window, starting on 2 October.
    await chart.goto(new URL("#markets/chart/brent",base).href);
    await chart.locator("#drawer #drTitle").filter({hasText:"Brent"}).waitFor();
    await chart.selectOption("#marketChartRange","30");
    await chart.selectOption("#marketChartView","table");
    assert.deepEqual(await cells.allTextContents(),["1 Nov 2026","Brent","80","2 Oct 2026","Brent","77"]);
    await chart.close();
  }
  // Every width between a phone and a wide screen keeps the last column on the panel, with the published files.
  for(const width of [600,768,840,1024,1200,1280,1366,1440]){
    const page=await browser.newPage({viewport:{width,height:900}});
    await page.route(url=>url.origin!==base.origin,r=>r.abort());
    for(const target of ['','/indices','/commodities','/breakevens']){
      await page.goto(new URL('#markets'+target,base).href);
      await page.locator(target==='/breakevens'?'#mkBreakeven .fiscal-country':target==='/indices'?'#mkIdx [data-equity-chart]':'#mkCom [data-commodity-chart]').first().waitFor();
      assert.deepEqual(await page.locator('.mkt:visible, .mk-be:visible').evaluateAll(nodes=>nodes.filter(n=>n.getBoundingClientRect().right>n.closest('.card').getBoundingClientRect().right+1).map(n=>n.id)),[],'tables fit '+(target||'the overview')+' at '+width);
    }
    await page.close();
  }
  // A title speaks for now: six weeks after the last update nothing on file can answer it.
  {
    const page=await browser.newPage();
    await page.clock.setFixedTime(new Date(Date.now()+42*864e5));
    await page.route(url=>url.origin!==base.origin,r=>r.abort());
    await page.goto(new URL('#markets',base).href);
    await page.locator('#mkCom [data-commodity-chart]').first().waitFor();
    assert.equal(await page.locator('#marketTitle').innerText(),'Markets');
    assert.doesNotMatch(await page.locator('#marketAlsoList').innerText(),/Brent/,'an old Brent price is not compared with the budgets');
    for(const [target,name] of [['indices','Indices'],['commodities','Commodities'],['breakevens','Fiscal'],['chokepoints','Shipping']]){
      await page.goto(new URL('#markets/'+target,base).href);
      await page.locator('#marketTitle').filter({hasText:name}).waitFor();
    }
    await page.locator('#cpLadder').filter({hasText:/unavailable|No strait assessment/i}).waitFor();
    await page.close();
  }
  // Source gaps must not turn a previous observation into a fresh price.
  const page=await browser.newPage();
  await page.route(url=>url.origin!==base.origin,r=>r.abort());
  await page.route('**/data/commodities.json*',r=>r.fulfill({json:{version:1,series:[
    {id:"coffee",title:"Coffee",frequency:"Monthly",unit:"USD/kg",status:"retained",observations:[["2020-01-01",1]]},
    {id:"cocoa",title:"Cocoa",frequency:"Monthly",unit:"USD/kg",observations:[]}
  ]}}));
  await page.goto(new URL('#markets/commodities',base).href);
  await page.selectOption('#commodityFilter','softs');
  await page.locator('#mkCom [data-commodity-chart=coffee]').waitFor();
  assert.match(await page.locator('#mkCom .mkt-now .age-badge').textContent(),/last check failed.*months old/);
  assert.equal(await page.locator('#mkCom td[colspan]').filter({hasText:"Unavailable"}).count(),2);
  await page.click('#mkCom [data-commodity-chart=coffee]');
  await page.selectOption("#marketChartRange","30");
  assert.match(await page.locator("#marketChartBasis").innerText(),/baseline unavailable/);
  await page.selectOption("#marketChartScale","change");
  assert.equal(await page.locator("#marketChartBody circle").count(),0);
  assert.ok(await page.locator("#marketChartCsv").isDisabled());
  await page.close();
} finally { await browser.close(); }
