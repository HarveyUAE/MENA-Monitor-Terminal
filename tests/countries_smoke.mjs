import {chromium} from 'playwright';
import assert from 'node:assert/strict';
const base=new URL(process.argv[2]||'http://localhost:8765/');
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try{
  for(const width of [1440,390,320]){
    const page=await browser.newPage({viewport:{width,height:900}});
    page.setDefaultTimeout(12000);
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.route(url=>url.origin!==base.origin,r=>r.abort());
    await page.goto(new URL('#countries',base).href);
    await page.waitForSelector('#cty [data-goc=KW]');
    await page.locator('#countryDates li').filter({hasText:'IMF Regional Economic Outlook'}).waitFor();
    // An importer has no breakeven, and an exporter without an estimate says so. Neither is a bare dash.
    assert.equal(await page.locator('#cty tr:has([data-goc=JO]) [data-l="Fiscal breakeven"]').textContent(),'Not applicable');
    assert.equal(await page.locator('#cty td').filter({hasText:/^—$/}).count(),0);
    await page.click('#blocs [data-b=GCC]');
    assert.equal(await page.locator('#cty tr').count(),6);
    await page.selectOption('#countrySort','risk');
    const risk=(await page.locator('#cty [data-goc]').allTextContents()).map(Number);
    assert.deepEqual(risk,[...risk].sort((a,b)=>b-a));
    await page.selectOption('#countryMode','economy');
    // Comparable figures: one source, one outlook, dated in the heading and linked below the table.
    assert.match(await page.locator('#countryHead').textContent(),/Inflation\d{4}, annual\s· IMF, \w+ \d{4}/);
    assert.match(await page.locator('#cty tr:has([data-goc=KW]) [data-l="Inflation"]').textContent(),/^[+−]?\d+\.\d%$/);
    assert.equal(await page.locator('#countryDates a[href*="imf.org/external/datamapper"]').count(),4);
    await page.fill('#countryQuery','KWD');
    assert.equal(await page.locator('#cty tr').count(),1);
    await page.waitForSelector('#cty [data-l="Profile date"]:not(:text("—"))');
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    await page.click('#cty [data-prof=KW]');
    await page.click('#profileFollow');
    assert.equal(await page.getAttribute('#profileFollow','aria-pressed'),'true');
    await page.selectOption('#profileJump',{label:'Economy'});
    await page.waitForSelector('#drB h3:focus:text("Economy")');
    await page.keyboard.press('Escape');
    await page.click('#countryReset');
    assert.equal(await page.locator('#cty tr').count(),20);
    assert.deepEqual(errors,[]);
    await page.close();
    console.log('Country comparison passed at',width);
  }
}finally{await browser.close()}
