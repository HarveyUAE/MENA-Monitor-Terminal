import {chromium} from 'playwright';
import assert from 'node:assert/strict';

const base=new URL(process.argv[2]||'http://localhost:8765/');
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try{
  for(const width of [1440,820,390,320]){
    const page=await browser.newPage({viewport:{width,height:900}});
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.route(url=>url.origin!==base.origin,r=>r.abort());
    await page.goto(new URL('#wires',base).href);
    await page.waitForSelector('#feed .item');
    const fits=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),String(width));
    assert.equal(await page.isVisible('#breadthFilter'),false);
    assert.equal(await page.locator('[data-view=wires] .section-nav').count(),0);
    await page.click('#nfilToggle');
    await page.click('#tickerToggle');
    await page.waitForSelector('#wireTools[open]');
    await page.click('#tickerToggle');
    await page.waitForSelector('#wireTools',{state:'hidden'});
    await page.click('#summarizePanel');
    await page.waitForSelector('#panelReadout a');
    await fits();
    await page.click('#summarizePanel');
    assert.equal(await page.isVisible('#panelDigest'),false);

    await page.selectOption('#nth','hormuz');
    assert.equal(await page.getAttribute('#newsTimeline','href'),'#situation/hormuz/7d');
    await page.selectOption('#nth','all');
    await page.click('#showSummaries');
    assert.equal(await page.getAttribute('#showSummaries','aria-pressed'),'true');
    await page.click('#breadthFilter');
    await page.waitForSelector('#nReset');
    assert.equal(await page.textContent('#nfilToggle'),'Filters (1)');
    await fits();
    await page.click('#nReset');
    assert.equal(await page.getAttribute('#breadthFilter','aria-pressed'),'false');
    assert.equal(await page.textContent('#nfilToggle'),'Filters');
    await page.click('#newsHeadlineMode');
    await page.waitForSelector('#feed[data-news-mode=live] .item');
    await fits();
    assert.deepEqual(errors,[]);
    console.log('Wire controls passed at',width);
    await page.close();
  }
}finally{await browser.close()}
