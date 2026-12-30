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
    await page.route("**/data/portwatch.json*",r=>r.fulfill({json:{through:"2026-11-20",checked:time(0),ok:false,oilOut:{current:1107499,tankers:8,through:time(30).slice(0,10)},fujairah:{through:time(30).slice(0,10),current:1404475,loadings:7,prior:2909254,priorLoadings:12,usual:1200000,ships:[{name:"SESTREA",flag:"LR",barrels:1103847,left:time(30).slice(0,10),to:"IDBPN"},{name:"<b>LONG SAIL</b>",flag:"",barrels:1043460,left:time(50).slice(0,10),to:"AE FJR"},{name:"NO CARGO",flag:"LR",barrels:null,left:time(50).slice(0,10),to:""}]},babCrossings:{current:373,through:time(24*9).slice(0,10)},crossings:{current:162,prior:208,through:time(30).slice(0,10),day:{total:30,inbound:13,outbound:17,to:time(.3)}},ports:{through:time(24*8).slice(0,10),year:2025,rows:[{name:"Jebel Ali",group:"Inside Hormuz",current:39,prior:28,usual:177},{name:"<b>Yanbu</b>",group:"Red Sea",current:0,prior:0,usual:25},{name:"Bad",group:"Red Sea",current:null,prior:1,usual:2}]},rows:[{name:"Suez Canal",prior:0,current:14},{name:"Strait of Hormuz",prior:15,current:18}]}}));
    await page.route('**/data/signals.json*',r=>down?r.abort():r.fulfill({json:snapshot}));
    await page.goto(new URL('#signals',base).href);
    await page.click('#osHealth button',{trial:true});
    down=false;
    await page.click('#osHealth button');
    await page.waitForSelector('#osRows li');
    await page.waitForSelector(".os-side .portwatch tbody tr");
    assert.match(await page.innerText(".os-side .portwatch"),/Last available/);
    assert.deepEqual(await page.locator(".os-side .portwatch tbody td:last-child").allTextContents(),["—","+20.0%"]);
    const rows=await page.locator(".os-side .portwatch .ship-est > ul > li").allInnerTexts();
    assert.equal(rows.length,3,"a Bab el-Mandeb count nine days old is not shown");
    assert.match(rows[0],/small vessels included[^]*Last 24 hours: 30 \(13 in, 17 out\)[^]*162 a week/);
    assert.match(rows[1],/^Oil out through Hormuz, a low estimate[^]*8 tankers found to have left\. Most large tankers hide their signal[^]*1\.1m barrels a day/);
    assert.match(rows[2],/^Crude loaded at Fujairah, outside Hormuz[^]*7 tankers, against 12 the week before; the source gives 1\.2m as the 2025 average[^]*1\.4m barrels a day\s+down from 2\.9m/);
    const split=await page.locator(".os-side .portwatch .ship-est > ul > li b").evaluateAll(figures=>figures.flatMap(figure=>[...figure.firstChild.data.matchAll(/\S+/g)].filter(word=>{
      const range=document.createRange();range.setStart(figure.firstChild,word.index);range.setEnd(figure.firstChild,word.index+word[0].length);
      return new Set([...range.getClientRects()].map(box=>Math.round(box.top))).size>1}).map(word=>word[0])));
    assert.deepEqual(split,[],"no word of a figure is broken over two lines");
    const note=page.locator(".os-side .portwatch .ship-est-note");
    assert.match(await note.innerText(),/Not comparable with PortWatch or with total exports[^]*CC BY 4\.0/);
    assert.equal(await note.locator('a[href="https://hormuz.data-tracking.net/"]').count(),1);
    await page.click(".os-side .portwatch summary");
    assert.deepEqual((await page.locator(".os-side .portwatch details li").allInnerTexts()).map(t=>t.replace(/\s+/g," ")).map(t=>t.replace(/Left \d+ \w+/,"Left D")),
      ["SESTREA Liberia flag, bound for Indonesia. Left D. 1.1m barrels","<b>LONG SAIL</b> destination not updated. Left D. 1.0m barrels"]);
    // Nothing is shown for a missing, malformed, future or old figure, and each page gets only its own waters.
    assert.deepEqual(await page.evaluate(()=>{const f=(d,o)=>(MenaTodayHub.pure.trackerTable(d,o).match(/<li>/g)||[]).length,at=n=>new Date(Date.now()+n*864e5).toISOString().slice(0,10);
      const bab=(current,n)=>({babCrossings:{current,through:at(n)}});
      return [f(bab(373,-1)),f(bab(-1,-1)),f(bab(373,3)),f(bab(373,-9)),f({oilOut:{current:5,tankers:"<b>",through:at(-1)}}),f({gasOut:{current:5,through:at(-1)}}),f(null),f(bab(373,-1),{theatres:["hormuz"]}),f(bab(373,-1),{theatres:["redsea"]})]}),[1,0,0,0,0,0,0,0,1]);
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
    await page.locator("#chokepointDetails .pw-ports tbody tr").first().waitFor({state:"attached"});
    await page.locator("#chokepointDetails .pw-bypass tbody tr").first().waitFor({state:"attached"});
    // On a phone the later panels start closed.
    await page.locator('#chokepointDetails > [data-pf="closed"] .pf-btn').evaluateAll(folds=>folds.filter(fold=>fold.offsetWidth).forEach(fold=>fold.click()));
    const ports=page.locator('#marketChokepoints table[aria-label="Estimated weekly ship calls at ports"]').first();
    assert.deepEqual((await ports.locator("tr").allInnerTexts()).map(t=>t.replace(/\s+/g," ").trim().toLowerCase()),width<600?["port latest week share of usual","inside hormuz","jebel ali 39 22%","red sea","<b>yanbu</b> 0 0%"]:
      ["port latest week week before usual week in 2025 share of usual","inside hormuz","jebel ali 39 28 177 22%","red sea","<b>yanbu</b> 0 0 25 0%"]);
    assert.equal(await page.locator('.os-side table[aria-label="Estimated weekly ship calls at ports"]').count(),0);
    const ways=page.locator("#marketChokepoints .pw-bypass"); await ways.locator("tbody tr").first().waitFor();
    const routes=ways.locator("tbody tr:has(td)");
    assert.equal(await routes.count(),6);
    assert.match(await ways.innerText(),/must pass Hormuz first/);
    assert.equal(await routes.filter({hasNot:page.locator("a[href^='https://']")}).count(),0,"each route has a source");
    await fits();
    await page.goto(new URL('#overview',base).href);
    await page.waitForSelector('#gnChanges li > a');
    await fits();
    await page.click('#gnChanges li > a');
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
    await page.waitForSelector('#gnChanges li > a');
    assert.match(await page.title(),/Today · MENA Monitor$/);
    assert.deepEqual(errors,[]);
    console.log('Public sources, retry, filters, event links and layout passed at',width);
    await page.close();
  }
}finally{await browser.close()}
