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
    const copies = [report.title, report.title.toUpperCase(), report.title + ".",
      report.title + " | Gazette", report.title + " – Harbour Times"].map((title,i)=>({
        ...report,title,source:["UKMTO","Port Daily","Sea News","Gazette","Harbour Times"][i],
        eventKey:"current-"+i, eventId:"durable-"+i, story:"story-"+i,url:"https://example.com/"+i
      }));
    const events = copies.map(({eventKey:key,eventId,title,t:last,url},i)=>({
      key,eventId,title,last,first:last,items:[url],theatre:"hormuz",tag:"Shipping",aliases:["former-"+i]
    }));
    const reports = [...copies,{...copies[1],url:copies[1].url+"?utm_source=repeat"}];
    await page.route("**/*", route => {
      const url = route.request().url();
      if (url.endsWith("/style.json")) return route.fulfill({json:{version:8,sources:{},layers:[{id:"base",type:"background"}]}});
      if (!url.startsWith(base) || fallback && url.includes("maplibre-gl.js")) return route.abort();
      if (url.includes("data/feed.json")) return route.fulfill({json:{checkedAt:now,items:reports,events}});
      if (url.includes("data/situation.json")) return route.fulfill({json:{events:[]}});
      return route.continue();
    });
    const mapRoute = base+"#map/24h/w-shipping/26.5,56.3,5?event=";
    await page.goto(mapRoute+"former-4",{waitUntil:"domcontentloaded"});
    const ring = page.locator(fallback?"#mapFallback .arrival-ring":"#mapCanvas .arrival-ring");
    await ring.first().waitFor({state:"attached",timeout:12000}).catch(()=>console.log(errors));
    assert.equal(await ring.count(),1);
    assert.equal(await ring.first().evaluate(e=>getComputedStyle(e).animationName),fallback?"none":"news-arrival");
    assert.match(await page.locator("#mapActivity").innerText(), /1 news story · 5 reports/);
    assert.equal(await page.locator("#mapList > li").count(),1);
    assert.match(await page.locator("#mapList .mi-meta").innerText(), /5 reports/);
    const panel = page.locator(fallback?"#mapList":".mp-popup");
    await panel.locator(".mp-reports summary").click();
    const originals = panel.locator('.mp-reports a[target="_blank"]');
    assert.deepEqual(await originals.evaluateAll(links=>links.map(a=>a.href).sort()), copies.map(r=>r.url));
    assert.deepEqual(await panel.locator('.mp-reports a[href^="#event/wire/"]').evaluateAll(
      links=>links.map(a=>decodeURIComponent(a.hash.slice("#event/wire/".length))).sort()),copies.map(r=>r.url));
    if (!fallback) {
      const lastSource = panel.locator('.mp-reports a[href^="#event/wire/"]').last();
      await lastSource.click();
      await page.waitForURL("**/#event/wire/**");
      await page.goBack();
      await page.locator(".mp-popup .mp-reports").waitFor();
      await page.keyboard.press("Escape");
      await page.locator(".mp-popup").waitFor({state:"detached"});
      await page.goto(mapRoute+"durable-2");
      await page.locator(".mp-popup .mp-reports").waitFor();
      await page.setViewportSize({width:390,height:844});
      await panel.locator(".mp-reports summary").click();
      await page.locator(".mp-popup.mp-cluster").waitFor();
      // A real click must reach the close button above the 2D/3D controls.
      await panel.locator(".maplibregl-popup-close-button").click({timeout:4000});
      await panel.waitFor({state:"detached"});
    }
    assert.equal(await page.locator(".activity-bars span").count(),12);
    await ring.first().waitFor({state:"detached",timeout:8000});
    assert.doesNotMatch(await page.locator("body").innerText(),/\bdesk\b/i);
    // A different action in the same location remains a separate story.
    reports.push({...report,title:"Shipping suspended in the Strait of Hormuz",
      url:"https://example.com/suspended",eventKey:"suspended"});
    // A stronger but unlocated follow-up with the same durable ID stays a
    // source, not an extra marker or a replacement for the located headline.
    reports.push({...report,title:"Decision confirmed this morning",theatre:"",
      url:"https://example.com/secondary",eventKey:"replacement",eventId:"durable-3",
      t:new Date(Date.parse(now)+1000).toISOString()});
    await page.reload({waitUntil:"domcontentloaded"});
    await page.locator("#mapActivity").getByText("2 news stories · 7 reports").waitFor();
    assert.equal(await page.locator("#mapList > li").count(),2);
    assert.equal(await page.locator("#mapList .mi-title").filter({hasText:/shipping resumes/i}).count(),1);
    assert.equal(await page.locator("#mapList .mi-title").filter({hasText:/shipping suspended/i}).count(),1);
    assert.deepEqual(errors,[]);
    await page.close();
    console.log("Passed",fallback?"reduced motion fallback":"interactive map");
  }
} finally { await browser.close(); }
