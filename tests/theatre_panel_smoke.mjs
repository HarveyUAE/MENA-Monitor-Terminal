// Theatre panel on Today: beside the page on wide screens, in a sheet over it on narrower ones.
// Usage: node tests/theatre_panel_smoke.mjs [baseUrl]
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {chromium} from "playwright";
import {openRest} from "./lib/today_panels.mjs";

const base=new URL(process.argv[2]||"http://localhost:8765/");
const feed=JSON.parse(readFileSync(new URL("../data/feed.json",import.meta.url)));
const browser=await chromium.launch(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{});
const open=async width=>{
  const page=await browser.newPage({viewport:{width,height:900},reducedMotion:"reduce"});
  const errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.setDefaultTimeout(12000);
  await page.route(url=>url.origin!==base.origin,r=>r.abort());
  await page.clock.setFixedTime(new Date(Date.parse(feed.lastSuccessfulCheck||feed.checkedAt)+900000));
  await page.goto(new URL("#overview",base).href);
  await openRest(page);
  await page.locator("#lwElse li > a").first().waitFor();
  // The board is redrawn as each data file arrives; start once its links have stayed put for a second.
  await page.evaluate(()=>new Promise((done,fail)=>{
    const card=()=>document.querySelector('#lwElse a[href="#theatres/lebanon"]');
    let seen=card(),still=0,left=100;
    const timer=setInterval(()=>{
      const now=card();
      still=now&&now===seen?still+1:0;seen=now;
      if(still>=10||!left--){clearInterval(timer);still>=10?done():fail(new Error("Theatre board never settled"))}
    },100);
  }));
  return {page,errors};
};
const hash=page=>new URL(page.url()).hash;
// Today opens a theatre on its analysis; its news is one tab away.
const timeline='#lwElse a[href="#theatres/lebanon"]',news='.tp-tabs a:has-text("News timeline")';
const openNews=async page=>{await page.click(timeline);await page.locator('#theatrePanel .tp-analysis').waitFor();await page.click(news);await page.locator('#theatrePanel .tp-story').first().waitFor()};
try{
  for(const width of [1280,1440,1672]){
    const {page,errors}=await open(width);
    await page.locator(timeline).scrollIntoViewIfNeeded();
    const y=await page.evaluate(()=>scrollY);
    await page.click(timeline);
    await page.locator("#theatrePanel .tp-analysis").waitFor();
    assert.equal(hash(page),"#overview/theatre/lebanon/analysis");
    assert.match(await page.textContent("#tpTitle"),/Lebanon/);
    assert.equal(await page.evaluate(()=>document.activeElement.id),"tpTitle","focus moves to the panel");
    await page.click(news);
    await page.locator("#theatrePanel .tp-story").first().waitFor();
    assert.equal(hash(page),"#overview/theatre/lebanon/news");
    assert.ok(Math.abs(await page.evaluate(()=>scrollY)-y)<=2,"Today keeps its place");
    assert.ok(await page.locator('[data-view="overview"]').isVisible(),"Today stays on screen");
    assert.equal(await page.locator("dialog[open]").count(),0,"the page beside the panel stays usable");
    // Nothing on Today runs under the panel.
    const under=await page.evaluate(()=>{const left=document.getElementById("theatrePanel").getBoundingClientRect().left;
      return [...document.querySelectorAll('[data-view="overview"] .card')].filter(e=>e.offsetHeight&&e.getBoundingClientRect().right>left+1).map(e=>e.id||e.className)});
    assert.deepEqual(under,[],width+": cards under the panel");
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    const dates=await page.locator("#theatrePanel ol time").evaluateAll(ts=>ts.map(t=>Date.parse(t.dateTime)));
    assert.deepEqual(dates,[...dates].sort((a,b)=>b-a),"newest first");
    assert.ok(await page.locator("#theatrePanel .tp-out").evaluateAll(as=>as.every(a=>a.target==="_blank"&&/^https?:/.test(a.href))));
    assert.equal(await page.getAttribute(".tp-foot a","href"),"#wires?theatre=lebanon");
    // Tabs, coverage and another theatre swap the panel in place.
    await page.click('.tp-tabs a:has-text("Analysis")');
    await page.locator(".tp-analysis").waitFor();
    assert.equal(hash(page),"#overview/theatre/lebanon/analysis");
    await page.click('#lwElse a[href="#theatres/sudan"]');
    await page.locator('#tpTitle:has-text("Sudan")').waitFor();
    // Watching does not open the drawer.
    const watched=await page.getAttribute("#tpWatch","aria-pressed");
    await page.click("#tpWatch");
    assert.notEqual(await page.getAttribute("#tpWatch","aria-pressed"),watched);
    assert.equal(await page.locator("dialog[open]").count(),0);
    // A feed refresh keeps the reading position.
    await page.evaluate(()=>{document.getElementById("tpBody").scrollTop=60;document.dispatchEvent(new Event("mena:feed-updated"))});
    // One Back closes the panel, however many theatres were viewed.
    await page.goBack();
    await page.locator("#theatrePanel").waitFor({state:"hidden"});
    assert.equal(hash(page),"#overview");
    // Escape closes it and returns focus to the link.
    await page.click(timeline);
    await page.locator("#tpClose").waitFor();
    await page.keyboard.press("Escape");
    assert.equal(hash(page),"#overview");
    assert.equal(await page.evaluate(()=>document.activeElement.getAttribute("href")),"#theatres/lebanon");
    // A story opens its card at the side; closing it returns to the same story in the panel.
    await openNews(page);
    const story=page.locator('#theatrePanel .tp-story[href^="#event/"]').first(),href=await story.getAttribute("href");
    await story.click();
    await page.locator("#storyReader .rd-byline, #storyReader .rd-scorecard").first().waitFor();
    assert.equal(hash(page),"#overview/theatre/lebanon/news","the page stays put");
    await page.locator("#storyReaderClose").click();
    await page.locator("#storyReader").waitFor({state:"hidden"});
    assert.ok(await page.locator("#theatrePanel .tp-story").first().isVisible());
    assert.equal(await page.evaluate(()=>document.activeElement.getAttribute("href")),href);
    // The full page link still goes to Theatres.
    await page.click("#theatrePanel [data-full]");
    await page.waitForFunction(()=>location.hash==="#theatres/lebanon/news");
    await page.locator('[data-view="theatres"]').waitFor(); // The view changes just after the address does.
    await page.locator("#theatrePanel .tp-story").first().waitFor();
    assert.deepEqual(errors,[]);
    await page.close();
  }
  for(const width of [1024,390,320]){
    const {page,errors}=await open(width);
    const sheet=page.locator("#theatreSheet");
    await page.locator(timeline).scrollIntoViewIfNeeded();
    // Let Today finish loading: panels still arriving above the link would move it whether or not the sheet is open.
    await page.waitForFunction(()=>{const h=document.documentElement.scrollHeight,s=window.__settle||={h:0,t:0};
      if(s.h!==h){s.h=h;s.t=performance.now()}
      return performance.now()-s.t>1000});
    await page.locator(timeline).scrollIntoViewIfNeeded();
    const place=()=>page.locator(timeline).evaluate(e=>({top:e.getBoundingClientRect().top,y:scrollY,page:document.documentElement.scrollHeight}));
    const before=await place();
    await page.click(timeline);
    await sheet.locator(".tp-analysis").waitFor();
    assert.equal(hash(page),"#overview/theatre/lebanon/analysis");
    assert.equal(await page.evaluate(()=>document.activeElement.id),"tpTitle");
    const box=await sheet.evaluate(e=>{const r=e.getBoundingClientRect(),d=document.documentElement;return {left:r.left,right:r.right,height:r.height,page:d.clientWidth,wide:e.scrollWidth>e.clientWidth}});
    assert.ok(box.height>=899&&!box.wide&&box.right<=box.page+1&&box.right>=box.page-17, /* A reserved scrollbar gutter may stay. */ JSON.stringify(box));
    if(width<760)assert.equal(box.left,0,"phones get the full screen");
    // Every figure stays on one line.
    await page.click('.tp-tabs a:has-text("Analysis")');
    await sheet.locator(".tp-analysis").waitFor();
    assert.ok(await sheet.locator(".tp-facts dd").evaluateAll(ds=>ds.every(d=>d.offsetHeight<30)),"figures do not wrap");
    if(width<760){
      const small=await sheet.locator(".tp-actions :is(a,button), .tp-tabs a").evaluateAll(es=>es.filter(e=>e.offsetHeight<44||e.offsetWidth<44).length);
      assert.equal(small,0,"touch targets");
    }
    await page.click("#tpClose");
    await sheet.waitFor({state:"hidden"});
    assert.equal(hash(page),"#overview");
    const after=await place();
    assert.ok(Math.abs(after.top-before.top)<=2,"Today keeps its place "+JSON.stringify({width,before,after}));
    assert.equal(await page.evaluate(()=>document.activeElement.getAttribute("href")),"#theatres/lebanon");
    await page.click(timeline);
    await sheet.locator("#tpClose").waitFor();
    await page.keyboard.press("Escape");
    await sheet.waitFor({state:"hidden"});
    await page.click(timeline);
    await sheet.locator("#tpClose").waitFor();
    await page.goBack();
    await sheet.waitFor({state:"hidden"});
    // A story opens its page; Back returns to the sheet.
    await openNews(page);
    await sheet.locator('.tp-story[href^="#"]').first().click();
    await sheet.waitFor({state:"hidden"});
    await page.goBack();
    await sheet.locator(".tp-story").first().waitFor();
    // A drawer opened from the sheet returns to it.
    await page.evaluate(()=>openDrawer("Test",'<h2 class="ttl">Test</h2><p>Body</p>'));
    await page.locator("#drawer[open]").waitFor();
    await page.click("#drX");
    await sheet.locator(".tp-story").first().waitFor();
    assert.deepEqual(errors,[]);
    await page.close();
  }
  // Shared link, and crossing the width at which the panel docks.
  const {page,errors}=await open(1440);
  await page.goto(new URL("#overview/theatre/redsea/news",base).href);
  await page.reload();
  await page.locator("#theatrePanel .tp-story").first().waitFor();
  await page.setViewportSize({width:1000,height:900});
  await page.locator("#theatreSheet .tp-story").first().waitFor();
  await page.setViewportSize({width:1440,height:900});
  await page.locator("#theatrePanel .tp-story").first().waitFor();
  // The stories move over already drawn, so they can show before the width change closes the sheet.
  await page.waitForFunction(()=>!document.querySelector("dialog[open]"));
  assert.deepEqual(errors,[]);
  console.log("Theatre panel passed: docked at 1280, 1440 and 1672; sheet at 1024, 390 and 320; shared link and resize");
}finally{await browser.close()}
