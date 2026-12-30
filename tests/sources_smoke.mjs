import { chromium } from 'playwright';
import assert from 'node:assert/strict';
const base=new URL(process.argv[2]||'http://localhost:4173/');
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try{
  for(const width of [1440,390,320]){
    const page=await browser.newPage({viewport:{width,height:900}});
    page.setDefaultTimeout(12000);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.route(url=>url.origin!==base.origin,r=>r.abort());
    const fits=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),page.url());
    await page.goto(new URL('#method',base).href);
    await page.waitForSelector('#lvdefs');
    const nav=page.locator('[data-view=method] nav');
    await nav.locator('[href="#method/sources"]').click();
    await page.fill('#sq','reuters.com');
    assert.equal(await page.locator('#srcs a').count(),1);
    await page.selectOption('#sourceGroup',{index:2});
    await page.waitForSelector('#srcs .empty');
    await page.click('#sourceReset');
    assert.ok(await page.locator('#srcs a').count()>30);
    await fits();
    await nav.locator('[href="#method/freshness"]').click();
    await page.waitForSelector('#dataUpdateRows a[href="#signals"]');
    await page.waitForSelector('#dataUpdateRows tr:has-text("Week ending")');
    await page.waitForSelector('#feedCard',{state:'hidden'});   // the audit was last made on 19 December, and an old one is not shown
    await fits();
    await nav.locator('[href="#method/about"]').click();
    await page.waitForSelector('#aboutCard');
    await nav.locator('[href="trust/"]').click();
    await page.waitForSelector('#events details');
    await page.selectOption('#family','Single family');
    assert.ok(await page.locator('#events details:visible').count()>0);
    assert.equal(await page.locator('#events details[data-label="Multiple families"]:visible').count(),0);
    await page.fill('#query','xyznotfoundxyz');
    await page.waitForSelector('#result:text("No matching")');
    await page.click('button[type=reset]');
    await page.waitForSelector('#events details:visible');
    await fits();
    await page.goto(new URL('#sources/chokepoints',base).href);
    await page.waitForSelector('#marketChokepoints .cprow');
    assert.deepEqual(errors,[]);
    await page.close();
    console.log('Sources passed at',width);
  }
}finally{await browser.close()}
