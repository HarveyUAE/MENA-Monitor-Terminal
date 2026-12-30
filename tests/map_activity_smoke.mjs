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
    const feed = {checkedAt:now,items:reports,events};
    await page.route("**/*", route => {
      const url = route.request().url();
      if (url.endsWith("/style.json")) return route.fulfill({json:{version:8,sources:{},layers:[{id:"base",type:"background"}]}});
      if (!url.startsWith(base) || fallback && url.includes("maplibre-gl.js")) return route.abort();
      if (url.includes("data/feed.json")) return route.fulfill({json:feed});
      if (url.includes("data/situation.json")) return route.fulfill({json:{events:[]}});
      return route.continue();
    });
    // Registered before the page's own listeners, so a test can make one hashchange arrive late.
    await page.addInitScript(()=>addEventListener("hashchange",e=>{
      if(!window.holdHashchange)return;
      window.holdHashchange=false;
      e.stopImmediatePropagation();
      setTimeout(()=>dispatchEvent(new HashChangeEvent("hashchange",{oldURL:e.oldURL,newURL:e.newURL})),500);
    }));
    const mapRoute = base+"#map/24h/w-shipping/26.5,56.3,5?event=";
    await page.goto(mapRoute+"former-4",{waitUntil:"domcontentloaded"});
    const ring = page.locator(fallback?"#mapFallback .arrival-ring":"#mapCanvas .arrival-ring");
    await ring.first().waitFor({state:"attached",timeout:12000}).catch(()=>console.log(errors));
    assert.equal(await ring.count(),1);
    assert.equal(await ring.first().evaluate(e=>getComputedStyle(e).animationName),fallback?"none":"news-arrival");
    assert.match(await page.locator("#mapActivity").innerText(), /1 development from 5 reports/);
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
      // On a busy page the hashchange can arrive after a delayed save of the map view: the save must not drop the
      // link's story.
      await page.evaluate(hash=>{
        window.holdHashchange=true;
        document.getElementById("mapWindowSel").dispatchEvent(new Event("change",{bubbles:true}));
        location.hash=hash;
      },new URL(mapRoute+"durable-2").hash);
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
    await page.locator("#mapActivity").getByText("2 developments from 7 reports").waitFor();
    assert.equal(await page.locator("#mapList > li").count(),2);
    assert.equal(await page.locator("#mapList .mi-title").filter({hasText:/shipping resumes/i}).count(),1);
    assert.equal(await page.locator("#mapList .mi-title").filter({hasText:/shipping suspended/i}).count(),1);
    // Distinct wordings on one incident keep their own evidence. A possible
    // link to the second report must not become a third report on this pin.
    feed.items = [
      "Cargo vessel struck in Strait of Hormuz",
      "Hormuz tanker hit by projectile, maritime agency says",
      "Second vessel reports smoke near Hormuz"
    ].map((title,i)=>({...copies[i],title,eventId:undefined,url:"https://example.com/ship-"+i}));
    feed.events = events.slice(0,3).map((e,i)=>({...e,title:feed.items[i].title,items:[feed.items[i].url]}));
    feed.incidentLinks = [
      {kind:"matched",keys:["current-0","current-1"],reason:"Same vessel and incident time",ai:false},
      {kind:"possible",keys:["current-1","current-2"],reason:"Nearby reports, vessel unknown",ai:true}
    ];
    await page.goto(mapRoute+"durable-1");
    await page.reload({waitUntil:"domcontentloaded"});
    await page.locator("#mapActivity").getByText("2 developments from 3 reports").waitFor({timeout:12000});
    const linked = fallback ? panel.locator("li").filter({has:page.locator(".mp-match")}) : panel;
    await linked.locator(".mp-match").waitFor();
    assert.match(await linked.locator(".mp-match").innerText(), /Same vessel and incident time/);
    assert.match(await linked.locator(".mp-possible").innerText(), /Possible link.*AI-assisted[\s\S]*Nearby reports, vessel unknown/);
    const peer = linked.locator(".mp-possible a");
    assert.equal(await peer.innerText(),feed.items[2].title);
    const wireUrl = link => link.evaluate(a=>decodeURIComponent(a.hash.slice("#event/wire/".length)));
    assert.equal(await wireUrl(peer),feed.items[2].url);
    await linked.locator(".mp-reports summary").click();
    assert.deepEqual(await linked.locator(".mp-wording").allTextContents(),feed.items.slice(0,2).map(r=>r.title));
    assert.deepEqual(await linked.locator('.mp-reports a[target="_blank"]').evaluateAll(as=>as.map(a=>a.href)),
      feed.items.slice(0,2).map(r=>r.url));
    if (!fallback) {
      await peer.click({timeout:4000});
      await page.waitForURL("**/#event/wire/**");
      await page.goBack();
      await linked.locator(".mp-match").waitFor();
      await page.keyboard.press("Escape");
      await panel.waitFor({state:"detached"});
      await page.goto(mapRoute+"former-2");
      await panel.locator(".mp-possible").waitFor();
      assert.equal(await panel.locator(".mp-reports").count(),0);
      assert.equal(await wireUrl(panel.locator(".mp-possible a")),feed.items[1].url);
    }
    // An overlapping match cannot silently turn a pair into a chain.
    feed.incidentLinks[1].kind = "matched";
    await page.reload({waitUntil:"domcontentloaded"});
    await page.locator("#mapActivity").getByText("2 developments from 3 reports").waitFor({timeout:12000});
    feed.coverage = {servedStale:true};
    await page.reload({waitUntil:"domcontentloaded"});
    await page.locator("#mapActivity").getByText("3 developments from 3 reports").waitFor({timeout:12000});
    assert.equal(await page.locator(".mp-link").count(),0);
    assert.deepEqual(errors,[]);
    await page.close();
    console.log("Passed",fallback?"reduced motion fallback":"interactive map");
  }
} finally { await browser.close(); }
