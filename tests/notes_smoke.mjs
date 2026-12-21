import {chromium} from 'playwright';
import assert from 'node:assert/strict';

const base=new URL(process.argv[2]||'http://localhost:4173/');
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try{
  for(const width of [1440,390,320]){
    const page=await browser.newPage({viewport:{width,height:900}});
    page.setDefaultTimeout(12000);
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.addInitScript(()=>{
      if(window===top&&!localStorage.getItem('menaNotes'))localStorage.setItem('menaNotes',JSON.stringify([{ts:Date.now(),q:'Earlier question',a:'Earlier response'}]));
    });
    await page.route(url=>url.origin!==base.origin,r=>r.abort());
    await page.addInitScript(()=>Object.defineProperty(navigator,"clipboard",{value:{writeText:async text=>{window.copied=text}}}));
    let mode='answer';
    await page.route('**/ask',async route=>{
      if(mode==='pending')return;
      const data=route.request().postDataJSON();
      assert.ok(data.context.length<=60000);
      const body=mode==='answer'?'data: {"choices":[{"delta":{"content":"Saved test [1]"}}]}':'data: [DONE]';
      return route.fulfill({status:200,contentType:'text/event-stream',headers:{'Access-Control-Allow-Origin':base.origin},body});
    });
    await page.goto(new URL('#ask',base).href);
    await page.waitForFunction(()=>window.MenaChanges?.isReady());
    await page.click('#aNew');
    assert.ok(await page.isDisabled('#ago'));
    await page.selectOption('#presets','0');
    await page.press('#aq','Control+Enter');
    await page.waitForSelector('#aRefs li');
    const citation=await page.innerText('#aRefs li');
    const entry=await page.locator("#aRefs a").first().getAttribute("href");
    await page.click("#aCopy");
    assert.ok((await page.evaluate(()=>window.copied)).includes(entry));
    await page.click('#aSave');
    await page.reload();
    await page.fill('#noteQuery','Saved test');
    await page.click('#notes [data-note]');
    assert.equal(await page.innerText('#aRefs li'),citation);
    assert.equal(await page.locator("#aRefs a").first().getAttribute("href"),entry);
    await page.click("#aCopy");
    assert.ok((await page.evaluate(()=>window.copied)).includes(entry));
    await page.fill('#noteQuery','Earlier');
    await page.click('#notes [data-note]');
    assert.equal(await page.locator('#aRefs li').count(),0);
    assert.equal(await page.innerText('#aout'),'Earlier response');
    mode='pending';
    await page.click('#ago');
    await page.click('#aStop');
    assert.ok(await page.isEnabled('#ago'));
    mode='empty';
    await page.click('#ago');
    await page.waitForSelector('#astate:text("unavailable")');
    assert.ok(await page.isHidden('#aSave'));
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    assert.deepEqual(errors,[]);
    await page.close();
    console.log('Saved citations, cancellation and empty responses passed at',width);
  }
}finally{await browser.close()}
