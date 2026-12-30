import {openRest} from './lib/today_panels.mjs';
import assert from "node:assert/strict";
import {chromium} from "playwright";

const base = new URL(process.argv[2] || "http://localhost:8765/");
const stamp = "2026-12-12T12:30:00Z";
const value = n => String(n).repeat(64);
const exact = "The shipping report attributes the mine allegation to the issuing office.";
const lead = {
  title:"Navy alleges mines struck two ships", url:"https://example.test/mine-report",
  source:"Example wire", t:stamp, theatre:"hormuz", tag:"Shipping", eventKey:"scope", eventId:"scope",
  sourceId:value(1), sourceVersion:value(2), evidenceRevision:value(3),
  approvedUpdate:{
    version:2, kind:"reviewed-claim", status:"disputed", text:exact,
    claimId:value(4), sourceId:value(1), sourceVersion:value(2),
    citations:[{url:"https://example.test/primary",publisher:"Primary record",title:"Attributed allegation"}],
  },
};
const focused = {
  ...lead, title:"Maritime agency reports unidentified projectile",
  url:"https://example.test/projectile-report", sourceId:value(5), sourceVersion:value(6),
};
delete focused.approvedUpdate;
focused.claimRole = "related";
focused.tag = "Energy";
const event = {
  key:"scope", eventId:"scope", title:lead.title, theatre:"hormuz", score:10, last:stamp,
  evidence:{status:"confirmed", outlets:9, newsrooms:7, independentCount:7, label:"Corroborated by 7 newsrooms"},
  evidenceRevision:value(3), evidenceSources:[[lead.sourceId,lead.sourceVersion],[focused.sourceId,focused.sourceVersion]],
};
const feed = {
  newsEvidenceSchema:2, items:[lead,focused], events:[event],
  checkedAt:stamp, lastSuccessfulCheck:stamp, briefClaimIds:[lead.approvedUpdate.claimId],
};

const chromiumArgs = process.env.CHROMIUM_PATH ? {executablePath:process.env.CHROMIUM_PATH} : {};
const browser = await chromium.launch(chromiumArgs);
try {
  const page = await browser.newPage({viewport:{width:390,height:844}});
  await page.clock.setFixedTime(new Date(stamp));
  await page.route(url=>url.origin!==base.origin, route=>route.abort());
  // The reviewed-claims brief fills a day that has no brief, so keep that day and later editions out of this
  // fixed-time scenario. A full brief for the day stands (checked below).
  let keepDay=false,deskWithDay=0;
  await page.route("**/data/desk.json",async route=>{
    const desk=await (await route.fetch()).json();
    const day=stamp.slice(0,10);
    desk.cols.briefs=desk.cols.briefs.filter(([date])=>date<day);
    if(keepDay)deskWithDay++;
    if(keepDay)desk.cols.briefs.unshift([day,{date:day,title:"Desk brief for the day",bottomLine:"A full brief.",sections:[{h:"What changed",points:[{t:"A point.",s:[]}]}],sources:[]}]);
    await route.fulfill({json:desk});
  });
  await page.route("**/data/feed.json", route=>route.fulfill({json:feed}));
  // The live AI daily brief in data/ would outrank this fixed-time scenario's editions.
  await page.route("**/data/ai-brief.json", route=>route.fulfill({status:404,body:""}));
  await page.route("**/data/top.json*", route=>route.fulfill({status:404,body:""}));

  const route = item => new URL("#event/wire/"+encodeURIComponent(item.url),base).href;
  await page.goto(route(lead));
  const claim = page.locator(".event-lead .story-summary").filter({hasText:exact});
  await claim.waitFor();
  assert.equal(await claim.getByRole("link",{name:"Primary record"}).getAttribute("href"),"https://example.test/primary");

  await page.goto(route(focused));
  await page.locator(".rd-byline").first().waitFor();
  assert.doesNotMatch(await page.locator("body").textContent(),/No summary is available/);
  assert.doesNotMatch(await page.locator(".event-lead").textContent(),/mine allegation/);
  // The count is of newsrooms that report the event's headline. It must not stand under a report of something else in the story,
  // in the reader or on the card a filter leaves when it hides the lead.
  assert.doesNotMatch(await page.locator("#storyReader, .rd").first().textContent(),/7 newsrooms|Confirmed by|Corroborated/);
  const card = page.locator("#feed .sc", {hasText:focused.title}).first();
  await page.goto(new URL("#wires?topic=Energy&triage=all",base).href);
  await card.waitFor();
  assert.doesNotMatch(await card.innerHTML(),/7 newsrooms|Confirmed by|Corroborated|outlets report this/);
  await page.goto(new URL("#wires?topic=Shipping&triage=all",base).href);
  await page.locator("#feed .sc", {hasText:lead.title}).first().waitFor();
  assert.match(await page.locator("#feed .sc", {hasText:lead.title}).first().innerHTML(),/Confirmed by 7/);

  await page.goto(new URL("#brief",base).href);
  await page.getByRole("heading",{name:"Regional wire brief",exact:true}).waitFor();
  assert((await page.locator("#bBody").textContent()).includes(exact));
  assert.equal(await page.textContent("#bTag"),"Wire brief");
  assert.doesNotMatch(await page.textContent("#bReview"),/\bAI\b/);
  await page.goto(new URL("#overview",base).href);
  await openRest(page);
  await page.locator("#todayBrief").waitFor();
  assert.match(await page.textContent("#lwBriefKey"),/Wire brief/);
  assert.equal(await page.getAttribute("#lwBriefLink","href"),"#brief/"+stamp.slice(0,10));
  keepDay=true;
  await page.goto(new URL("#brief",base).href);
  await page.reload();
  // A full brief for the day stands over the reviewed-claims list.
  await page.waitForFunction(()=>document.getElementById("bTitle")?.textContent==="Desk brief for the day");
  assert.equal(deskWithDay>0,true);
  console.log("Versioned brief and article-specific evidence scope passed.");
} finally {
  await browser.close();
}
