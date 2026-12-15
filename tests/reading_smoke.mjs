import {chromium} from 'playwright';
import assert from 'node:assert/strict';

const base=new URL(process.argv[2]||'http://localhost:8765/');
const browser=await chromium.launch(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{});
try{
  for(const width of [1440,390,320]){
    const page=await browser.newPage({viewport:{width,height:900}});
    page.setDefaultTimeout(7000);
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.route(url=>url.origin!==base.origin,r=>r.abort());
    const fits=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),page.url());
    const go=hash=>page.goto(new URL(hash,base).href);
    await go('#brief');
    await page.waitForSelector('#briefEdition option:nth-child(2)',{state:'attached'});
    await fits();
    await page.selectOption('#briefJump',{index:1});
    await page.waitForSelector('#bBody h3:focus');
    await page.click('#briefSources');
    await page.waitForSelector('#bSrcCard h3:focus');
    const [archive]=await page.selectOption('#briefEdition',{index:1});
    await page.waitForFunction(date=>document.querySelector('#bDate').dateTime===date,archive.split('/')[1]);
    await go('#brief/missing');
    await page.waitForSelector('#briefNotice:text("Edition unavailable")');
    await go('#reports');
    await page.waitForSelector('#guideLibrary a[href^="#reports/theatre/"]');
    await fits();
    await page.fill('#librarySearch','zz-nonexistent-test');
    await page.waitForSelector('#libraryCount:text("No matching items")');
    await page.click('#resetLibrary');
    await page.selectOption('#libraryType','external');
    await page.waitForSelector('#researchLibrary');
    assert.ok(await page.isHidden('#guideLibrary'));
    await fits();
    await page.selectOption('#libraryType','reports');
    await page.waitForSelector('#publishedResearch');
    assert.ok(await page.isHidden('#guideLibraryTitle'));
    assert.ok(await page.isHidden('#researchLibrary'));
    await page.locator('#guideLibrary a:visible').first().click();
    await page.waitForSelector('#rbody .ttl');
    await fits();
    await go('#reports/missing');
    await page.waitForSelector('#rbody :text("Report unavailable")');
    assert.deepEqual(errors,[]);
    await page.close();
    console.log('Reading passed at',width);
  }
}finally{await browser.close()}
