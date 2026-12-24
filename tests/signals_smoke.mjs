import {chromium} from 'playwright';
import assert from 'node:assert/strict';

const base = new URL(process.argv[2]||'http://localhost:8765/');
const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
const now = Date.now(), time = hours=>new Date(now-hours*3600000).toISOString();
const snapshot = {
  sources:[
    {id:'unocha.org',name:'UN OCHA',home:'https://bsky.app/profile/unocha.org',kind:'social',ok:true,checked:time(0)},
    {id:'un',name:'UN News',home:'https://news.un.org/',kind:'web',ok:false,checked:time(5)}
  ],
  items:[
    {source:'unocha.org',title:'Regional food prices',areas:['Gulf'],at:time(2),url:'https://bsky.app/profile/test/post/1'},
    {source:'un',title:'<b>Lebanon</b> update',areas:['Levant & Iraq'],at:time(8),url:'https://fake.example/'},
    {source:'un',title:'Expired',areas:['Gulf'],at:time(400),url:'https://news.un.org/old'}
  ]
};
try {
  for(const width of [1440,390,320]){
    const page=await browser.newPage({viewport:{width,height:860}});
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.route(u=>u.origin!==base.origin,r=>r.abort());
    let down=true;
    await page.route("**/data/portwatch.json*",r=>r.fulfill({json:{through:"2026-11-20",checked:time(0),ok:false,oilOut:{current:1107499,tankers:8,through:time(30).slice(0,10)},babCrossings:{current:373,through:time(24*9).slice(0,10)},crossings:{current:162,prior:208,through:time(30).slice(0,10),day:{total:30,inbound:13,outbound:17,to:time(.3)}},rows:[{name:"Suez Canal",prior:0,current:14},{name:"Strait of Hormuz",prior:15,current:18}]}}));
    await page.route('**/data/signals.json*',r=>down?r.abort():r.fulfill({json:snapshot}));
    await page.goto(new URL('#signals',base).href);
    await page.click('#osHealth button',{trial:true});
    down=false;
    await page.click('#osHealth button');
    await page.waitForSelector('#osRows li');
    await page.waitForSelector(".os-side .portwatch tbody tr");
    assert.match(await page.innerText(".os-side .portwatch"),/Last available/);
    assert.deepEqual(await page.locator(".os-side .portwatch tbody td:last-child").allTextContents(),["—","+20.0%"]);
    const [wide,oil,...rest]=await page.locator(".os-side .portwatch .pw-wide").allInnerTexts();
    assert.match(oil,/^Oil out through Hormuz, a low estimate: 1\.1 million barrels a day in the 7 days to .*each of the 8 tankers found to have left as 95% full.*signal off/);
    // Every line carries its own credit: it can be there when the crossings above it are not.
    assert.equal(await page.locator(".os-side .portwatch .pw-wide").nth(1).locator('a[href="https://hormuz.data-tracking.net/"]').count(),1);
    assert.deepEqual(await page.evaluate(day=>{const f=MenaTodayHub.pure.trackerLines,at=n=>new Date(Date.now()+n*864e5).toISOString().slice(0,10);
      return [f({babCrossings:{current:373,through:at(-1)}}).length,f({babCrossings:{current:-1,through:at(-1)}}).length,f({babCrossings:{current:373,through:at(3)}}).length,f({oilOut:{current:5,tankers:"<b>",through:at(-1)}}).length,f(null).length]}),[1,0,0,0,0]);
    assert.equal(rest.length,0,"a Bab el-Mandeb count nine days old is not shown");
    assert.match(wide,/162 crossings in the 7 days to .* and 30 found in the last 24 hours \(13 in, 17 out\)/);
    assert.match(wide,/not comparable with the table/);
    /* The list re-renders after a route change: wait (up to 5s) for it to settle on n rows, then assert it. */
    const count=async n=>{await page.waitForFunction(n=>document.querySelectorAll('#osRows li').length===n,n,{timeout:5000}).catch(()=>{});assert.equal(await page.locator('#osRows li').count(),n)};
    const fits=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    await count(2);
    assert.match(await page.title(),/Open sources · MENA Monitor$/);
    assert.equal(await page.locator('#osRows a').count(),1);
    assert.equal(await page.locator('#osRows b').count(),0);
    assert.match(await page.innerText('#osHealth'),/1 of 2/);
    assert.match(await page.innerText('#osRows'),/Last available/);
    await fits();
    await page.selectOption('#osTypes','social');
    await count(1);
    await page.fill('#osSearch','food');
    await page.waitForURL(/q=food/, {timeout:5000});
    await page.reload();
    await page.waitForSelector('#osRows a');
    await count(1);
    await page.click('#osReset');
    await page.selectOption('#osArea','Levant & Iraq');
    await count(1);
    assert.match(await page.innerText('#osRows'),/Lebanon/);
    if(width<800) await page.click('#osJump');
    await page.click('[data-source="unocha.org"]');
    await page.waitForSelector('#osRows a');
    await fits();
    await page.click('[data-news-return=stories]');
    await page.waitForSelector('#feed .sc');
    await page.waitForSelector('#newsPublic a[target=_blank]');
    assert.match(await page.innerText('#newsPublic'),/Bluesky lead/);
    assert.equal(await page.locator('#newsPublic a[target=_blank]').count(),1);
    assert.equal(await page.locator('#newsPublic b').count(),0);
    await page.click('#newsHeadlineMode');
    assert.equal(await page.locator('#newsPublic').count(),0);
    await page.click('[data-view=wires] .news-modes a[href="#signals"]');
    await count(2);
    assert.match(await page.title(),/Open sources · MENA Monitor$/);
    await page.goto(new URL("#markets/chokepoints",base).href);
    await page.waitForSelector("#chokepointDetails .portwatch tbody tr");
    await fits();
    await page.goto(new URL('#overview',base).href);
    await page.waitForSelector('#g60List h3 a');
    await fits();
    await page.click('#g60List h3 a');
    await page.waitForSelector('.rd-scorecard');
    await page.waitForSelector('.rd-links a[href^="#signals"]');
    const today = page.url();
    assert.equal(new URL(today).hash, "#overview");
    await page.click('.rd-links a[href^="#signals"]');
    await page.waitForSelector('#osRows li');
    await fits();
    await page.fill('#osSearch','food');
    await page.waitForURL(/q=food/);
    await page.click('#osBack');
    await page.waitForURL(today);
    await page.locator("#storyReader").waitFor({state:"hidden"});
    await page.waitForSelector('#g60List h3 a');
    assert.match(await page.title(),/Today · MENA Monitor$/);
    assert.deepEqual(errors,[]);
    console.log('Public sources, retry, filters, event links and layout passed at',width);
    await page.close();
  }
}finally{await browser.close()}
