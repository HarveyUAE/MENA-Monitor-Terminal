// The country profile's seven-day grid and the city cameras on Live TV.
// Usage: node tests/country_week_smoke.mjs [baseUrl] [outDir]
import assert from "node:assert/strict";
import fs from "node:fs";
import {createRequire} from "node:module";
const require=createRequire(import.meta.url);
let chromium; try{({chromium}=require("playwright"))}catch{({chromium}=require("/opt/node-tools/node_modules/playwright/index.js"))}
const base=process.argv[2]||"http://localhost:8765/",out=(process.argv[3]||"/tmp/country-week")+"/";
fs.mkdirSync(out,{recursive:true});
const tv=JSON.parse(fs.readFileSync(new URL("../data/tv.json",import.meta.url)));
const camera=(view,video,embeddable=true)=>({view,video,embeddable,live:true,funding:"Test operator",handle:"x",liveTitle:view});
tv.cameras={Mecca:camera("Grand Mosque","aaaaaaaaaaa"),Jerusalem:camera("Western Wall","bbbbbbbbbbb"),Medina:camera("Prophet’s Mosque","ccccccccccc",false)};
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH});
for(const width of [1440,390,320]){
  const context=await browser.newContext({viewport:{width,height:900},hasTouch:width<600,isMobile:width<600});
  await context.route(/^https:\/\//,r=>r.abort());
  await context.route("**/data/tv.json*",r=>r.fulfill({json:tv}));
  const page=await context.newPage(),errors=[];
  page.on("pageerror",error=>errors.push(error.message));
  await page.goto(base+"#country/IR");
  const grid=page.locator("#drB .cw"); await grid.waitFor();
  assert.equal(await grid.locator("thead th").count(),7);
  const marks=grid.locator(".cw-mark"),n=await marks.count();
  assert(n>0,"the published week has events naming Iran");
  await grid.scrollIntoViewIfNeeded(); await page.waitForTimeout(400); await page.screenshot({path:out+`week-${width}.png`});
  const box=await marks.first().boundingBox(); assert(box.width>=24&&box.height>=24,"marks are large enough to press: "+JSON.stringify(box));
  assert.match(await marks.first().getAttribute("aria-label"),/^Level \d: ./);
  assert(await grid.evaluate(el=>el.scrollWidth<=el.clientWidth+1&&el.getBoundingClientRect().right<=innerWidth),"the grid fits "+width);
  const wanted=(await marks.first().getAttribute("aria-label")).replace(/^Level \d: /,"");
  await marks.first().click();
  await page.waitForFunction(title=>document.body.innerText.includes(title)&&location.hash.startsWith("#wires"),wanted);

  await page.goto(base+"#tv"); await page.reload();
  const cards=page.locator("#tvCameras"); await cards.waitFor();
  assert.deepEqual(await cards.locator("[data-tv-camera]").allTextContents(),["Mecca","Jerusalem"],"a camera that cannot be embedded is left out");
  assert.equal(await cards.locator("iframe").count(),0,"nothing plays by itself");
  await cards.getByRole("button",{name:"Mecca"}).click();
  assert.match(await cards.locator("iframe").getAttribute("src"),/youtube-nocookie\.com\/embed\/aaaaaaaaaaa.*mute=1/);
  await cards.getByRole("button",{name:"Jerusalem"}).click();
  assert.equal(await cards.locator("iframe").count(),1);
  assert.match(await cards.innerText(),/Western Wall\. Camera and broadcast: Test operator/);
  await cards.scrollIntoViewIfNeeded(); await page.screenshot({path:out+`cameras-${width}.png`});
  await page.evaluate(()=>{location.hash="#markets"}); await page.waitForTimeout(300);
  assert.equal(await page.locator("#tvCameras iframe").count(),0,"leaving the page stops the camera");
  await page.evaluate(()=>{location.hash="#tv"}); await page.waitForTimeout(300);
  await cards.getByRole("button",{name:"Mecca"}).click(); await cards.getByRole("button",{name:"Mecca"}).click();
  assert.equal(await cards.locator("iframe").count(),0,"a second press stops it");
  assert.deepEqual(errors,[]);
  await context.close(); console.log(`Country week and city cameras passed at ${width}`);
}
await browser.close();
