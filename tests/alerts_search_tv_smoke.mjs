import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
const base=new URL(process.argv[2]||'http://localhost:8765/');
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
const tv=JSON.parse(readFileSync(new URL('../data/tv.json',import.meta.url)));
Object.assign(tv.channels['DW News'],{stale:true,video:'AAAAAAAAAAA',embeddable:true});
Object.assign(tv.channels['Al Jazeera English'],{video:'BBBBBBBBBBB',embeddable:true});
try{
  for(const width of [1440,390,320]){
    const page=await browser.newPage({viewport:{width,height:900}});
    page.setDefaultTimeout(12000);
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.route(url=>url.origin!==base.origin,r=>r.abort());
    await page.route('**/data/tv.json*',r=>r.fulfill({json:tv}));
    await page.addInitScript(()=>window.top===window&&localStorage.setItem("menaUserAlerts",JSON.stringify([
      {id:"missing",label:"Unavailable test",metric:"kpi:missing",op:">",value:0},
      {id:"active",label:"Threshold test",metric:"theatre:count5",op:">",value:-1}
    ])));
    const fits=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),page.url());
    await page.goto(new URL('#alerts',base).href);
    await page.waitForSelector('#alertList details');
    assert.ok(await page.locator('#alertList li').first().evaluate(el=>el.classList.contains('on')));
    assert.doesNotMatch(await page.locator('#alertList summary').first().innerText(),/T\d\d:/);
    await page.fill('#kwIn','Hormuz');
    await page.press('#kwIn','Enter');
    await page.selectOption('#afMetric','kw:Hormuz');
    const reports=Number((await page.innerText('#afCur')).split(' · ').at(-1).replaceAll(',',''));
    await page.selectOption('#afMetric','storykw:Hormuz');
    const stories=Number(await page.innerText('#kwList .pill'));
    assert.ok((await page.innerText('#afCur')).endsWith(String(stories)));
    assert.ok(stories<=reports,'a repeated report cannot add a new story');
    await page.selectOption('#alertFilter','missing');
    assert.equal(await page.locator('[data-alert-id=missing] .pill').innerText().then(v=>v.toLowerCase()),'no data');
    await fits();
    const search=async query=>{
      await page.keyboard.press('Control+k');
      await page.fill('#cmdIn',query);
    };
    await search('Threshold test');
    await page.press('#cmdIn','Enter');
    await page.waitForSelector('#alertList [data-rule=active][open]');
    await search('a');
    await page.selectOption('#cmdScope','Headlines');
    await page.click('#cmdMore');
    assert.ok(await page.locator('#cmdRes [role=option]').count()>40);
    await page.selectOption('#cmdScope','Live TV');
    await page.fill('#cmdIn','DW News');
    await page.press('#cmdIn','Enter');
    await page.waitForSelector('#tvQuery:visible');
    assert.equal(await page.inputValue('#tvQuery'),'DW News');
    assert.equal(await page.locator('#tvDir tbody tr:visible').count(),1);
    assert.match(await page.innerText('#tvDir tbody tr:visible'),/Unverified/);
    await page.click('[data-tv-slotplay="0"]');
    const player=await page.waitForSelector('#tvWallGrid iframe');
    await page.click('[data-tv-wallpick="DW News"]');
    assert.ok(await player.evaluate(el=>el.isConnected));
    assert.equal(await page.inputValue('[data-tv-slotsel="1"]'),'DW News');
    await page.click('#tvBrowse');
    await page.selectOption('#tvLanguage','Arabic');
    const langs=await page.locator('#tvDir tbody tr:visible td:first-of-type').allTextContents();
    assert.ok(langs.length&&langs.every(lang=>lang==='Arabic'));
    const labels=await page.locator('#tvDir tbody tr:visible .tv-slotname').allTextContents();
    assert.ok(labels.every(label=>!label.includes('English')), 'Arabic channels have no English group label');
    await fits();
    assert.deepEqual(errors,[]);
    await page.close();
    console.log('Alerts, search and TV passed at',width);
  }
}finally{await browser.close()}
