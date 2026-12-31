import assert from "node:assert/strict";
import {chromium} from "playwright";
import {execFileSync} from "node:child_process";
import {mkdirSync} from "node:fs";
const base=new URL(process.argv[2]||"http://localhost:8765/");
const dir=process.argv[3]||"/tmp/strategic";
mkdirSync(dir,{recursive:true});
const data=execFileSync("python3",["-c",`
import sys,json
sys.path.insert(0,'scripts')
from strategic_analysis import compare,desk
from datetime import datetime,timezone
now=datetime(2026,12,31,18,tzinfo=timezone.utc)
f=dict(updated=now.isoformat(),items=[],coverage=dict(state="fresh"))
c=compare(dict(through="2026-12-30",prior=162,current=197),
          dict(through="2026-12-30",current=1204634,tankers=19),
          dict(through="2026-12-23",current=1107586,tankers=8))
print(json.dumps(dict(strategy=desk(f,now),capacityComparison=c)))
`],{encoding:"utf8"});
const browser=await chromium.launch(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{});
try{
 for(const width of [1440,320]){
  const page=await browser.newPage({viewport:{width,height:900},reducedMotion:"reduce"});
  page.setDefaultTimeout(15000);
  await page.clock.setFixedTime(new Date("2026-12-31T18:05:00Z"));
  await page.route(url=>url.origin!==base.origin,r=>r.abort());
  await page.route("**/data/portwatch.json*",r=>r.fulfill({contentType:"application/json",body:data}));
  await page.goto(new URL("#theatres/hormuz",base).href);
  const block=page.locator("#theatrePanel .sd");
  await block.waitFor();
  assert.match(await block.innerText(),/crossings rose 21\.6% and the oil they carried rose 8\.8%/);
  assert.ok(await block.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
  await page.locator("#sd-record").click();
  assert.match(await block.innerText(),/JMIC/);
  await page.locator("#sd-case-0").click();
  assert.match(await block.innerText(),/downtime/);
  await page.screenshot({path:dir+"/"+width+".png"});
  assert.doesNotMatch(await block.innerText(),/0 (?:topic|related)|No qualifying|Collecting|pending/i);
  await page.locator("#sd-links").click();
  await block.locator('a[href="#theatres/iran"]').click();
  await block.getByText(/Pressure leads to talks/).waitFor();
  await page.goto(new URL("#theatres/sudan",base).href);
  await page.locator("#sd-links").click();
  await block.locator('a[href="#theatres/redsea"]').click();
  await block.locator('a[href="#theatres/sudan"]').waitFor({state:"attached"});
  await page.close();
 }
}finally{await browser.close()}
