import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import fs from 'node:fs';

// News layout budget at four widths: no horizontal overflow, enough stories in the first viewport, short mobile cards,
// every card text at 14px or more, and the severity, evidence, summary and impact chips present on first-screen cards.
// The data is a committed fixture (tests/fixtures/news-layout) so the story counts do not move with the day's headlines.
const fixture=name=>fs.readFileSync(new URL('./fixtures/news-layout/'+name,import.meta.url),'utf8');
const base=new URL(process.argv[2]||'http://localhost:8765/');
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try{
  for(const [width,height] of [[1440,900],[820,1000],[390,844],[320,700]]){
    const page=await browser.newPage({viewport:{width,height}});
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.clock.setFixedTime(new Date('2026-12-17T08:00:00Z')); // fixed clock: which stories are new since the last visit must not move with the day
    await page.route(url=>url.origin!==base.origin,r=>r.abort());
    for(const name of ['feed','news']) await page.route('**/data/'+name+'.json',r=>r.fulfill({contentType:'application/json',body:fixture(name+'.json')}));
    for(const route of ['#wires','#wires/wire']){
      await page.goto(new URL(route,base).href);
      await page.waitForSelector('#feed .sc');
      const label=`${width}px ${route}`;
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),label+' overflows horizontally');
      const rows=await page.$$eval('#feed .sc',(cards,vh)=>cards.map(card=>{
        const r=card.getBoundingClientRect();
        const small=[...card.querySelectorAll('*')].filter(el=>el.childNodes.length&&[...el.childNodes].some(n=>n.nodeType===3&&n.textContent.trim())
          &&el.getClientRects().length&&parseFloat(getComputedStyle(el).fontSize)<14&&getComputedStyle(el).clip==='auto').map(el=>el.className+':'+getComputedStyle(el).fontSize);
        return {top:r.top,height:r.height,inView:r.top<vh-40,small,
          sev:!!card.querySelector('.sc-top,.sc-sev'),ev:!!card.querySelector('.sc-ev'),sum:!!card.querySelector('.sc-sum'),chips:!!card.querySelector('.sc-chips .sc-chip')};
      }),height);
      const first=rows.filter(row=>row.inView);
      assert.deepEqual(rows.flatMap(row=>row.small).slice(0,3),[],label+' has text under 14px');
      if(route==='#wires'){
        const need=width>=1200?8:width<=340?2:width<=500?3:4;
        assert.ok(first.length>=need,`${label} shows ${first.length} stories, wanted ${need}`);
        for(const row of first.slice(0,need))
          assert.ok(row.sev&&row.ev&&row.chips,`${label}: first-screen card lacks severity, evidence or impact chips ${JSON.stringify(row)}`);
        // A story with no usable summary in the data shows none; most first-screen cards carry one.
        assert.ok(first.slice(0,need).filter(row=>row.sum).length>=Math.ceil(need*.6),label+' first-screen cards mostly lack a summary line');
        if(width<=500) for(const row of first.slice(0,3))
          assert.ok(row.height<=190,`${label} card is ${Math.round(row.height)}px tall`);
      }
    }
    assert.deepEqual(errors,[]);
    console.log('News layout passed at',width);
    await page.close();
  }
}finally{await browser.close()}
