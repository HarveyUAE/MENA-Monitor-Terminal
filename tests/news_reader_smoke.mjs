import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.argv[2] || "http://localhost:8765/");
const now = new Date("2026-12-03T09:00:00Z");
const titles = [
  "Morocco signs wheat import agreement with Jordan",
  "Morocco and Jordan sign wheat import agreement",
  "Jordan cabinet approves electricity tariff changes",
  "Morning recap",
  "Türkiye, Syria and Jordan sign Ottoman-era rail deal",
  "Omani officials discuss tariffs in Muscat",
];
const items = titles.map((title, index) => ({
  title, t:new Date(+now-60000-index*1000).toISOString(), url:`https://example.test/report-${index}`,
  source:["BBC News", "Reuters", "The National", "Example", "BBC News", "Reuters"][index], grade:"B2",
  tag:"Markets", theatre:"maghreb", label:"regional",
  summary:"Morocco and Jordan officials agreed on wheat import terms and discussed the impact of tariffs.",
}));
// Two reports from the BBC feed: one credits Reuters in its lead, the other only quotes it. (They used to arrive through a
// public relay; the page no longer calls one, so they are ordinary wire rows.)
const publisherRows = [
  ["Oman announces ceasefire talks","https://example.test/publisher-credit","(Reuters) — Officials announced a ceasefire."],
  ["Oman reports sanctions decision","https://example.test/publisher-quote","Officials disputed a report (Reuters) published yesterday."],
].map(([title,url,summary],index)=>({title,url,summary,t:new Date(+now-120000-index*1000).toISOString(),source:"BBC News",grade:"B2",
  tag:"Negotiations",theatre:"gulf",label:"global"}));
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? {executablePath:process.env.CHROMIUM_PATH} : {});
try {
  for (const width of [1440, 390]) {
    const page = await browser.newPage({viewport:{width,height:850}, ignoreHTTPSErrors:true});
    const errors = [];
    page.on("pageerror", error=>errors.push(error.message));
    await page.clock.setFixedTime(now);
    await page.route(url=>url.origin!==base.origin, route=>route.abort());
    const relayRequests = [];
    page.on("request", request => { if (/allorigins/.test(request.url())) relayRequests.push(request.url()); });
    // The page merges desk.json's own news rows into the wire. Live rows are newer than this fixture and fill the
    // country profile's seven-row "Latest coverage", pushing the fixed headlines out, so the test pins desk news to none.
    await page.route("**/data/desk.json", async route=>{
      const response = await route.fetch();
      const desk = await response.json();
      if (desk?.cols) desk.cols.news = [];
      await route.fulfill({json:desk});
    });
    await page.route("**/data/feed.json", route=>route.fulfill({json:{
      coverage:{state:"partial"}, sources:{attempted:10, reachable:7, usable:7, configured:10},
      items:[...items, ...publisherRows], curatedOnly:false, checkedAt:now.toISOString(), lastSuccessfulCheck:now.toISOString(),
    }}));
    // One publisher summary for the wheat story, attached to its lead report (data/summaries.json).
    await page.route("**/data/news.json", route=>route.fulfill({status:404,body:""}));
    const summaryText = "Morocco signed an agreement with Jordan on Tuesday to import wheat under a new trade framework.";
    await page.route("**/data/summaries.json", route=>route.fulfill({json:{version:1, updated:now.toISOString(), pages:{},
      stories:{wheat:{text:" [ Editor’s Note: Follow Khaleej Times live blog for updates] "+summaryText, kind:"publisher", publisher:"BBC News", url:"https://example.test/report-0", title:titles[0]}}}}));
    await page.goto(new URL("#wires",base).href);
    const warning=page.locator('[data-view="wires"] [data-wire-state]');
    await warning.filter({hasText:"Updated"}).waitFor({timeout:5000});
    assert.match(await warning.getAttribute("title"), /7 of 10 feeds usable/);
    if (width < 800) {
      // Phone News rows scroll sideways by touch; native scrollbars would draw a grey bar under each row.
      const bars = await page.evaluate(()=>["#wireRegions"].map(selector=>{
        const element=document.querySelector(selector);
        return element ? `${selector}:${getComputedStyle(element).scrollbarWidth}` : `${selector}:missing`;
      }));
      assert.deepEqual(bars,["#wireRegions:none"]);
    }
    // The fixture reports carry no severity, so the default Signal view hides them by design; read them under Everything.
    await page.locator('[data-triage="all"]').first().evaluate(button => button.click());
    // Everything is a triage filter, not a mode: the headline list is a separate choice.
    await page.locator("#newsHeadlineMode").click();
    // The count names stories and reports ("3 stories from 5 reports"), and the report figure
    // matches "All MENA" in Reports by theatre.
    const countText = await page.locator("#newsCount").textContent();
    const allMena = await page.locator('#wireRegions [data-region="all"] b').textContent();
    assert.match(countText, /^\d+ stor(?:y|ies) from \d+ reports?$/, countText);
    assert.equal(countText.match(/(\d+) reports?$/)[1], allMena, `${countText} vs All MENA ${allMena}`);
    const wheat = page.locator("#feed .sc").filter({hasText:"wheat import agreement"});
    const lead = wheat.first();
    // A headline opens the Story reader over the list; the Original action opens the publisher.
    const headline = lead.locator("a.sc-title");
    const listUrl = page.url();
    await headline.click();
    const reader = page.locator("#storyReader");
    await reader.locator(".rd").waitFor();
    assert.match(page.url(), /#wires\/story\//);
    assert.equal(await reader.getAttribute("role"),"dialog");
    // No placeholder evidence line; the correction link sits in the More menu.
    assert.doesNotMatch(await reader.locator(".rd-what").textContent(),/Evidence not assessed|Report an error/);
    await reader.locator("details.event-more > summary").click();
    const reportLink = reader.getByRole("link",{name:/Report an error \(GitHub, public\)/});
    const issue = new URL(await reportLink.getAttribute("href"));
    assert.equal(issue.origin,"https://github.com");
    assert.ok(issue.searchParams.get("body").includes("https://example.test/"));
    await reader.locator("details.event-more > summary").click();
    // The status line and the report list are visible without opening anything.
    assert.equal(await reader.locator("details.rd-more-detail").count(),0);
    await reader.locator(".rd-scorecard").waitFor({state:"attached"});
    await reader.locator("#rdTlH").waitFor();
    assert.equal(await reader.locator(".rd-tl-item").count(),2);
    assert.equal(await reader.locator(".rd-tl-item").first().getAttribute("data-kind"),"first");
    assert.equal(await page.locator("#feed").count(),1, "the list stays behind the reader");
    // Jump straight to a section without changing history or placing the heading beneath a sticky bar.
    const storyAddress=page.url();
    // A story of two reports is short enough to need no section menu; its report count is the way down on a wide screen.
    assert.equal(await reader.locator(".rd-jumps").count(),0);
    for(const id of width<600?[]:["rdTlH"]){
      await reader.locator(`[data-rd-jump="${id}"]`).first().click();
      const head=await reader.locator("#"+id).boundingBox();
      const top=await reader.locator(".rd-head").boundingBox();
      const actions=await reader.locator(".rd-actions").boundingBox();
      assert(head.y>=top.y+top.height-1 && head.y+head.height<=actions.y+1, id+" is visible");
      assert.equal(page.url(),storyAddress);
      assert.equal(await page.evaluate(()=>document.activeElement.id),id);
    }
    await reader.locator("details.event-more > summary").click();
    await page.keyboard.press("Escape");
    assert.equal(await reader.locator("details.event-more").evaluate(el=>el.open),false);
    assert(await reader.isVisible());
    // Reading order, headline down: what happened, what it affects, who reported it, related stories; the method is folded last.
    const order = await reader.locator(".rd-sec-head > :is(h2, h3)").allTextContents();
    assert.deepEqual(order.filter(name=>name!=="Related"),["Reports","What it affects"]);
    assert.equal(await reader.locator("details.rd-explore").evaluate(el=>el.open),false);
    // The outlet is named once at the top and in its own report row, not again in a credit or on the button.
    assert.equal(await reader.locator(".rd-what .story-attribution").count(),0);
    assert.match(await reader.locator(".rd-byline .rd-src").textContent(),/BBC News/);
    assert.equal(await reader.locator("details.rd-evidence").evaluate(el=>el.open),false);
    // The summary is on the first screen, on a phone too.
    await reader.locator("#storyReaderBody").evaluate(el=>el.scrollTo(0,0));
    const first=await reader.locator(".rd-what .story-summary").boundingBox();
    assert(first.y+first.height<850*.75,`summary ends at ${first.y+first.height} of 850`);
    await reader.locator(".rd-what .story-summary").filter({hasText:summaryText}).waitFor();
    assert.doesNotMatch(await reader.locator(".rd-what").innerText(), /live blog/i);
    assert.equal(await reader.getByText("Headline only",{exact:true}).count(),0);
    assert.equal(await page.locator("#drawer[open]").count(),0, "no drawer");
    await reader.getByRole("link",{name:/^Read (?:at |full article)/}).waitFor();
    assert.equal(await reader.locator("details.story-fold[open]").count(),0);
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    const fonts = await reader.evaluate(element=>["h2",".story-byline time",".rd-what .story-summary",".rd-actions .btn"].map(selector=>getComputedStyle(element.querySelector(selector)).fontFamily));
    assert.equal(new Set(fonts).size,1,fonts.join("\n"));
    // Save from the reader marks the story saved.
    await reader.getByRole("button",{name:"Save",exact:true}).click();
    await reader.getByRole("button",{name:"Saved",exact:true}).waitFor();
    await reader.getByRole("button",{name:"Saved",exact:true}).click();
    // Focus stays inside the reader; on the phone sheet Tab never leaves it.
    assert(await reader.evaluate(el=>el.contains(document.activeElement)));
    if (width < 1200) {
      assert.equal(await reader.getAttribute("aria-modal"),"true");
      for (let i=0;i<40;i++) await page.keyboard.press("Tab");
      assert(await reader.evaluate(el=>el.contains(document.activeElement)),"Tab is trapped in the sheet");
    }
    // Esc closes and returns focus to the headline that opened it.
    await page.keyboard.press("Escape");
    await reader.waitFor({state:"hidden"});
    assert.equal(page.url(), listUrl);
    assert(await headline.evaluate(link=>document.activeElement===link), "focus returns to the card");
    // Close button, then browser Back after reopening: both leave the list as it was.
    await headline.click();
    await reader.locator(".rd").waitFor();
    await reader.getByRole("button",{name:"Close story reader"}).click();
    await reader.waitFor({state:"hidden"});
    await headline.click();
    await reader.locator(".rd").waitFor();
    await page.goBack();
    await reader.waitFor({state:"hidden"});
    assert.equal(page.url(), listUrl);
    // Deep link and reload: the same story opens straight from the address.
    await headline.click();
    await reader.locator(".rd").waitFor();
    const storyUrl = page.url();
    await page.reload();
    await page.locator("#storyReader .rd").waitFor();
    assert.equal(page.url(), storyUrl);
    // The status line remains immediately visible after deep-link reload.
    await reader.locator(".rd-scorecard").waitFor({state:"attached"});
    await reader.locator("#rdTlH").waitFor();
    await page.keyboard.press("Escape");
    await reader.waitFor({state:"hidden"});
    assert.match(page.url(), /#wires(\/wire)?(\?|$)/, "closing a deep link lands on the list");
    // The old event route still works and renders the same reader as a page.
    await page.goto(new URL("#event/wire/"+encodeURIComponent("https://example.test/report-0"),base).href);
    await page.locator("#eventBriefBody .rd-scorecard").waitFor();
    await page.locator("#rdTlH").waitFor();
    assert.equal(await page.locator(".rd-tl-item").count(),2);
    await page.getByRole("link",{name:"Back to News"}).waitFor();
    await page.goto(new URL("#wires",base).href);
    await page.locator('[data-triage="all"]').first().evaluate(button => button.click());
    await page.locator("#newsHeadlineMode").click();
    if(await page.locator("#nfilToggle").isVisible()) await page.locator("#nfilToggle").click(); // filters are collapsed on mobile
    await page.locator("#nctry").selectOption("OM");
    assert.equal(await page.locator("#feed").getByText("Omani officials discuss tariffs in Muscat",{exact:true}).count(),1);
    assert.equal(await page.locator("#feed").getByText("Türkiye, Syria and Jordan sign Ottoman-era rail deal",{exact:true}).count(),0);
    await page.getByRole("link",{name:"Saved",exact:true}).click();
    await page.getByRole("link",{name:"Saved briefings",exact:true}).waitFor();
    assert.equal(await page.locator("#nSavedBriefings").getAttribute("href"),"#following/saved");

    // With nothing saved the page explains itself and leads back, without filters or coverage around it.
    await page.getByRole("heading",{name:"No saved stories yet"}).waitFor();
    assert.equal(await page.locator(".news-bar:visible, .news-rail:visible").count(),0);
    await page.getByRole("link",{name:"Browse stories",exact:true}).click();
    await page.locator("#nq").waitFor();
    await page.locator('[data-triage="all"]').first().evaluate(button => button.click()); // reset returns to Signal
    await page.locator("#newsHeadlineMode").click();
    await page.locator("#feed").getByText("Oman announces ceasefire talks",{exact:true}).waitFor();
    assert.equal(await page.locator("#feed .grade").count(),0);
    assert.doesNotMatch(await page.locator("#wireFeedNote").textContent(),/relay/);
    assert.deepEqual(relayRequests,[],"the page makes no request to the public relay");
    for (const [url,title,credit] of [
      ["https://example.test/publisher-credit","Oman announces ceasefire talks",true],
      ["https://example.test/publisher-quote","Oman reports sanctions decision",false],
    ]) {
      const row = page.locator("#feed .sc").filter({hasText:title});
      await row.locator("a.sc-title").click();
      const reader2 = page.locator("#storyReader");
      await reader2.locator(".rd-scorecard").waitFor();
      assert.match(await reader2.locator(".rd-byline").textContent(),/BBC News/);
      assert.equal(await reader2.locator(".rd-coverage").count(),0,"one report is not listed under itself");
      assert.equal(/distinct reporting origin/.test(await reader2.locator(".rd-evidence").textContent()),credit,url);
      await page.keyboard.press("Escape");
      await reader2.waitFor({state:"hidden"});
    }
    // Resilience: even if /data/feed.json transiently fails after load, opening a loaded story resolves from in-memory state.
    await page.route("**/data/feed.json", route => route.abort("failed"));
    const resilientRow = page.locator("#feed .sc").filter({hasText:"Oman announces ceasefire talks"});
    await resilientRow.locator("a.sc-title").click();
    await page.locator("#storyReader .rd-scorecard").waitFor();
    assert.equal(await page.locator("#storyReader").getByText("Story not found").count(), 0);
    await page.keyboard.press("Escape");
    await page.locator("#storyReader").waitFor({state:"hidden"});
    await page.unroute("**/data/feed.json");

    await page.goto(new URL("#country/OM",base).href);
    const profile = page.getByRole("dialog");
    await profile.getByRole("heading",{name:"Oman",exact:true}).waitFor();
    assert.equal(await profile.getByText("Omani officials discuss tariffs in Muscat",{exact:true}).count(),1);
    assert.equal(await profile.getByText("Türkiye, Syria and Jordan sign Ottoman-era rail deal",{exact:true}).count(),0);
    // A published event can link to an unranked group and a tentative match.
    // Follow both directions and keep each reader's evidence independent.
    const keys = ["wheat","wheat","imports","recap","meeting","trade"];
    const rows = items.map((row,i)=>({...row,eventKey:keys[i]}));
    rows[2].title = "Jordan and Morocco conclude a bilateral wheat import pact";
    rows[4].title = "Jordan hosts Moroccan delegation to discuss grain imports";
    const incidentLinks = [
      {kind:"matched",keys:["wheat","imports"],reason:"Shared agreement and meeting date",ai:false},
      {kind:"possible",keys:["wheat","meeting"],reason:"Shared delegation (date uncertain)",ai:true}
    ];
    await page.route("**/data/feed.json", route=>route.fulfill({json:{
      checkedAt:now.toISOString(), items:rows, incidentLinks, coverage:{state:"fresh"},
      events:[{key:"wheat",title:titles[0],items:[items[0].url,items[1].url],relatedEvents:["meeting"]},
        {key:"meeting",title:rows[4].title,items:[items[4].url]}]
    }}));
    await page.goto(new URL("#wires/story/wheat",base).href);
    await page.reload();
    const linked = reader.locator(".rd-incidents");
    await linked.locator("summary").click();
    assert.match(await linked.textContent(),/1 matched · 1 possible/);
    const exact = linked.locator('[data-match="matched"]');
    const possible = linked.locator('[data-match="possible"]');
    assert.match(await exact.innerText(),/Same incident/);
    assert.match(await exact.innerText(),/Shared agreement and meeting date/);
    assert.match(await possible.innerText(),/Possibly the same incident\s+AI-assisted match/);
    assert.match(await possible.innerText(),/Shared delegation \(date uncertain\)/);
    assert.equal(await exact.locator(".rd-incident-source a").getAttribute("href"),items[2].url);
    assert.equal(await exact.locator("time").getAttribute("datetime"),items[2].t);
    assert.equal(await reader.locator("#eventRelated a").filter({hasText:rows[4].title}).count(),0);
    assert.equal(await reader.locator(".rd-tl-item").count(),2);
    assert.ok(await linked.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    await exact.locator(".rd-incident-title").click();
    await page.locator("#eventBriefBody .rd-incidents summary").click();
    assert.equal(await page.locator("#eventBriefBody .rd-incident-title").innerText(),titles[0]);
    assert.equal(await page.locator("#eventBriefBody .rd-tl-item").count(),0,"one report is not listed under itself");
    await page.goto(new URL("#wires/story/imports",base).href);
    await linked.locator("summary").waitFor();
    assert.equal(await page.locator("#storyReaderTitle").innerText(),rows[2].title);
    // Exercise the wire with the disjoint groups published by the collector.
    for (const row of rows.slice(0,3)) row.incidentKey = "incident:imports";
    await page.route("**/data/feed.json", route=>route.fulfill({json:{
      checkedAt:now.toISOString(), lastSuccessfulCheck:now.toISOString(), items:rows, coverage:{state:"fresh"},
      incidentLinks:[incidentLinks[0], {...incidentLinks[1], keys:["meeting","trade"]}],
      events:[{key:"wheat",title:titles[0],items:[items[0].url,items[1].url],incidentKey:"incident:imports"}]
    }}));
    await page.goto(new URL("#wires/wire?triage=all",base).href);
    await page.reload();
    const comparison = page.locator('#feed .sc-incident[data-match="matched"]');
    await comparison.locator("summary").click();
    assert.match(await comparison.innerText(),/Same incident · Compare 2 headlines/);
    assert.equal(await comparison.locator("a").count(),1);
    assert.equal(await page.locator('#feed .sc-incident[data-match="possible"]').count(),2);
    assert.ok(await comparison.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    await comparison.locator("a").click();
    await linked.locator("summary").waitFor();
    assert.equal(await linked.locator('[data-match="matched"]').count(),1);
    // Older editions grouped two killings and unrelated reactions under one event.
    // Open the actual card so a reader cannot retrieve the entire group by its old key.
    const mixed=[
      "Eisenkot Confirms Killing of Hamas West Bank Chief",
      "Israel Says It Killed Hamas’s West Bank Operations Chief in Gaza City Strike",
      "Eisenkot hails killing of Hezbollah military chief: Judge us by our actions",
      "Lebanese president condemns Israeli strikes in Beirut"
    ].map((title,i)=>({...items[i],title,summary:"",url:"https://example.test/mixed-"+i,eventKey:"mixed"}));
    await page.route("**/data/feed.json", route=>route.fulfill({json:{
      checkedAt:now.toISOString(), lastSuccessfulCheck:now.toISOString(), items:mixed, coverage:{state:"fresh"},
      events:[{key:"mixed",title:mixed[2].title,items:mixed.map(row=>row.url)}]
    }}));
    await page.goto(new URL("#wires/wire?triage=all&q=Hamas",base).href);
    await page.reload();
    await page.locator("#feed .sc-title").filter({hasText:"Hamas"}).first().click();
    const timeline=page.locator(".rd.story-view:visible .rd-tl-item");
    await timeline.first().waitFor();
    assert.equal(await timeline.count(),2);
    assert.doesNotMatch((await timeline.allTextContents()).join(" "),/Hezbollah|Lebanese president/);
    assert.deepEqual(errors,[]);
    console.log(`${width}px: reader, publisher fallback, saved navigation, and country profile passed.`);
    await page.close();
  }
} finally {
  await browser.close();
}
