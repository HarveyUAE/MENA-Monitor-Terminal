import {openPanel} from './lib/today_panels.mjs';
import {withIndexCloses} from './equity_fixture.mjs';
import { chromium } from 'playwright';
import assert from 'node:assert/strict';

// Every panel is one tab away. Today's former "More panels": scenarios with their book impact, Live TV, the Gulf market monitor, what to act on,
// and chokepoint and country risk sit on the page; the drawer and the panels that repeated the rest of Today are gone.
const base=new URL(process.argv[2]||'http://localhost:4173/');
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try{
  for(const width of [1440,390,320]){
    const page=await browser.newPage({viewport:{width,height:820},deviceScaleFactor:0.65});
    await page.clock.setFixedTime(new Date("2026-12-21T20:00:00Z"));   // the day of the index closes; the feed may be newer
    await withIndexCloses(page);
  // Lower panels start folded on a phone. These checks read their contents, so open them as a returning reader would.
  await page.addInitScript(() => { try { localStorage.setItem('menaTodayOpen.v1', JSON.stringify(["#todayInsightsPulse","#todayImpl","#todayChokeFreight","#todayBreakevens",".pulse-impact","#todayRisk",".today-briefing"])); } catch { /* blank frame */ } });
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.route(u=>u.origin!==base.origin,r=>r.abort());
    await page.goto(base.href);
    await page.waitForSelector('#gnStates li');
    assert.equal(await page.locator('.terminal-brand').innerText(),'MENA Monitor');
    assert.ok(await page.locator('#todayDesk').isHidden(),'no More panels drawer');
    for(const [tab,id] of [['','gnNext'],['theatres','todayMkt'],['brief','todayImpl'],['indicators','watchBroadcastCard'],['indicators','todayRisk']]){
      if(tab)await openPanel(page,tab);
      await page.locator('#'+id).scrollIntoViewIfNeeded();
      assert.ok(await page.locator('#'+id).isVisible(),id+' visible');
    }
    await page.locator('#gnNext .gn-out li').first().waitFor();
    assert.ok(await page.locator('#gnNext .gn-out li').count()>=3);
    await page.locator('#todayLadder li').first().waitFor();
    assert.ok(await page.locator('#rankMini .rrow:visible').count()<=8,'country risk keeps to the top eight');
    // Gulf markets: one row per index with its close and its move on the previous close.
    await page.locator('#todayIdx tbody tr th').first().waitFor();
    assert.ok(await page.locator('#todayIdx tbody tr').count()>=3,'Gulf markets lists the index closes');
    // An index that has missed more than one trading session is left out rather than shown stale.
    const dates=await page.$$eval('#todayIdx tbody tr td:last-child',tds=>tds.map(td=>td.textContent.trim()));
    const ages=dates.map(d=>Date.parse(d+' 2026'));
    assert.ok(Math.max(...ages)-Math.min(...ages)<=3*864e5,'no stale index rows ('+dates.join(', ')+')');
    // Country risk shows each score's move since the previous assessment.
    assert.ok(await page.locator('#rankMini .rk-d').count()>=8,'country risk rows carry their change');
    // Live TV: one click switches the autoplaying player.
    const chip=page.locator('#watchBroadcastCard .tv-quick [data-tv-pick][aria-pressed="false"]').first();
    await chip.waitFor();
    const pick=await chip.getAttribute('data-tv-pick');
    await chip.click();
    assert.equal(await page.evaluate(()=>window.MenaTV.state().channel),pick,'a channel chip switches the player');
    assert.equal(await page.locator('#watchBroadcastCard :is(iframe,video)').count(),1,'one active player');
    await openPanel(page,'brief');
    const item=page.locator('#soWhat li').first();
    if(await item.locator('summary').count()){
      assert.ok(await item.locator('details p').isHidden(),'automated wording stays collapsed');
      assert.ok(await item.locator('small').isVisible(),'source visible before expanding');
      await item.locator('summary').click();
      assert.ok(await item.locator('details p').isVisible(),'note opens in full');
    }
    assert.equal(await page.locator('#todayEvents:visible, #todayMk:visible, #signals:visible, #monitorWireTitle:visible, .today-questions').count(),0,'repeated panels are not shown');
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    if(process.env.DESK_SHOTS)await page.screenshot({path:'/tmp/today'+width+'.png',fullPage:true});
    assert.deepEqual(errors,[]);
    console.log('Today panels passed at',width);
    await page.close();
  }
}finally{await browser.close()}
