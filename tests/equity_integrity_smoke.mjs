import {openRest} from "./lib/today_panels.mjs";
import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';

const base=new URL(process.argv[2]||'http://localhost:8765/');
const desk=JSON.parse(await readFile(new URL('../data/desk.json',import.meta.url)));
const market=Object.fromEntries(desk.cols.markets).gulf;
const cases=[
  ['tasi','SA',9957.83,9831.03,9750.13,'+1.29%'],
  ['egx30','EG',50302.90,50029.36,49005.85,'+0.55%'],
  ['qe','QA',10486.87,null,10470,'—'],
  ['fadgi','AE',10169.09,null,10050,'—'],
  ['kw_all','KW',8621.74,null,8500,'—'],
  ['kw_premier','KW',9052.01,null,9000,'—'],
];
market.indices=cases.map(([id,country,value,previousClose,older])=>({
  id,country,name:id.toUpperCase(),date:'2026-12-20',value,previousClose,
  previousDate:previousClose?'2026-12-17':null,previousSource:'Mubasher',previousUrl:'https://www.mubasher.info/',
  closeStatus:id==='fadgi'?'unverified':'closed',closeSource:'Yahoo Finance',closeUrl:'https://finance.yahoo.com/',
  preWarAnchor:id==='kw_all'?null:['2026-02-26',10000],
  // Stale percentages, a misleading legacy URL and sparse, untrusted samples must not determine the result.
  chg1d:-9.99,chgSinceWar:-9.99,url:'https://www.mubasher.info/',
  spark:[...(id==='kw_all'?[['2026-02-26',8000]]:[]),['2026-12-16',older],['2026-12-20',value]]
}));
Object.assign(market.indices.find(row=>row.id==='kw_premier'),{
  preWarAnchor:['2026-02-24',9155.77],preWarSource:'Boursa Kuwait',preWarUrl:'https://www.boursakuwait.com.kw/data-api/client-services?RT=3533&L=E&TD=20260224'
});
const instruments={tasi:["%5ETASI.SR","TDWL"],egx30:["%5ECASE30","EGX"],qe:["%5EGNRI.QA","DSM"],kw_all:["%5EBKA.KW","KSE"],kw_premier:["%5EBKP.KW","KSE"]};
for(const row of market.indices){
  if(!instruments[row.id])continue;
  const [symbol,venue]=instruments[row.id];
  row.closeUrl="https://finance.yahoo.com/quote/"+symbol+"/history/";
  row.previousUrl="https://www.mubasher.info/markets/"+venue+"/";
  row.closeCheckedAt=row.previousCheckedAt="2026-12-20T18:00:00Z";
  row.verifiedCloses=[[row.date,row.value,row.closeSource,row.closeUrl]];
  if(row.previousClose)row.verifiedCloses.unshift([row.previousDate,row.previousClose,row.previousSource,row.previousUrl]);
}
const duplicate={...market.indices[0],id:'conflict'};
market.indices.push(null,{},duplicate,{...duplicate,value:42});
market.indices.push({id:'legacy',country:'AE',name:'Legacy',value:11000,date:'2026-12-20',
  autoSource:'Yahoo Finance daily close (DFMGI.AE), delayed; checked 2026-12-20T06:34:15Z',chg1d:15});
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
try{
  const page=await browser.newPage();
  await page.clock.setFixedTime(new Date("2026-12-20T19:00:00Z"));
  await page.route(u=>u.origin!==base.origin,r=>r.abort());
  await page.route('**/data/desk.json*',r=>r.fulfill({json:desk}));
  await page.goto(base.href,{waitUntil:"domcontentloaded"});
  const today=id=>page.locator(`#todayIdx tr:has([data-equity-chart="${id}"])`);
  const markets=id=>page.locator(`#mkIdx tr:has([data-equity-chart="${id}"])`);
  await openRest(page);
  await today('tasi').waitFor();
  assert.equal(await today('fadgi').count(),0);
  assert.equal(await today('legacy').count(),0);
  await page.goto(new URL('#markets/indices',base).href);   // its table is drawn when the page is opened
  assert.equal(await markets('conflict').count(),0);
  assert.match(await markets('legacy').textContent(),/Unverified/);
  assert.equal(await markets('legacy').locator('a').getAttribute('href'),'https://finance.yahoo.com/quote/DFMGI.AE/');
  assert.deepEqual(await markets('kw_premier').locator('td a').allTextContents(),['24 Feb']);
  assert.match(await markets('kw_premier').locator('td').first().textContent(),/^9,155\.77/);
  assert.match(await markets('fadgi').textContent(),/Unverified/);
  assert.equal(await markets('kw_all').locator('.mkt-move').textContent(),'–');
  for(const [id,country,,,,expected] of cases.slice(0,3)){
    const daily=today(id).locator('td').nth(3);
    assert.equal(await today(id).locator('.mk-before').textContent(),'—','a baseline that does not match the checked one is not shown');
    assert.equal(await daily.textContent(),expected);
    if(expected!=='—')assert.match(await daily.getAttribute('title'),/17 Dec 2026/);
    assert.equal(await markets(id).locator('a').getAttribute('href'),market.indices.find(row=>row.id===id).closeUrl);
    assert.equal(await markets(id).locator('.mkt-move').textContent(),'–','unsourced pre-war anchor');
    assert.equal((await markets(id).locator('.mkt-p1').textContent()).replace('–','—'),expected,'the day before is the only other sourced close');
    await page.goto(new URL('#scorecards/'+country,base).href);
    const profile=await page.locator(`[data-equity-profile="${id}"]`).textContent();
    assert.ok(profile.includes(expected==='—'?'Previous close unavailable':expected+' vs 17 Dec 2026'),profile);
    assert.doesNotMatch(profile,/9\.99%/);
    await page.keyboard.press('Escape');
  }
  await page.goto(new URL('#markets/indices',base).href);
  await markets('tasi').locator('button').click();
  const [file]=await Promise.all([page.waitForEvent('download'),page.click('#marketChartCsv')]);
  const csv=await readFile(await file.path(),'utf8');
  assert.doesNotMatch(csv,/2026-02-26|2026-12-16/);
  assert.match(csv,/2026-12-17.*9831\.03.*Mubasher/);
  assert.match(csv,/2026-12-20.*9957\.83.*Yahoo Finance/);
  await page.keyboard.press('Escape');
  await markets('kw_all').locator('button').click();
  assert.match(await page.locator('#marketChartBasis').innerText(),/baseline unavailable/);
  // During rollout a cached desk can consist entirely of legacy observations.
  market.indices=[market.indices.at(-1)];
  const cached=await browser.newPage();
  await cached.route(u=>u.origin!==base.origin,r=>r.abort());
  await cached.route('**/data/desk.json*',r=>r.fulfill({json:desk}));
  await cached.goto(base.href,{waitUntil:'domcontentloaded'});
  await openRest(cached);
  await cached.locator('#todayIdx [data-equity-chart=legacy]').waitFor();
  assert.match(await cached.locator('#todayMktNote').textContent(),/Unverified/);
  assert.deepEqual(await cached.locator('#todayIdx tbody td').allTextContents(),['—','11,00020 Dec','—','—','20 Dec']);
  await cached.goto(new URL('#markets/indices',base).href);
  assert.equal(await cached.locator('#mkIdx td.mkt-move').textContent(),'–');
  console.log('Equity close, source and comparator checks passed');
}finally{await browser.close()}
