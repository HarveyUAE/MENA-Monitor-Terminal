import { chromium } from 'playwright';
import assert from 'node:assert/strict';

// Today's former "More panels": scenarios with their book impact, what to act on, and chokepoint and country risk
// sit on the page; the drawer and the panels that repeated the rest of Today are gone.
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
    assert.ok(await page.locator('#todayDesk').isHidden(),'no More panels drawer');
    for(const id of ['todayScen','todayImpl','todayRisk']){
      await page.locator('#'+id).scrollIntoViewIfNeeded();
      assert.ok(await page.locator('#'+id).isVisible(),id+' visible');
    }
    await page.locator('#scMini .scm').first().waitFor();
    assert.ok(await page.locator('#scMini .scm').count()>=1);
    await page.locator('#todayLadder li').first().waitFor();
    assert.ok(await page.locator('#rankMini .rrow:visible').count()<=8,'country risk keeps to the top eight');
    const item=page.locator('#soWhat li').first();
    if(await item.count()){await item.locator('span').nth(1).click();assert.ok(await item.evaluate(li=>li.classList.contains('open')),'an implication opens in full on click')}
    assert.equal(await page.locator('#todayEvents:visible, #todayMk:visible, #signals:visible, #monitorWireTitle:visible').count(),0,'repeated panels are not shown');
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    if(process.env.DESK_SHOTS)await page.screenshot({path:'/tmp/today'+width+'.png',fullPage:true});
    assert.deepEqual(errors,[]);
    console.log('Today panels passed at',width);
    await page.close();
  }
}finally{await browser.close()}
