// Emergency-squawk layer status: a failed or partial feed must not read as "none".
const {chromium}=require('playwright');const fs=require('fs');
// Serves the repo from disk through Playwright routes (no local server needed). Run from the repo root: node tests/emg_status.cjs
const ROOT=process.cwd();
const ac=[{hex:'ae1459',flight:'RCH1',t:'C17',lat:26,lon:50,alt_baro:30000,gs:400,seen_pos:1}];
const emgAc=[{hex:'abc123',flight:'EMG1',t:'A320',lat:27,lon:51,alt_baro:20000,gs:300,squawk:'7700',seen_pos:1}];
(async()=>{const b=await chromium.launch(process.env.HTTPS_PROXY?{proxy:{server:process.env.HTTPS_PROXY,bypass:'localhost'}}:{});
let fails=0;const check=(ok,m)=>{console.log((ok?'PASS ':'FAIL ')+m);if(!ok)fails++};
for(const [name,emg] of [['emg-fails',()=>({status:502,body:'{"error":"upstream unavailable"}'})],['emg-partial',()=>({status:200,body:JSON.stringify({ac:emgAc,partial:true})})],['emg-ok',()=>({status:200,body:JSON.stringify({ac:emgAc,partial:false})})],['emg-ok-empty',()=>({status:200,body:JSON.stringify({ac:[],partial:false})})]]){
 const c=await b.newContext({viewport:{width:1440,height:900}});
 await c.route(/^http:\/\/localhost:8765\//,r=>{let p=new URL(r.request().url()).pathname;if(p.endsWith('/'))p+='index.html';const f=ROOT+p;if(!fs.existsSync(f))return r.fulfill({status:404,body:''});const e=f.split('.').pop();r.fulfill({status:200,contentType:{html:'text/html',js:'text/javascript',css:'text/css',json:'application/json'}[e]||'application/octet-stream',body:fs.readFileSync(f)})});
 await c.route(/mena-desk\.mena-terminal\.workers\.dev/,r=>{const u=new URL(r.request().url()).pathname;const h={'access-control-allow-origin':'*','content-type':'application/json'};
  if(u==='/health')return r.fulfill({status:200,headers:h,body:'{"ok":true,"adsb":true,"firms":false,"outages":false}'});
  if(u==='/adsb/mil')return r.fulfill({status:200,headers:h,body:JSON.stringify({ac})});
  if(u==='/adsb/emg'){const x=emg();return r.fulfill({status:x.status,headers:h,body:x.body})}
  r.fulfill({status:404,headers:h,body:'{}'})});
 const p=await c.newPage();const errs=[];p.on('pageerror',e=>errs.push(e.message));
 await p.goto('http://localhost:8765/#map/24h/default',{waitUntil:'domcontentloaded'});
 await p.waitForFunction(()=>document.getElementById('mapCanvas')?.classList.contains('map-ready'),null,{timeout:30000}).catch(()=>{});
 await p.waitForTimeout(3000);
 for(const id of ['aircraft-mil','aircraft-emg']) await p.evaluate(id=>{const i=document.querySelector(`[data-map-layer="${id}"]`);if(!i.checked)i.click()},id);
 await p.waitForTimeout(6000);
 const row=id=>p.evaluate(id=>document.querySelector(`[data-ml-age="${id}"]`)?.textContent.trim(),id);
 const mil=await row('aircraft-mil'),em=await row('aircraft-emg'),st=await p.evaluate(()=>document.getElementById('mapStatus')?.textContent);
 console.log(name,'| mil:',mil,'| emg:',em,'| status:',st.slice(0,120));
 if(name==='emg-fails'){check(/unavailable/.test(em),'failing squawk feed shows unavailable');check(!/unavailable/.test(mil),'military row unaffected');check(/emergency squawks unavailable/.test(st),'map status names the squawk feed');}
 if(name==='emg-partial'){check(/partial/.test(em),'partial squawk data flagged')}
 if(name==='emg-ok'){check(/ADS-B/.test(em)&&!/unavailable|partial|delayed/.test(em),'healthy squawk feed shows ADS-B age')}
 if(name==='emg-ok-empty'){check(/ADS-B/.test(em)&&!/unavailable|partial|delayed/.test(em),'healthy empty squawk feed still reads as loaded')}
 check(errs.length===0,name+' no page errors '+errs.join(';'));
 await c.close()}
console.log(fails?fails+' FAILED':'all passed');await b.close()})();
