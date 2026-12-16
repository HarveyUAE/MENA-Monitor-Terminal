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
const publisherFeed = `<rss version="2.0"><channel><title>Test publisher</title>
  <item><title>Oman announces ceasefire talks</title><link>https://example.test/publisher-credit</link>
    <pubDate>${now.toUTCString()}</pubDate><description><![CDATA[<p>(Reuters) — Officials announced a ceasefire.</p>]]></description></item>
  <item><title>Oman reports sanctions decision</title><link>https://example.test/publisher-quote</link>
    <pubDate>${now.toUTCString()}</pubDate><description>Officials disputed a report (Reuters) published yesterday.</description></item>
</channel></rss>`;
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? {executablePath:process.env.CHROMIUM_PATH} : {});
try {
  for (const width of [1440, 390]) {
    const page = await browser.newPage({viewport:{width,height:850}, ignoreHTTPSErrors:true});
    const errors = [];
    page.on("pageerror", error=>errors.push(error.message));
    await page.clock.setFixedTime(now);
    await page.route(url=>url.origin!==base.origin, route=>route.abort());
    await page.route(url=>url.hostname==="allorigins.hexlet.app" && url.searchParams.get("url")==="https://feeds.bbci.co.uk/news/world/middle_east/rss.xml",
      route=>route.fulfill({contentType:"application/rss+xml",body:publisherFeed}));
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
      items, curatedOnly:false, checkedAt:now.toISOString(), lastSuccessfulCheck:now.toISOString(),
    }}));
    // One publisher summary for the wheat story, attached to its lead report (data/summaries.json).
    const summaryText = "Morocco signed an agreement with Jordan on Tuesday to import wheat under a new trade framework.";
    await page.route("**/data/summaries.json", route=>route.fulfill({json:{version:1, updated:now.toISOString(), pages:{},
      stories:{wheat:{text:summaryText, kind:"publisher", publisher:"BBC News", url:"https://example.test/report-0", title:titles[0]}}}}));
    await page.goto(new URL("#wires",base).href);
    const warning=page.locator('[data-view="wires"] [data-wire-state]');
    await warning.filter({hasText:"Limited coverage"}).waitFor({timeout:5000});
    assert.match(await warning.getAttribute("title"), /7 of 10 feeds usable/);
    if (width < 800) {
      // Phone News rows scroll sideways by touch; native scrollbars would draw a grey bar under each row.
      const bars = await page.evaluate(()=>["#since","#wireRegions"].map(selector=>{
        const element=document.querySelector(selector);
        return element ? `${selector}:${getComputedStyle(element).scrollbarWidth}` : `${selector}:missing`;
      }));
      assert.deepEqual(bars,["#since:none","#wireRegions:none"]);
    }
    // The fixture reports carry no severity, so the default Signal view hides them by design; read them under Everything.
    await page.locator('[data-triage="all"]').first().evaluate(button => button.click());
    // Everything is a triage filter, not a mode: the headline list is a separate choice.
    await page.locator("#newsHeadlineMode").click();
    // The count names reports ("5 reports", or "3 events from 5 reports" when grouped), and the report figure
    // matches "All MENA" in Reports by theatre.
    const countText = await page.locator("#newsCount").textContent();
    const allMena = await page.locator('#wireRegions [data-region="all"] b').textContent();
    assert.match(countText, /^(?:\d+ events? from )?\d+ reports?$/, countText);
    assert.equal(countText.match(/(\d+) reports?$/)[1], allMena, `${countText} vs All MENA ${allMena}`);
    const wheat = page.locator("#feed .item").filter({hasText:"wheat import agreement"});
    const lead = wheat.first();
    // Live wire headlines open the original report; "full coverage" opens the in-app reporting timeline.
    const headline = lead.locator("a.wire-full");
    await headline.click();
    await page.getByRole("heading",{name:"Reporting timeline"}).waitFor();
    assert.equal(await page.locator(".event-list li").count(),2);
    await page.getByRole("link",{name:"Back to News"}).click();
    await headline.waitFor();
    assert(await headline.evaluate(link=>document.activeElement===link));
    await lead.getByRole("button",{name:/Quick read/}).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("heading",{name:"Other reporting on this story"}).waitFor();
    assert.equal(await dialog.locator(".story-reports li").count(),1);
    assert.equal(await dialog.getByText(titles[2],{exact:true}).count(),0);
    assert.equal(await page.locator("#feed").getByText("Morning recap",{exact:true}).count(),0);
    await dialog.locator(".story-summary").filter({hasText:summaryText}).waitFor();
    assert.match(await dialog.locator(".story-attribution").textContent(),/Summary by BBC News/);
    assert.equal(await dialog.getByText("Headline only",{exact:true}).count(),0);
    const quickSummary = await dialog.locator(".story-summary-block").textContent();
    const more = dialog.locator(".story-more > summary");
    await more.click();
    assert(await dialog.locator(".story-more-menu").evaluate(menu => {
      const rect = menu.getBoundingClientRect();
      return rect.left >= 0 && rect.right <= innerWidth;
    }));
    await more.click();
    const fonts = await dialog.evaluate(element=>["#drTitle",".story-meta time",".story-reader .story-summary",
      ".story-actions .btn",".story-reports button"].map(selector=>getComputedStyle(element.querySelector(selector)).fontFamily));
    assert.equal(new Set(fonts).size,1,fonts.join("\n"));
    await dialog.getByRole("button",{name:"Save",exact:true}).click();
    await dialog.getByRole("button",{name:"Saved",exact:true}).waitFor();
    await dialog.getByRole("link",{name:"Full coverage",exact:true}).click();
    await page.getByRole("heading",{name:"Reporting timeline"}).waitFor();
    assert.equal(await page.locator(".event-list li").count(),2);
    // The story page leads with the same summary and its publisher, then one action row.
    await page.locator(".event-lead .story-summary").filter({hasText:summaryText}).waitFor();
    assert.match(await page.locator(".event-lead .story-attribution").textContent(),/Summary by BBC News, from its news feed/);
    assert.equal(await page.locator(".event-lead .story-summary-block").textContent(),quickSummary);
    await page.getByRole("link",{name:"Read at BBC News"}).waitFor();
    assert.equal(await page.locator(".story-view details.story-fold[open]").count(),0);
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await page.getByRole("link",{name:"Back to News"}).click();
    await page.waitForURL(url => /#wires(\/wire)?(\?|$)/.test(url.href)); // the address carries the mode and triage
    if(await page.locator("#nfilToggle").isVisible()) await page.locator("#nfilToggle").click(); // filters are collapsed on mobile
    await page.locator("#nctry").selectOption("OM");
    assert.equal(await page.locator("#feed").getByText("Omani officials discuss tariffs in Muscat",{exact:true}).count(),1);
    assert.equal(await page.locator("#feed").getByText("Türkiye, Syria and Jordan sign Ottoman-era rail deal",{exact:true}).count(),0);
    await page.getByRole("button",{name:"Saved",exact:true}).click();
    await page.getByRole("link",{name:"Saved briefings",exact:true}).waitFor();
    assert.equal(await page.locator("#nSavedBriefings").getAttribute("href"),"#following/saved");

    await page.locator("#nReset").click();
    await page.locator('[data-triage="all"]').first().evaluate(button => button.click()); // reset returns to Signal
    await page.locator("#newsHeadlineMode").click();
    await page.locator('[data-view="wires"] [data-check-wire]').click();
    await page.locator("#feed").getByText("Oman announces ceasefire talks",{exact:true}).waitFor();
    // Rows fetched through the public relay show only the publisher: no relay label, no grade chip, no relay note.
    const relayRow = page.locator("#feed .item").filter({hasText:"Oman announces ceasefire talks"});
    const relayMeta=await relayRow.locator(".meta").textContent();
    assert.doesNotMatch(relayMeta,/unverified relay copy/);
    assert.match(await relayRow.locator(".meta > span").first().textContent(),/\S/); // publisher name remains
    assert.equal(await relayRow.locator(".grade").count(),0);
    assert.equal(await page.locator("#feed .grade").count(),0);
    assert.doesNotMatch(await page.locator("#wireFeedNote").textContent(),/relay/);
    for (const [url,title,credit] of [
      ["https://example.test/publisher-credit","Oman announces ceasefire talks",true],
      ["https://example.test/publisher-quote","Oman reports sanctions decision",false],
    ]) {
      const row = page.locator("#feed .item").filter({hasText:title});
      const fullHref = await row.locator("a.wire-full").getAttribute("href"); await page.evaluate(h => { location.hash = h; }, fullHref);
      await page.getByRole("heading",{name:"Reporting timeline"}).waitFor();
      const timeline = page.locator(".event-list");
      assert.match(await timeline.textContent(),/BBC News/);
      assert.equal((await timeline.textContent()).includes("Origin Reuters"),credit,url);
      await page.getByRole("link",{name:"Back to News"}).click();
    }

    await page.goto(new URL("#country/OM",base).href);
    const profile = page.getByRole("dialog");
    await profile.getByRole("heading",{name:"Oman",exact:true}).waitFor();
    assert.equal(await profile.getByText("Omani officials discuss tariffs in Muscat",{exact:true}).count(),1);
    assert.equal(await profile.getByText("Türkiye, Syria and Jordan sign Ottoman-era rail deal",{exact:true}).count(),0);
    assert.deepEqual(errors,[]);
    console.log(`${width}px: reader, publisher fallback, saved navigation, and country profile passed.`);
    await page.close();
  }
} finally {
  await browser.close();
}
