import assert from "node:assert/strict";
import { chromium } from "playwright";
const base = process.argv[2] || "http://localhost:8765/";
const browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH, args:["--enable-unsafe-swiftshader"]});
try {
  for (const fallback of [false, true]) {
    const page = await browser.newPage({viewport:{width:fallback?390:1440,height:900}, reducedMotion:fallback?"reduce":"no-preference"});
    const errors = [];
    page.on("pageerror", e=>errors.push(e.message));
    const now = new Date().toISOString();
    const report = {t:now,firstSeenAt:now,storyFirstSeenAt:now,title:"Shipping resumes in the Strait of Hormuz",source:"UKMTO",
      tag:"Shipping",label:"official",grade:"A1",theatre:"hormuz",severity:4,eventKey:"test-event"};
    await page.route("**/*", route => {
      const url = route.request().url();
      if (url.endsWith("/style.json")) return route.fulfill({json:{version:8,sources:{},layers:[{id:"base",type:"background"}]}});
      if (!url.startsWith(base) || fallback && url.includes("maplibre-gl.js")) return route.abort();
      if (url.includes("data/feed.json")) return route.fulfill({json:{checkedAt:now,items:[1,2].map(id=>({...report,story:String(id),url:"https://example.com/"+id}))}});
      return route.continue();
    });
    await page.goto(base+"#map",{waitUntil:"domcontentloaded"});
    const ring = page.locator(fallback?"#mapFallback .arrival-ring":"#mapCanvas .arrival-ring");
    await ring.first().waitFor({state:"attached",timeout:12000}).catch(()=>console.log(errors));
    assert.equal(await ring.count(),1);
    assert.equal(await ring.first().evaluate(e=>getComputedStyle(e).animationName),fallback?"none":"news-arrival");
    assert.match(await page.locator("#mapActivity").innerText(), /1 news story/);
    assert.equal(await page.locator(".activity-bars span").count(),12);
    await ring.first().waitFor({state:"detached",timeout:8000});
    assert.doesNotMatch(await page.locator("body").innerText(),/\bdesk\b/i);
    assert.deepEqual(errors,[]);
    await page.close();
    console.log("Passed",fallback?"reduced motion fallback":"interactive map");
  }
} finally { await browser.close(); }
