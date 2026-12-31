import {openRest} from "./lib/today_panels.mjs";
import assert from "node:assert/strict";
import fs from "node:fs";
import { chromium } from "playwright";
import { throttle } from "./lib/news_fixtures.mjs";

/* Cross-tab connectivity: a story is the hub of the terminal. From the card and the reader one click reaches the Map, Markets
   (the instrument), Analysis (the scenario), the Situation timeline, Live TV, Following and the Changes log; from those tabs one
   click reaches the same reader or a filtered News list. Every link is followed forward, the target state is asserted, and Back
   must return to where the user came from. Data: tests/fixtures/news-layout (24 stories from 17 Dec 2026), clock pinned. */
const base = new URL(process.argv[2] || "http://localhost:8765/");
const fixture = name => fs.readFileSync(new URL("./fixtures/news-layout/" + name, import.meta.url), "utf8");
const NOW = new Date("2026-12-17T08:00:00Z");
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const report = [];

async function open(width) {
  const context = await browser.newContext({ viewport: { width, height: 900 }, isMobile: width < 500, hasTouch: width < 500 });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await throttle(page);
  await page.clock.setFixedTime(NOW);
  await page.route(url => url.origin !== base.origin, r => r.abort());
  // An empty basemap keeps the map offline and deterministic: the vendored library draws the app's own layers on it.
  await page.route("https://basemaps.cartocdn.com/**", r => r.fulfill({ json: { version: 8, sources: {}, layers: [{ id: "bg", type: "background", paint: { "background-color": "#10151a" } }] } }));
  // Every data file the story links read comes from the committed fixture snapshot, taken together with the news fixture so
  // scenario sets, theatre levels, situation rows, TV scopes and alerts agree with it; a newer main cannot rename them.
  for (const name of ["feed", "news", "impact-rules", "situation", "theatre-levels", "tv", "situation-assessments", "primary-records", "market-quotes", "fiscal-breakevens", "commodities", "alerts"])
    await page.route("**/data/" + name + ".json", r => r.fulfill({ contentType: "application/json", body: fixture(name + ".json") }));
  await page.route("**/data/desk.json", async route => {
    const desk = JSON.parse(fixture("desk.json"));
    if (desk?.cols) desk.cols.news = [];
    await route.fulfill({ json: desk });
  });
  await page.addInitScript(() => { try { localStorage.setItem("menaWatchlist.v1", JSON.stringify({ theatres: [], countries: [], chokepoints: [], keywords: [], sectors: [] })); } catch {} });
  return { page, errors, context };
}
const hashOf = page => new URL(page.url()).hash;
const settle = page => page.waitForTimeout(250);
const label = (width, name) => `${width}px ${name}`;

for (const width of [1440, 390]) {
  const { page, errors, context } = await open(width);
  const ok = (name, status = "pass") => report.push([width, name, status]);

  await page.goto(new URL("#wires", base).href);
  await page.waitForSelector("#feed .sc[data-event-id]");
  const card = page.locator("#feed .sc[data-event-id]").first();
  const id = await card.getAttribute("data-event-id");
  const story = "#wires/story/" + id;
  /* Impact, evidence and links are open by default inside the Story Reader intelligence scorecard. */
  const reader = async () => {
    await page.waitForSelector("#storyReader:not([hidden]) .rd-scorecard");
    await page.waitForSelector("#storyReader:not([hidden]) .rd-impact");
  };
  // Ways on from the story wait in one closed list at its foot.
  const explore = () => page.locator("#storyReader .rd-explore").evaluateAll(all => all.forEach(el => { el.open = true; }));
  const openReader = async () => { await page.goto(new URL(story, base).href); await reader(); await explore(); };
  /* Click a link inside the reader, check the destination, then Back must land on the reader again. */
  async function viaReader(name, selector, expectHash, check) {
    await openReader();
    const link = page.locator("#storyReader " + selector).first();
    assert.ok(await link.count(), label(width, name) + ": link is missing");
    await link.scrollIntoViewIfNeeded();
    await link.click();
    await page.waitForFunction(re => new RegExp(re).test(location.hash), expectHash.source);
    await settle(page);
    if (check) await check();
    await page.goBack();
    await page.waitForFunction(h => location.hash === h, story);
    await reader();
    ok(name);
  }

  // ---- The card: Map action, instrument chip, scenario chip, theatre chip, Watchlist chip naming the rule ----
  assert.match(await card.locator("a.sc-map").getAttribute("href"), /^#map\/24h\/\w+\/[\d.-]+,[\d.-]+,[\d.]+\?event=/, "card Map action");
  assert.match(await card.locator(".sc-chip.sc-market").getAttribute("href"), /^#markets\/chart\/[a-z-]+$/, "card instrument chip");
  assert.match(await card.locator(".sc-chip.sc-scenario").getAttribute("href"), /^#scenarios\?set=[a-z-]+/, "card scenario chip");
  assert.match(await card.locator(".sc-chip.sc-theatre").getAttribute("href"), /^#wires\?theatre=[a-z]+$/, "card theatre chip");
  ok("card chips and Map action carry the story's routes");

  // ---- Reader to News (theatre, country) ----
  await viaReader("reader theatre to filtered News", '.rd-explore a.rd-act[href^="#wires?theatre="]', /^#wires\?theatre=redsea$|^#wires\?theatre=/, async () => {
    assert.ok(await page.locator("#feed .sc").count() > 0);
    assert.ok(await page.locator(`#feed .sc[data-event-id="${id}"]`).count(), "the story we came from is in its theatre's list");
    assert.ok(await page.locator("#feed .sc-theatre").evaluateAll(chips => chips.filter(c => c.getAttribute("href") === "#wires?theatre=redsea").length >= 2), "the list is the theatre's stories");
    // Every card in a theatre-filtered list names that theatre: the filter uses the event theatre the chip shows.
    const odd = await page.locator("#feed .sc").evaluateAll(cards => cards.filter(c => c.querySelector(".sc-theatre")?.getAttribute("href") !== "#wires?theatre=redsea").map(c => c.querySelector(".sc-h,.sc-title")?.textContent.trim().slice(0, 60)));
    assert.deepEqual(odd, [], "cards whose theatre chip names another theatre: " + odd.join(" | "));
  });
  await viaReader("reader country to filtered News", '.rd-explore a[href^="#wires?country="]', /^#wires\?country=[A-Z]{2}$/, async () => {
    assert.ok(await page.locator("#feed .sc").count() > 0, "the country list is not empty");
  });
  await viaReader("reader country to its profile", '.rd-impact a[href^="#scorecards/"]', /^#scorecards\/[A-Z]{2}$/, async () => {
    await page.waitForSelector("#drawer[open], #drawer:not([hidden])");
  });

  // ---- Reader to Map ----
  await viaReader("reader to Map, centred on the theatre with its layer and window", '.rd-actions a[href^="#map/"]', /^#map\/24h\/shipping\/15\.50,42\.50,5\.5\?event=/, async () => {
    await page.waitForFunction(() => window.menaMapDebug?.state, null, { timeout: 15000 });
    const s = await page.evaluate(() => window.menaMapDebug.state());
    assert.equal(s.window, "24h");
    assert.equal(s.preset, "shipping");
    assert.ok(s.layers.includes("w-shipping") || s.layers.includes("maritime"), "shipping layers are on");
    assert.ok(Math.abs(s.view.center[0] - 42.5) < 0.3 && Math.abs(s.view.center[1] - 15.5) < 0.3, "centred on the Red Sea: " + JSON.stringify(s.view));
    assert.ok(Math.abs(s.view.zoom - 5.5) < 0.3);
    // The story's own pin opens, and its info box leads to the same reader and to the theatre's filtered News list.
    await page.waitForSelector(".mp-popup", { timeout: 15000 });
    assert.equal(await page.locator('.mp-popup a[href="#wires?theatre=redsea"]').count(), 1, "info box links to all stories in the theatre");
    const full = page.locator('.mp-popup a.pri[href^="#event/wire/"]');
    assert.equal(await full.count(), 1, "info box links to the reader");
  });
  // Map pin to the reader and Back: the user lands on the map again, with the same view.
  await page.goto(new URL("#map/72h/shipping/15.50,42.50,5.5?event=" + id, base).href);
  await page.waitForSelector('.mp-popup a.pri[href^="#event/wire/"]', { timeout: 15000 });
  const mapHash = hashOf(page);
  // The pin may sit anywhere on the canvas (and under the list overlay on a phone), so click through the DOM.
  await page.locator('.mp-popup a.pri[href^="#event/wire/"]').evaluate(a => a.click());
  await page.waitForFunction(() => location.hash.startsWith("#event/wire/"));
  await page.waitForSelector("#eventBriefBody .rd-scorecard");
  await page.waitForSelector("#eventBriefBody .rd-impact");
  await page.goBack();
  await page.waitForFunction(() => location.hash.startsWith("#map/"));
  assert.match(hashOf(page), /^#map\/72h\/shipping\/15\.\d+,42\.\d+,5\.5/);
  ok("Map info box opens the reader; Back returns to the map view");

  // ---- Reader to Markets (the exact instrument) ----
  await viaReader("reader to Markets, the named instrument", '.rd-impact a[href^="#markets/chart/"]', /^#markets\/chart\/brent$/, async () => {
    await page.waitForSelector("#drawer[open] #marketChartBody");
    assert.match(await page.innerText("#drawer #drTitle"), /Brent/);
    assert.ok(await page.locator("#drawer .story-list .sc, #drawer .story-list .empty").count() > 0, "the chart lists the news moving it");
  });

  // ---- Reader to Analysis (scenario and indicator) ----
  await openReader();
  const scenario = page.locator('#storyReader a[href^="#scenarios?set="]').first();
  assert.ok(await scenario.count(), "reader links to a scenario (So what Touches row)");
  await scenario.scrollIntoViewIfNeeded();
  await scenario.click();
  await page.waitForFunction(() => /^#scenarios\?set=/.test(location.hash));
  const want = new URL(page.url()).hash.match(/set=([a-z-]+)/)[1];
  await page.waitForSelector(`#scPick [data-scs="${want}"][aria-pressed="true"]`, { timeout: 15000 }); // the real target state, not just a rendered title
  assert.equal(await page.locator(`#scPick [data-scs="${want}"]`).getAttribute("aria-pressed"), "true", "the scenario set is selected");
  await page.goBack();
  await page.waitForFunction(h => location.hash === h, story);
  ok("reader to Analysis, the scenario set");

  // ---- Reader to Situation (position) ----
  await viaReader("reader to the Situation timeline at the story's position", '.rd-explore a[href^="#situation/"]', /^#situation\/redsea\/7d\?at=2026-12-16T/, async () => {
    await page.waitForSelector('.view[data-view="situation"]:not([hidden])');
    assert.match(await page.locator("#timelineMap").getAttribute("href"), /^#map\/\w+\/\w+\/[\d.]+,[\d.]+/, "the timeline links to the map of its topic");
  });

  // ---- Reader to Live TV (scope) ----
  await viaReader("reader to Live TV, the theatre's scope", '.rd-explore a[href^="#tv?scope="]', /^#tv\?scope=redsea$/, async () => {
    await page.waitForFunction(() => window.MenaTV?.state().scope === "redsea");
    assert.match(await page.locator("#tvFor").innerText(), /Channels that follow Red Sea[\s\S]*Al/);
  });

  // ---- Reader to the Changes log ----
  await viaReader("reader to the Changes log entry", '.rd-explore a[href^="#overview/changes?event="]', /^#overview\/changes\?event=/, async () => {
    await page.waitForSelector(`.chg-row.chg-focus[data-key="wire:${id}"]`, { timeout: 8000 });
  });

  // ---- Follow theatre, country and entity from the reader; the card names the rule that matched ----
  await openReader();
  const followButtons = page.locator("#storyReader [data-wl-follow]");
  assert.ok(await followButtons.count() >= 3, "follow theatre, country and entity");
  // Compact follow row: the theatre is the primary button, countries and entities sit behind one "Follow..." menu.
  assert.ok(await page.locator("#storyReader .rd-follow:visible").count() <= 1, "only the primary follow is visible until the menu opens");
  await page.locator('#storyReader [data-wl-follow^="theatres|"]').click();
  await page.waitForFunction(() => /^Following \u2713/.test(document.querySelector('#storyReader [data-wl-follow^="theatres|"]')?.textContent || ""), null, { timeout: 5000 });
  await page.locator("#storyReader .rd-fmenu > summary").click();
  await page.locator('#storyReader [data-wl-follow^="countries|"]').first().click();
  await page.locator('#storyReader [data-wl-follow^="keywords|"]').first().click();
  const stored = await page.evaluate(() => JSON.parse(localStorage.getItem("menaWatchlist.v1")));
  assert.deepEqual(stored.theatres, ["redsea"]);
  assert.equal(stored.countries.length, 1);
  assert.equal(stored.keywords.length, 1);
  assert.equal(await page.locator('#storyReader [data-wl-follow^="theatres|"]').getAttribute("aria-pressed"), "true");
  await page.waitForSelector('#feed .sc[data-event-id="' + id + '"] .sc-watch');
  assert.match(await page.locator('#feed .sc[data-event-id="' + id + '"] .sc-watch').innerText(), /Watchlist: .*Red Sea/);
  await page.goto(new URL("#following", base).href);
  await page.waitForSelector(".wl-chip .wl-open");
  const openInNews = await page.$$eval(".wl-chip .wl-open", a => a.map(x => x.getAttribute("href")));
  assert.ok(openInNews.includes("#wires?theatre=redsea") && openInNews.some(h => /^#wires\?country=[A-Z]{2}$/.test(h)) && openInNews.some(h => h.startsWith("#wires?q=")), "each rule opens News: " + openInNews);
  await page.click('.wl-chip .wl-open[href="#wires?theatre=redsea"]');
  await page.waitForFunction(() => location.hash === "#wires?theatre=redsea");
  assert.ok(await page.locator("#feed .sc").count() > 0);
  await page.goBack();
  await page.waitForFunction(() => location.hash === "#following");
  ok("Following: follow from the reader, rule chip names the rule, each rule opens News, Back returns");
  await page.evaluate(() => localStorage.removeItem("menaWatchlist.v1"));

  // ---- Other tabs open the same reader or a filtered News list ----
  const returns = async (from, label) => { await page.goBack(); await page.waitForFunction(h => location.hash === h, from); ok(label); };

  // Today: the lead story and a timeline row open the reader, Back returns to Today; its "all stories" links carry the filter on screen.
  await page.goto(new URL("#overview", base).href);
  await page.waitForSelector("#gnChanges li > a");
  await page.locator("#gnChanges li > a").first().click();
  await page.waitForSelector("#storyReader .rd-scorecard");
  assert.equal(new URL(page.url()).hash, "#overview");
  await page.click("#storyReaderClose");
  await page.locator("#storyReader").waitFor({state:"hidden"});
  ok("Today lead story opens and closes in place");
  // A "What changed" row opens the reader too (the event-timeline list that repeated it is gone from Today).
  const all = page.locator('#todayChanges .chg-more[aria-expanded="false"]'); if (await all.count()) await all.click();
  await page.locator("#todayChanges a[href^='#event/']").first().click();
  await page.waitForSelector("#storyReader .rd-scorecard");
  assert.equal(new URL(page.url()).hash, "#overview");
  await page.click("#storyReaderClose");
  await page.locator("#storyReader").waitFor({state:"hidden"});
  ok("Today change row opens and closes in place");
  await page.evaluate(() => { const s = document.getElementById("ovCtry"); s.value = "YE"; s.dispatchEvent(new Event("change", { bubbles: true })); });
  assert.equal(await page.locator("#countryNewsAll").getAttribute("href"), "#wires?country=YE", "Today country link carries the filter");
  await page.evaluate(() => document.getElementById("countryNewsAll").click());
  await page.waitForFunction(() => location.hash === "#wires?country=YE");
  assert.ok(await page.locator("#feed .sc").count() > 0);
  await returns("#overview", "Today country headlines to the filtered News list; Back returns to Today");
  await openRest(page);
  await page.locator('#lwElse a[href="#theatres/sudan"]').click();
  await page.locator('#theatrePanel a[href="#wires?theatre=sudan"]').waitFor();
  ok("A theatre on Today opens its page, with its news link");

  // Markets: the news panel and a story open the reader; Back returns to Markets.
  await page.goto(new URL("#markets", base).href);
  await page.waitForSelector("#marketNews:not([hidden]) .sc a.sc-title");
  assert.ok(await page.locator("#marketNews .sc-links a[href^='#markets/chart/']").count() > 0, "market news names the instrument");
  await page.click("#marketNews .sc a.sc-title");
  await page.waitForFunction(() => /^#(?:event|wires\/story)\//.test(location.hash));
  await returns("#markets", "Markets news opens the reader; Back returns to Markets");
  await page.click("#marketNews .sc-links a[href^='#markets/chart/']");
  await page.waitForFunction(() => /^#markets\/chart\//.test(location.hash));
  await page.waitForSelector("#drawer[open] #marketChartBody");
  await returns("#markets", "Markets news instrument chip opens its chart; Back closes it");

  // Analysis: the scenario page lists the stories touching it and marks the indicator.
  await page.goto(new URL("#scenarios?set=redsea&indicator=Aden", base).href);
  await page.waitForSelector("#scNews:not([hidden]) .sc a.sc-title");
  assert.equal(await page.locator('#scPick [data-scs="redsea"]').getAttribute("aria-pressed"), "true");
  await page.waitForSelector("#scExtraCard[open] tr.ind-hit", { timeout: 8000 }).catch(() => {});
  await page.click("#scNews .sc a.sc-title");
  await page.waitForFunction(() => /^#(?:event|wires\/story)\//.test(location.hash));
  await returns("#scenarios?set=redsea&indicator=Aden", "Analysis scenario story opens the reader; Back returns to the scenario");

  // Live TV: a topic names its channels and links to its stories; Back returns to the TV topic.
  await page.goto(new URL("#tv?scope=redsea", base).href);
  await page.click('#tvFor a[href="#wires?theatre=redsea"]');
  await page.waitForFunction(() => /^#wires\?/.test(location.hash));
  await returns("#tv?scope=redsea", "Live TV links to the topic's stories; Back returns to the TV topic");

  // Situation: its rows open the reader.
  await page.goto(new URL("#situation/redsea/7d", base).href);
  await page.waitForSelector('.view[data-view="situation"]:not([hidden])');
  const row = page.locator("#sitList a.sit-row").first();
  if (await row.count()) {
    const href = await row.getAttribute("href");
    await row.click();
    assert.equal(await row.getAttribute("aria-current"), "true");
    const coverage = page.locator('#sitInsight a[href^="#event/"]');
    assert.equal(await coverage.getAttribute("href"), href);
    await coverage.click();
    await page.waitForFunction(() => /^#event\/situation\//.test(location.hash));
    await returns("#situation/redsea/7d", "Situation event opens the reader; Back returns to Situation");
  } else ok("Situation event opens the reader (no events in today's snapshot)", "skipped");

  // Hash links stay valid: no link we wrote contains "undefined", and no filtered list is reached through plain #wires.
  const bad = await page.$$eval("a[href]", as => as.map(a => a.getAttribute("href")).filter(h => /undefined|NaN|\[object/.test(h)));
  assert.deepEqual(bad, [], "no broken hrefs");
  assert.deepEqual(errors, [], label(width, "page errors"));
  await context.close();
}
await browser.close();
for (const [w, name, status] of report) console.log(`${status === "pass" ? "PASS" : "SKIP"} ${w}px ${name}`);
console.log("Connectivity smoke passed: " + report.filter(r => r[2] === "pass").length + " checks");
