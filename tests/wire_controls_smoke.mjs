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
    // Filters are URL-backed: they restore on reload and Back and Forward walk through them.
    await page.click('#newsBriefingMode');
    await page.click('#nReset').catch(()=>{});
    await page.waitForSelector('#feed .item');
    const url=()=>new URL(page.url()).hash;
    const open=async()=>{if(!await page.isVisible('#nq'))await page.click('#nfilToggle')}; // filters are collapsed on small screens
    await open();
    await page.selectOption('#nth','hormuz');
    await page.click('[data-tag=Energy]');
    assert.match(url(),/^#wires(\/stories)?\?theatre=hormuz&topic=Energy$/);
    await page.reload();
    await page.waitForSelector('#feed .item,#feed .empty');
    await open();
    assert.equal(await page.inputValue('#nth'),'hormuz');
    assert.equal(await page.getAttribute('[data-tag=Energy]','aria-pressed'),'true');
    assert.equal(await page.getAttribute('[data-region=hormuz]','aria-pressed'),'true');
    await page.goBack();
    assert.match(url(),/^#wires(\/stories)?\?theatre=hormuz$/);
    assert.equal(await page.getAttribute('[data-tag=Energy]','aria-pressed'),'false');
    assert.equal(await page.inputValue('#nth'),'hormuz');
    await page.goForward();
    assert.equal(await page.getAttribute('[data-tag=Energy]','aria-pressed'),'true');
    // Searching replaces the entry instead of adding one per keystroke.
    const depth=await page.evaluate(()=>history.length);
    await open();
    await page.fill('#nq','tanker');
    assert.equal(await page.evaluate(()=>history.length),depth);
    assert.match(url(),/q=tanker/);
    await page.goto(new URL('#wires?theatre=hormuz&topic=Energy&triage=unread',base).href);
    await open();
    assert.equal(await page.getAttribute('[data-triage=unread]','aria-pressed'),'true');
    assert.equal(await page.inputValue('#nth'),'hormuz');
    // Everything is a triage filter: it does not flip the view to Headlines, and the mode does not reset triage.
    await page.goto(new URL('#wires',base).href);
    await page.waitForSelector('#feed .item');
    await open();
    await page.click('[data-triage=all]');
    assert.equal(await page.getAttribute('#newsBriefingMode','aria-pressed'),'true');
    assert.notEqual(await page.getAttribute('#feed','data-news-mode'),'live');
    await page.click('#newsHeadlineMode');
    assert.equal(await page.getAttribute('[data-triage=all]','aria-pressed'),'true');
    assert.equal(await page.getAttribute('#feed','data-news-mode'),'live');
    await page.click('#newsBriefingMode');
    assert.equal(await page.getAttribute('[data-triage=all]','aria-pressed'),'true');
    await page.goBack();
    assert.equal(await page.getAttribute('#feed','data-news-mode'),'live');
    // Saving a story patches its row: the list is not repainted and the Today panels are left alone.
    await page.goto(new URL('#wires/wire',base).href);
    await page.waitForSelector('#feed .item [data-save]',{state:'attached'});
    await page.evaluate(()=>{
      window.__feedMutations=0;window.__todayRenders=0;
      new MutationObserver(m=>{window.__feedMutations+=m.length}).observe(document.getElementById('feed'),{childList:true});
      new MutationObserver(m=>{window.__todayRenders+=m.length}).observe(document.getElementById('topNews'),{childList:true});
    });
    const star=page.locator('#feed .item [data-save]').first();
    await star.evaluate(button=>button.click());
    assert.equal(await star.getAttribute('aria-pressed'),'true');
    assert.equal(await page.evaluate(()=>window.__feedMutations),0);
    assert.equal(await page.evaluate(()=>window.__todayRenders),0);
    // Opening a story marks it read in place: at most two list mutations, and the Today panels stay untouched.
    const quick=page.locator('#feed .item .wire-coverage').first();
    if(await quick.count()){
      await quick.evaluate(button=>button.click());
      await page.waitForSelector('#drawer .story-reader');
      assert.ok(await page.evaluate(()=>window.__feedMutations)<=2);
      assert.equal(await page.evaluate(()=>window.__todayRenders),0);
      assert.equal(await page.locator('#feed .item.read').count(),1);
    }
    assert.deepEqual(errors,[]);
    console.log('Wire controls passed at',width);
    await page.close();
  }
}finally{await browser.close()}
