import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {routeNewsFixtures,throttle} from './lib/news_fixtures.mjs';

const base=new URL(process.argv[2]||'http://localhost:8765/');
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
// Controls a reader can see and operate in the News view (links, buttons, fields), excluding the story rows themselves.
const CONTROLS='[data-view=wires] :is(a[href],button,input,select,textarea,summary)';
try{
  for(const width of [1440,820,390,320]){
    const page=await browser.newPage({viewport:{width,height:900}});
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await throttle(page);
    await routeNewsFixtures(page,base); // committed fixtures and a pinned clock, so facets and counts do not move with the day's data
    await page.goto(new URL('#overview',base).href);
    await page.locator('#gulf60').getByRole('link',{name:/All stories/}).click();
    await page.waitForSelector('#feed .sc');
    assert.equal(await page.getAttribute('[data-triage=all]','aria-pressed'),'true');
    const allMena=page.locator('#wireRegions [data-region=all]');
    assert.match(await allMena.locator('.rail-unread').getAttribute('title'),/unread Signal/);
    assert.match(await allMena.locator('b').getAttribute('title'),/reports/);
    await page.goto(new URL('#wires',base).href);
    await page.waitForSelector('#feed .sc');
    const fits=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),String(width));
    // The old per-view toggles, order switch, ticker and breadth filter are gone; one facet system replaced them.
    for(const gone of ['#breadthFilter','#nth','#vel','#showSummaries','#wireOrder','#tickerToggle','#wireTools','#nReset'])
      assert.equal(await page.locator(gone).count(),0,gone+' was removed');
    assert.equal(await page.locator('[data-view=wires] .section-nav').count(),0);
    // The controls on screen outside the story rows stay within budget (it was about 50 before the revamp).
    // The shared News navigation now includes Timeline. Keep the previous budget for everything else.
    const timeline=page.locator('[data-view=wires] .news-modes a[href="#situation"]');
    assert.equal(await timeline.count(),1);
    assert.ok(await timeline.isVisible());
    const controls=await page.evaluate(sel=>[...document.querySelectorAll(sel)].filter(el=>!el.closest('#feed')&&!el.closest('[hidden]')
      &&el.getClientRects().length&&getComputedStyle(el).visibility!=='hidden'
      &&el.getBoundingClientRect().left<innerWidth).length,CONTROLS); // phone chip rows scroll sideways; count what is on screen
    assert.ok(controls-1<=32,`${width}px shows ${controls} controls`);
    const theatre=async key=>{ // less busy theatres sit behind the rail's "more" toggle on wide screens
      if(!await page.isVisible(`[data-region=${key}]`))await page.click('.rail-more');
      await page.click(`[data-region=${key}]`);
    };
    const url=()=>new URL(page.url()).hash;
    const panel=async()=>{ // filters are collapsed behind one toggle
      if(!await page.isVisible('#ntag'))await page.click('#nfilToggle');
    };

    // Summarise sits in the Filters panel and fills the readout in place.
    await panel();
    await page.waitForFunction(()=>!document.getElementById('summarizePanel').disabled);
    await page.click('#summarizePanel');
    await page.waitForSelector('#panelReadout a');
    await fits();
    await page.click('#summarizePanel');
    assert.equal(await page.isVisible('#panelReadout'),false);

    // A theatre filter shows as an active chip with its timeline link, and one click clears it.
    await theatre('hormuz');
    await page.waitForSelector('#newsActive .news-chip');
    assert.equal(await page.getAttribute('#newsActive a[href^="#situation/hormuz"]','href'),'#situation/hormuz/7d');
    await fits();
    await page.click('#newsActive [data-clear=all]');
    assert.equal(await page.locator('#newsActive .news-chip').count(),0);

    // Filters are URL-backed: they restore on reload and Back and Forward walk through them.
    await page.waitForSelector('#feed .sc');
    await theatre('hormuz');
    await panel();
    await page.selectOption('#ntag','Energy');
    assert.match(url(),/^#wires(\/stories)?\?theatre=hormuz&topic=Energy$/);
    await page.reload();
    await page.waitForSelector('#feed .sc,#feed .empty');
    await panel();
    assert.equal(await page.inputValue('#ntag'),'Energy');
    assert.equal(await page.getAttribute('[data-region=hormuz]','aria-pressed'),'true');
    assert.equal(await page.locator('#newsActive .news-chip').count(),2);
    await page.goBack();
    assert.match(url(),/^#wires(\/stories)?\?theatre=hormuz$/);
    assert.equal(await page.inputValue('#ntag'),'All');
    await page.goForward();
    assert.equal(await page.inputValue('#ntag'),'Energy');
    // Removing one chip leaves the other filter in place.
    await page.click('#newsActive [data-clear=tag]');
    assert.match(url(),/^#wires(\/stories)?\?theatre=hormuz$/);
    // Searching replaces the entry instead of adding one per keystroke.
    const depth=await page.evaluate(()=>history.length);
    await page.fill('#nq','tanker');
    assert.equal(await page.evaluate(()=>history.length),depth);
    assert.match(url(),/q=tanker/);
    await page.goto(new URL('#wires?theatre=hormuz&topic=Energy&triage=unread',base).href);
    await page.waitForSelector('[data-triage=unread]');
    assert.equal(await page.getAttribute('[data-triage=unread]','aria-pressed'),'true');
    await panel();
    assert.equal(await page.inputValue('#ntag'),'Energy');

    // Everything is a triage filter: it does not flip the view to Wire, and the mode does not reset triage.
    await page.goto(new URL('#wires',base).href);
    await page.waitForSelector('#feed .sc');
    await page.click('[data-triage=all]');
    assert.equal(await page.getAttribute('#newsBriefingMode','aria-pressed'),'true');
    assert.notEqual(await page.getAttribute('#feed','data-news-mode'),'live');
    await page.click('#newsHeadlineMode');
    assert.equal(await page.getAttribute('[data-triage=all]','aria-pressed'),'true');
    assert.equal(await page.getAttribute('#feed','data-news-mode'),'live');
    await page.waitForSelector('#feed[data-news-mode=live] .sc');
    await fits();
    await page.click('#newsBriefingMode');
    assert.equal(await page.getAttribute('[data-triage=all]','aria-pressed'),'true');
    await page.goBack();
    assert.equal(await page.getAttribute('#feed','data-news-mode'),'live');
    // The Wire never repeats a story: one row per cluster.
    const keys=await page.$$eval('#feed .sc[data-news-key]',rows=>rows.map(r=>r.dataset.newsKey));
    assert.equal(new Set(keys).size,keys.length,'Wire rows are unique');
    const titles=await page.$$eval('#feed .sc .sc-title',a=>a.map(x=>x.textContent.trim().toLowerCase()));
    assert.equal(new Set(titles).size,titles.length,'Wire headlines are unique');

    // Saving a story patches its row: the list is not repainted and the Today panels are left alone.
    await page.goto(new URL('#wires/wire',base).href);
    await page.waitForSelector('#feed .sc [data-save]',{state:'attached'});
    await page.evaluate(()=>{
      window.__feedMutations=0;window.__todayRenders=0;
      new MutationObserver(m=>{window.__feedMutations+=m.length}).observe(document.getElementById('feed'),{childList:true});
      new MutationObserver(m=>{window.__todayRenders+=m.length}).observe(document.getElementById('todayLead'),{childList:true});
    });
    const star=page.locator('#feed .sc [data-save]').first();
    await star.evaluate(button=>button.click());
    assert.equal(await star.getAttribute('aria-pressed'),'true');
    assert.equal(await page.evaluate(()=>window.__feedMutations),0);
    assert.equal(await page.evaluate(()=>window.__todayRenders),0);
    // Opening a story marks it read in place: at most two list mutations, and the Today panels stay untouched.
    const quick=page.locator('#feed .sc .sc-read').first();
    if(await quick.count()){
      await quick.evaluate(button=>button.click());
      await page.waitForSelector('#storyReader .rd');
      assert.ok(await page.evaluate(()=>window.__feedMutations)<=2);
      assert.equal(await page.evaluate(()=>window.__todayRenders),0);
      assert.equal(await page.locator('#feed .sc.read').count(),1);
    }
    assert.deepEqual(errors,[]);
    console.log('Wire controls passed at',width);
    await page.close();
  }
}finally{await browser.close()}
