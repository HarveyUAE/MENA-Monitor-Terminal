// Run against a local static server. Use the real MapLibre popup and map, with
// deterministic co-located leaves so this doesn't depend on today's headlines.
import {readFileSync} from "node:fs";
import {openPanel} from './lib/today_panels.mjs';
import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import fs from 'node:fs';
const base=process.argv[2]||'http://localhost:8765/';
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--enable-unsafe-swiftshader']});
try {
 for(const width of [1440,360]){
  const p=await browser.newPage({viewport:{width,height:width===360?640:900},isMobile:width===360,hasTouch:width===360,reducedMotion:'reduce'});
  p.setDefaultTimeout(14000);
  const errors=[];p.on('pageerror',e=>errors.push(e.message));
  await p.route(url=>url.origin!==new URL(base).origin,r=>r.abort());
  const code=fs.readFileSync('map.js','utf8').replace('mapReady = true;',`mapReady = true;
    window.testCluster = count => {
      const pt=map.unproject([map.getContainer().clientWidth-14, map.getContainer().clientHeight-14]).toArray();
      const rows=Array.from({length:count},(_,i)=>({id:'test-'+i,pt,title:'Regional shipping report '+(i+1)+' about disruptions to trade across the Red Sea and the Gulf of Aden',source:'Test outlet',time:Date.now()-i*60000,layer:'w-shipping',tag:'Shipping',theatre:'redsea',url:'https://example.org/'+i}));
      data.wire.push(...rows);
      const src=map.getSource('wire');
      const overlap=count===6;
      src.getClusterExpansionZoom=async()=>overlap?5:9;
      // A duplicate leaf must not duplicate a story in the popup.
      src.getClusterLeaves=async(id,limit)=>[...rows.slice(0,limit),rows[0]].map(({id})=>({properties:{id}}));
      map.queryRenderedFeatures=(_,options)=>options?.layers?.includes('wire-clusters')
        ? [{geometry:{coordinates:pt},properties:{cluster_id:1,point_count:count}}]
        : overlap ? [{geometry:{type:'Point',coordinates:pt},layer:{id:'chokepoints'},
            properties:{title:'Strait of Hormuz',link:'hormuz'}}] : [];
    };`);
  await p.route(/\/map\.js(\?|$)/,r=>r.fulfill({body:code,contentType:'application/javascript'}));
  await p.route('https://basemaps.cartocdn.com/**',r=>r.fulfill({json:{version:8,sources:{},layers:[]},headers:{'access-control-allow-origin':'*'}}));
  await p.goto(base+'#map',{waitUntil:'domcontentloaded'});
  await p.waitForSelector('#mapCanvas.map-ready');
  await p.locator('#mapCanvas').evaluate(e=>e.scrollIntoView({block:'center'}));
  await p.waitForFunction(()=>window.testCluster);
  for(const count of [3,6,15]){
   await p.evaluate(n=>window.testCluster(n),count);
   await p.locator('#mapCanvas canvas.maplibregl-canvas').click();
   if(count===6){
    const pin=p.getByRole('dialog',{name:'Strait of Hormuz'});
    await pin.locator('a[href="#theatres/hormuz"]').waitFor({state:'attached'});
    await pin.getByRole('button',{name:'View 6 nearby stories'}).click();
   }
   const list=p.locator('.mp-leaves'),last=list.locator('button').last();
   await last.waitFor({state:'attached'});
   assert.equal(await list.locator('button').count(),count);
   const panel=await p.locator('.mp-popup').boundingBox(),map=await p.locator('#mapCanvas').boundingBox();
   assert.equal(await p.locator('.mp-cluster .mp-tag').textContent(),count+' wire stories here');
   assert(panel.y>=map.y-1&&panel.y+panel.height<=map.y+map.height+1&&panel.x>=map.x-1&&panel.x+panel.width<=map.x+map.width+1);
   const y=await p.evaluate(()=>scrollY);
   const scrollable=await list.evaluate(e=>e.scrollHeight>e.clientHeight);
   if(width===360 && scrollable){
    const session=await p.context().newCDPSession(p);
    const rect=await list.boundingBox(),x=rect.x+60;
    const touch=(type,y)=>session.send('Input.dispatchTouchEvent',{type,touchPoints:y?[{x,y}]:[]});
    await touch('touchStart',rect.y+rect.height-5);
    for(let i=1;i<=6;i++)await touch('touchMove',rect.y+rect.height-5-(rect.height-10)*i/6);
    await touch('touchEnd');
    await p.waitForFunction(()=>document.querySelector('.mp-leaves').scrollTop>0);
    await session.detach();
    await list.press('End');
   }else{
    await list.hover();await p.mouse.wheel(0,5000);
   }
   await p.waitForFunction(()=>{const l=document.querySelector('.mp-leaves');return l.scrollTop+l.clientHeight>=l.scrollHeight-1});
   assert.equal(await p.evaluate(()=>scrollY),y);
   assert.match(await last.innerText(),new RegExp('report '+count+' '));
   const position=await list.evaluate(e=>e.scrollTop);
   if(width===360)await last.tap();else await last.click();
   await p.waitForSelector('.mp-popup a[href="https://example.org/'+(count-1)+'"]');
   await p.click('.mp-back');
   assert.equal(await last.evaluate(e=>e===document.activeElement),true);
   assert(Math.abs(await list.evaluate(e=>e.scrollTop)-position)<=1);
   await p.keyboard.press('Escape');await p.locator('.mp-popup').waitFor({state:'detached'});
  }
  await p.evaluate(()=>{location.hash='#overview'});
  assert.equal(await p.locator('#mtabs a').count(),4);
  await openPanel(p,'indicators');
  await p.locator('#watchBroadcastCard a[href="#tv"]').waitFor();
  assert(await p.locator('#tvCardMeta select').count());
  // The player fills its Today column (one of three at 1440px since 22 Dec), so it stays watchable without a fixed width.
  if(width===1440)assert.ok(await p.locator('#tvCardStage').evaluate(el=>{const w=el.getBoundingClientRect().width,c=el.closest('.card').getBoundingClientRect().width;return w>=300&&w>=c-40}));
  // Every market group is in view with its lead reading before anything is opened.
  assert.equal(await p.locator('#todayAsset [data-group]').count(),8);
  await p.waitForFunction(()=>/Brent [+−]\d/.test(document.querySelector('[data-group=energy]').textContent));
  await p.click('[data-group=softs]');
  await p.waitForSelector('#todayPrices [data-commodity-chart=coffee]');
  assert.equal(await p.locator('#todayPrices tbody tr').count(),3);
  // The pre-war close is read from the published file: the source sometimes restates its history.
  const cocoa=JSON.parse(readFileSync(new URL('../data/commodities.json',import.meta.url))).series.find(s=>s.id==='cocoa').observations.filter(o=>o[0]<='2026-02-27').at(-1)[1].toFixed(2);
  const cocoaRow=await p.locator('#todayPrices tr:has([data-commodity-chart=cocoa])').innerText();
  assert.ok(cocoaRow.includes(cocoa)&&cocoaRow.includes('%'),`${cocoa}: ${cocoaRow}`);
  await p.locator('#todayMkt').scrollIntoViewIfNeeded();
  if(process.env.SHOTS)await p.screenshot({path:'/tmp/mkt'+width+'.png'});
  await p.click('#todayPrices [data-commodity-chart=coffee]');
  await p.waitForSelector('#marketChartBody svg');
  await p.click('#drX');
  await p.click('[data-group=""]');
  await p.waitForSelector('#todayIdx [data-equity-chart=tasi]');
  const freight=await p.evaluate(()=>{
    const now=new Date().toISOString();
    const titles=['Election results in Morocco','Cairo budget talks','Reconstruction begins in Sudan',
      'Trial over 2020 Beirut port blast','Container freight costs rise on Asia routes'];
    const events=titles.map((title,i)=>({key:'fixture'+i,items:['https://example.org/story-'+i],title,theatre:'gulf',last:now,tag:i>2?'Shipping':'Politics',severity:1}));
    events.splice(4,0,{...events[4],key:"repeated",title:"Freight prices in Asia repeated",
      newFactAt:new Date(Date.now()-48*36e5).toISOString()});
    const original=MenaEvents.latest;
    MenaEvents.latest=()=>events;
    try{
      renderTodayLead();
      return document.querySelector('#freightStory a')?.textContent;
    }finally{MenaEvents.latest=original;renderTodayLead()}
  });
  assert.equal(freight,'Container freight costs rise on Asia routes');
  // The deep dive sits under the theatre risk levels; its picker is reached directly (no jump button).
  await openPanel(p,'theatres');
  await p.locator('#dossierFold > summary').click();
  assert.equal(await p.locator('#divePick option').count(),11);
  await p.locator('[data-dive=hormuz]').press('Enter');
  assert.equal(await p.inputValue('#divePick'),'hormuz');
  await p.waitForSelector('#diveDetail a[href="#wires?theatre=hormuz"]');
  await p.click('#tsLights [data-dive=sudan]');
  assert.equal(await p.locator('#tsLights [data-dive][aria-pressed=true]').count(),1);
  assert.equal(await p.locator('#tsLights [data-dive="sudan"][aria-pressed=true]').count(),1);
  // All theatres are shown, highest level first.
  const levels=(await p.locator('#tsLights [data-dive] b').allTextContents()).map(Number);
  assert.equal(levels.length,11);assert.deepEqual(levels,[...levels].sort((a,b)=>b-a));
  // Every theatre with reports in the wire lists some, also when none is among the 30 events ranked for Today.
  const held=await p.evaluate(async()=>{
   const n={};for(const ev of (await (await fetch('data/feed.json')).json()).events)if(!ev.offTheatre&&!window.MenaEnglish?.sportsFeature?.(ev.title))for(const id of new Set([ev.origin,ev.theatre]))if(id)n[id]=(n[id]||0)+1;return n});
  for(const id of await p.evaluate(()=>[...divePick.options].map(o=>o.value))){
   await p.click(`#tsLights [data-dive="${id}"]`);
   const listed=await p.locator('#diveDetail .dd-stories li').count();
   assert.ok(held[id]?listed>0&&listed<=3:/No recent ranked reports/.test(await p.locator('#diveDetail').textContent()),`${id}: ${held[id]||0} in the wire, ${listed} listed`);
  }
  const lists=await p.evaluate(async()=>{
   const push=detail=>document.dispatchEvent(new CustomEvent('mena:feed-updated',{detail}));
   const feed=await (await fetch('data/feed.json')).json(),now=Date.now();
   const row=(theatre,i,severity,title)=>({theatre,title,url:`https://example.org/${theatre}/${i}`,t:new Date(now-i*6e4).toISOString(),severity,grade:'C3',source:'Test'});
   // Without events in the wire, a quiet theatre's list comes from its own reports, not from the 30 ranked for all.
   const busy=Array.from({length:40},(_,i)=>row('iran',i,5,`Report ${'abcdefghij'[i%10].repeat(5)} ${'klmno'[i%5].repeat(4)} ${i}`));
   push({events:[],items:[...busy,row('sudan',1,1,'Quiet theatre report')]});
   const shared=MenaEvents.latest().some(r=>r.theatre==='sudan'),single=MenaEvents.inTheatre('sudan').map(r=>r.title);
   // One incident under two headlines takes one place.
   const event=(i,title)=>({...row('levant',i,4,title),key:'k'+i,first:new Date(now).toISOString(),last:new Date(now-i*6e4).toISOString(),items:[`https://example.org/levant/${i}`]});
   push({events:[event(1,'Israeli strikes kill three Palestinians in Gaza, wound several others'),event(2,"Israeli strikes kill three in Gaza as children's hospital generator fails")],items:[]});
   const repeated=MenaEvents.inTheatre('levant').length;
   push(feed);
   return {shared,single,repeated}});
  assert.deepEqual(lists,{shared:false,single:['Quiet theatre report'],repeated:1});
  await p.click('#tsLights [data-dive=sudan]');
  // A wire update that redraws the open dossier leaves a keyboard reader on the same link.
  const kept=await p.evaluate(async()=>{
   const link=document.querySelector('#diveDetail .dd-stories a[href]'),href=link.getAttribute('href');link.focus();
   const feed=await (await fetch('data/feed.json')).json(),now=new Date().toISOString();
   const fresh={theatre:'sudan',title:'A new report arrives',key:'fresh',severity:1,first:now,last:now,items:['https://example.org/fresh'],timeline:[]};
   document.dispatchEvent(new CustomEvent('mena:feed-updated',{detail:{...feed,events:[fresh,...feed.events]}}));
   for(let i=0;i<40&&link.isConnected;i++)await new Promise(r=>setTimeout(r,50));
   return {redrawn:!link.isConnected,same:document.activeElement?.getAttribute('href')===href}});
  assert.deepEqual(kept,{redrawn:true,same:true});
  await p.click('#diveDetail [data-dive-tab="actors"]');
  await p.waitForSelector('#ddPanel-actors');
  await p.click('#diveDetail [data-dive-tab="disagree"]');
  await p.waitForSelector('#ddPanel-disagree');
  for(const chapter of ['summary','origins','actors']){
   await p.waitForSelector('#diveDetail a[href="#reports/theatre/sudan/'+chapter+'"]');
  }
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  if(process.env.SHOTS)await p.screenshot({path:'/tmp/dives'+width+'.png'});
  await p.click('#diveDetail a[href$="/actors"]');
  await p.waitForSelector('#guide-actors');
  assert.deepEqual(errors,[]);
  console.log('PASS Today explorer',width);
  await p.close();
 }
}finally{await browser.close()}
