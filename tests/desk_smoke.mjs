import { chromium } from 'playwright';
import assert from 'node:assert/strict';

const base=new URL(process.argv[2]||'http://localhost:4173/');
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try{
  for(const width of [1440,390,320]){
    const page=await browser.newPage({viewport:{width,height:820},deviceScaleFactor:0.65});
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.route(u=>u.origin!==base.origin,r=>r.abort());
    await page.goto(base.href);
    await page.waitForSelector('#g60List h3 a');
    assert.equal(await page.locator('.terminal-brand').innerText(),'MENA Monitor');
    await page.click('#todayDesk > summary');
    assert.equal(await page.locator('#deskSwitch button').count(),4);
    assert.equal(await page.locator('#deskSwitch [aria-pressed=true]').getAttribute('aria-controls'),'todayGrid');
    assert.ok(await page.locator('#todayGrid').isVisible());
    for(const id of ['deskMarkets','deskScenarios','myPanels','todayGrid','myPanels']){
      await page.click('#deskSwitch [aria-controls="'+id+'"]');
      await page.waitForSelector('#'+id);
      assert.equal(await page.locator('#todayDesk :is(#todayGrid,#deskMarkets,#deskScenarios,#myPanels):visible').count(),1);
      await page.locator('#todayDesk').evaluate(d=>d.scrollIntoView());
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      if(process.env.DESK_SHOTS)await page.screenshot({path:'/tmp/'+id+width+'.png'});
    }
    assert.equal(await page.locator('#ovgrid [data-pid]:visible').count(),3);
    await page.click('#layoutBtn');
    await page.selectOption('#addPanel','wire');
    await page.click('#doneLayout');
    await page.waitForSelector('#topNews');
    await page.reload();
    await page.click('#todayDesk > summary');
    await page.click('#deskSwitch [aria-controls=myPanels]');
    await page.waitForSelector('#topNews');
    assert.equal(await page.locator('#ovgrid [data-pid]:visible').count(),4);
    await page.click('#layoutBtn');
    await page.click('#resetLayout');
    await page.click('#doneLayout');
    assert.equal(await page.locator('#ovgrid [data-pid]:visible').count(),3);
    assert.deepEqual(errors,[]);
    console.log('Desk panels passed at',width);
    await page.close();
  }
}finally{await browser.close()}
