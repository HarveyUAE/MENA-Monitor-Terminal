import {chromium} from 'playwright';
import assert from 'node:assert/strict';

const base=new URL(process.argv[2]||'http://localhost:8841/');
const browser=await chromium.launch(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{});
const routes=['#theatres','#theatres/hormuz','#theatres/redsea','#theatres/iran','#theatres/levant','#theatres/horn','#theatres/hormuz/background'];
async function open(width,hash,init){
  const page=await browser.newPage({viewport:{width,height:900},timezoneId:'Asia/Dubai'});
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.route(u=>u.origin!==base.origin,r=>r.abort());
  if(init)await page.addInitScript(init);
  await page.goto(new URL(hash,base).href);
  return {page,errors};
}
try{
  for(const width of [1440,390]){
    for(const hash of routes){
      const {page,errors}=await open(width,hash);
      if(hash==='#theatres')await page.waitForSelector('#thGrid a.theatre-name');
      else{
        await page.waitForSelector('.desk-head h1');
        if(hash.endsWith('/background'))assert.ok(await page.locator('.pane-bg').isVisible(),'background pane visible');
      }
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),`no horizontal overflow ${hash} @${width}`);
      assert.deepEqual(errors,[],`${hash} @${width}`);
      await page.close();
    }
    console.log('routes ok',width);
  }
  /* header, timeline, filters, modules (desktop) */
  {
    const {page,errors}=await open(1440,'#theatres/hormuz');
    await page.waitForSelector('.desk-row');
    assert.match(await page.locator('.desk-head h1').innerText(),/Hormuz/);
    assert.equal(await page.locator('.desk-head .badge').count(),1,'exactly one level badge');
    assert.ok(await page.locator('.desk-row').count()>=5,'hormuz timeline rows');
    const all=await page.locator('.desk-row').count();
    for(const [f,type] of [['wire','wire'],['osint','osint'],['official','official'],['levels','level']]){
      const b=page.locator(`[data-filter=${f}]`);
      if(!await b.count())continue;
      await b.click();
      const types=await page.locator('.desk-row').evaluateAll(r=>[...new Set(r.map(x=>x.dataset.type))]);
      assert.ok(types.every(t=>f==='levels'?['level','scen'].includes(t):t===type),`filter ${f}: ${types}`);
    }
    await page.click('[data-filter=all]');
    assert.equal(await page.locator('.desk-row').count(),all);
    for(const m of await page.locator('.desk-mod').all())assert.ok(await m.locator('li, details').count()>0,'module is never empty');
    assert.ok(await page.locator('.mod-markets').count()===1&&await page.locator('.mod-scen').count()===1,'hormuz fills markets and scenarios');
    assert.deepEqual(errors,[]);
    await page.close();
  }
  /* degrade: horn has a short timeline and no markets/scenarios modules */
  {
    const {page}=await open(1440,'#theatres/horn');
    await page.waitForSelector('.desk-head h1');
    assert.equal(await page.locator('.mod-scen, .mod-markets').count(),0,'hidden modules are absent');
    assert.equal(await page.locator('.desk-mod:empty, .desk-kv:empty, .desk-cal:empty').count(),0);
    await page.close();
  }
  /* last-visit dots */
  {
    const {page}=await open(1440,'#theatres/hormuz');
    await page.waitForSelector('.desk-row');
    assert.equal(await page.locator('.desk-row.is-new').count(),0,'no dots on first visit');
    assert.equal(await page.locator('[data-since]').count(),0);
    assert.equal(await page.evaluate(()=>localStorage.getItem('menaDeskSeen.hormuz')),null,'not stored on first render');
    await page.close();
    const a=await open(1440,'#theatres/hormuz',`localStorage.setItem('menaDeskSeen.hormuz',JSON.stringify({at:Date.now()-36e5*12,sp:0}));window.MENA_DESK_SEEN_MS=600`);
    await a.page.waitForSelector('.desk-row');
    assert.ok(await a.page.locator('.desk-row.is-new').count()>0,'dots for rows newer than last visit');
    assert.match(await a.page.locator('[data-since]').innerText(),/since your last visit\s+\+\d+/i);
    const before=await a.page.evaluate(()=>JSON.parse(localStorage.getItem('menaDeskSeen.hormuz')).at);
    await a.page.waitForFunction(b=>JSON.parse(localStorage.getItem('menaDeskSeen.hormuz')).at>b,before,{timeout:5000});
    await a.page.close();
  }
  /* index links, back and Escape */
  {
    const {page}=await open(1440,'#theatres');
    await page.waitForSelector('#thGrid a.theatre-name');
    await page.locator('#thGrid .th-open').first().click();
    await page.waitForSelector('.desk-head h1');
    assert.ok(await page.evaluate(()=>/^#theatres\/\w+$/.test(location.hash)&&!document.getElementById('theatreIndex').offsetParent));
    assert.equal(await page.locator('dialog[open]').count(),0,'no drawer');
    await page.goBack();
    await page.waitForSelector('#thGrid a.theatre-name',{state:'visible'});
    assert.equal(await page.evaluate(()=>location.hash),'#theatres');
    await page.goto(new URL('#theatres/levant',base).href);
    await page.waitForSelector('.desk-head h1');
    await page.keyboard.press('Escape');
    await page.waitForSelector('#thGrid a.theatre-name',{state:'visible'});
    assert.equal(await page.evaluate(()=>location.hash),'#theatres');
    await page.close();
  }
  console.log('desk smoke ok');
}finally{await browser.close()}
