import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';

const base=new URL(process.argv[2]||'http://localhost:8765/');
const browser=await chromium.launch(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{});
const desk=JSON.parse(readFileSync(new URL('../data/desk.json',import.meta.url)));
const score=Object.fromEntries(desk.cols.scorecards).latest;
score.asOf='27 Nov 2026';
score.history=[{d:'2026-11-27',o:{KW:1,BH:1}}];
try{
  for(const width of [1440,390,320]){
    const page=await browser.newPage({viewport:{width,height:900},timezoneId:'Asia/Dubai'});
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.route(url=>url.origin!==base.origin,r=>r.abort());
    await page.route('**/data/desk.json*',r=>r.fulfill({json:desk}));
    const fits=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),page.url());
    await page.goto(new URL('#scorecards',base).href);
    await page.waitForSelector("#heat tbody tr");
    if(width<760)assert.ok(await page.locator("#heat").evaluate(e=>e.clientWidth<=e.parentElement.clientWidth));
    await page.selectOption('#heatDimension','energy');
    assert.equal(await page.locator('#heat th').nth(2).innerText().then(t=>t.toLowerCase()),'energy');
    await fits();
    const expected=[];
    for(const id of ['KW','BH']){
      const check=page.locator('#heat [data-cmp="'+id+'"]');
      await check.check();
      expected.push(await check.locator('xpath=ancestor::tr').locator('.ov').innerText());
    }
    await page.click('#jumpCompare');
    await page.waitForSelector('#cmpT:focus');
    await page.click('#cmpEconomy');
    await page.waitForURL('**/#countries/compare/KW,BH');
    const selected=page.locator('#cty [data-goc]');
    await page.waitForSelector('#cty [data-goc=BH]');
    assert.deepEqual(await selected.evaluateAll(items=>items.map(el=>el.dataset.goc)),['KW','BH']);
    assert.equal(await page.inputValue('#countryMode'),'economy');
    await fits();
    await page.reload();
    await page.waitForSelector('#cty [data-goc=BH]');
    assert.equal(await selected.count(),2);
    await page.click('#allCountries');
    await page.waitForURL('**/#countries');
    // The hash changes before the country table re-renders; wait for the render rather than reading mid-update.
    await page.waitForFunction(()=>document.querySelectorAll('#cty [data-goc]').length===20,null,{timeout:5000}).catch(()=>{});
    assert.equal(await selected.count(),20);
    await page.goto(new URL('#scorecards',base).href);
    await page.click('#toExposure');
    await page.waitForSelector('.ex-table tbody tr');
    assert.deepEqual(await page.locator('.ex-table td.n').allInnerTexts(),expected);
    assert.equal(await page.locator('.ex-change').count(),0);
    await fits();
    assert.ok(await page.locator('.ex-scroll').evaluate(e=>e.scrollWidth<=e.clientWidth+1));
    await page.reload();
    await page.waitForSelector('.ex-table tbody tr');
    assert.deepEqual(await page.locator('.ex-table td.n').allInnerTexts(),expected);
    await page.click('[data-ex-act=gcc]');
    assert.equal(await page.locator('.ex-table tbody tr').count(),6);
    await page.goto(new URL('#theatres',base).href);
    await page.click('#theatreFilters [data-scope=high]');
    await page.waitForSelector('#thGrid .badge');
    assert.ok((await page.locator('#thGrid .badge').allInnerTexts()).every(t=>/^[45]/.test(t)));
    await fits();
    assert.ok(await page.locator('#thGrid .scroll').evaluate(e=>e.scrollWidth<=e.clientWidth+1));
    await page.locator('.th-more').first().click();
    assert.equal(await page.locator('.th-now.open').count(),1);
    await page.locator('.theatre-name').first().press('Enter');
    await page.waitForSelector('.desk-head h1');
    assert.match(await page.evaluate(()=>location.hash),/^#theatres\/\w+$/);
    assert.deepEqual(errors,[]);
    await page.close();
    console.log('Passed',width);
  }
} finally {await browser.close()}
