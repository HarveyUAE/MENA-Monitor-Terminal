// Today layout smoke: the situation first (gulf_now_smoke.mjs checks what is in it), then one closed section that holds the
// rest, with four tabs, one open at a time. Writes full-page screenshots.
// Usage: node tests/today_layout_smoke.mjs [baseUrl] [outDir]
import {openPanel, openMenu, openRest} from './lib/today_panels.mjs';
import assert from "node:assert/strict";
import {mkdirSync, readFileSync} from "node:fs";
import {chromium} from "playwright";

const base = new URL(process.argv[2] || "http://localhost:8765/");
const OUT = (process.argv[3] || "tests/out") + "/";
mkdirSync(OUT, {recursive: true});
const fixture = name => JSON.parse(readFileSync(new URL("../data/" + name + ".json", import.meta.url)));
const feed = fixture("feed");
const now = new Date(Date.parse(feed.lastSuccessfulCheck || feed.checkedAt) + 15 * 60000);
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? {executablePath: process.env.CHROMIUM_PATH} : {});
const ORDER = ["#todayMeasures", "#todayFirst", ".pulse-grid", "#todayEditorial", "#deskPanels", "#intelBoard", "#todayStrip"];
const TABS = {brief: ["#todayBrief", "#todayImpl"], indicators: ["#regionalTape", "#watchBroadcastCard", "#todayChokeFreight", "#todayBreakevens", "#todayNext", "#todayRisk"], regional: [".today-briefing"], theatres: ["#intelBoard", "#todayStrip"]};
try {
  for (const [name, viewport, mobile] of [["desktop", {width: 1440, height: 900}, false], ["phone", {width: 390, height: 844}, true]]) {
    const ctx = await browser.newContext({viewport, isMobile: mobile, hasTouch: mobile});
    const page = await ctx.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.clock.setFixedTime(now);
    await page.route(url => url.origin !== base.origin, route => route.abort());
    await page.goto(new URL("#overview", base).href);
    await page.locator("#gnChanges li[data-event-id]").first().waitFor();
    await page.waitForFunction(() => /\d/.test(document.getElementById("tsBrent")?.textContent || ""));
    await page.waitForTimeout(1500);

    assert.equal(await page.locator("#todayLeadTitle").textContent(), "Regional roundup");
    assert.ok(!await page.locator("#todayMore").evaluate(el => el.open), name + ": the rest starts closed");
    assert.equal(await page.locator("h1:visible").count(), 1, name + ": one heading");
    // Each strait shows its count against a normal week, from the published file.
    const transits = fixture("portwatch").rows, measures = await page.locator("#todayMeasures .tl-measure").allTextContents();
    assert.equal(measures.length, 5, name + ": five measures " + measures);
    transits.forEach((row, i) => { assert.ok(measures[i].includes(row.current + " ships") && measures[i].includes(Math.round(row.current / row.usual * 100) + "% of " + row.usualYear + " average"), measures[i]); });
    // A first visit starts quiet: no unread or alert marks.
    assert.equal(await page.locator("[data-nav-badge]:visible, #todayAlertPill:visible, #jumpChanges b:not(:empty)").count(), 0, name + ": a first visit shows no badges");
    const tall = await page.evaluate(() => document.documentElement.scrollHeight);
    assert.ok(tall < (mobile ? 4200 : 2000), name + ": the closed page stays short, " + tall + "px");
    // Closing the section lets the same link open it again.
    await page.locator("#jumpChanges").click(); await page.locator("#todayMore[open]").waitFor();
    await page.locator("#todayMore > summary").click(); await page.locator("#todayMore:not([open])").waitFor({state: "attached"});
    await page.waitForFunction(() => location.hash === "#overview");
    await page.locator("#jumpChanges").click(); await page.locator("#todayMore[open]").waitFor();
    await page.locator("#todayMore > summary").click();
    await page.evaluate(() => scrollTo(0, 0));
    // Live TV: nothing streams until asked for; it opens on the map, closes back into its card, and is remembered on a wide screen only.
    const players = () => page.locator("#watchBroadcastCard :is(iframe, video)").count();
    assert.equal(await players(), 0, name + ": no stream on arrival");
    await page.locator("#mapTvOpen").click();
    await page.locator("#mapTv #watchBroadcastCard").waitFor();
    await page.waitForFunction(() => document.querySelectorAll("#mapTv :is(iframe, video)").length === 1);
    assert.ok(await page.locator("#mapTvClose").evaluate(el => el === document.activeElement), name + ": focus follows into the player");
    assert.match(await page.locator("#mapTv .tv-own").innerText(), /funded|owned|\w/, name + ": the player says who funds the channel");
    await page.keyboard.press("Escape");
    assert.equal(await players(), 0, name + ": closing stops the stream");
    assert.equal(await page.locator("#todayMore #watchBroadcastCard").count(), 1, name + ": the card goes back");
    assert.ok(await page.locator("#mapTvOpen").evaluate(el => el === document.activeElement));
    await page.screenshot({path: OUT + "today-lead-" + name + ".png", fullPage: true});
    await openRest(page);
    await page.locator("#tsLights button[data-dive]").first().waitFor();
    const changes = await page.locator("#todayChanges").evaluate(el => el.scrollHeight <= el.clientHeight + 1);
    assert.ok(changes, name + ": What changed shows its rows without a scrolling box");
    assert.match(await page.locator("#glanceBrent").innerText(), /Brent crude\s+\$\d/);
    await page.locator("#glanceBrent").click();
    assert.ok(await page.locator("#regionalTape").isVisible(), name + ": Brent opens the indicators");
    await openPanel(page, "theatres");
    // The briefing is one line and opens in place.
    const minute = page.locator("#todayEditorial details");
    assert.ok(!await minute.evaluate(el => el.open));
    await minute.locator("summary").click();
    assert.ok(await minute.evaluate(el => el.open && el.offsetHeight > 100), name + ": the briefing opens");
    await minute.locator("summary").click();

    // Reading order: first row, markets and scenarios, briefing line, tabs, then the open tab.
    const tops = await page.evaluate(sels => sels.map(sel => document.querySelector(sel)?.getBoundingClientRect().top ?? NaN), ORDER);
    assert.ok(tops.every(Number.isFinite), name + ": every panel present " + tops);
    assert.deepEqual([...tops].sort((a, b) => a - b), tops, name + ": panels in reading order " + tops.map(Math.round));
    for (const [tab, sels] of Object.entries(TABS)) {
      await openPanel(page, tab);
      for (const sel of sels) assert.ok(await page.locator(sel).first().isVisible(), name + ": " + tab + " shows " + sel);
      assert.equal(await page.locator('[data-panel-group]:not([data-panel-group="' + tab + '"]):visible').count(), 0, name + ": one tab at a time");
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), name + ": " + tab + " has no sideways scroll");
    }
    // The menus open on screen and close with Escape.
    for (const id of ["changesMenu"]) {
      await openMenu(page, id);
      const box = await page.locator("#" + id + " > :not(summary)").boundingBox();
      assert.ok(box.x >= 0 && box.x + box.width <= viewport.width, name + ": " + id + " fits " + JSON.stringify(box));
      await page.keyboard.press("Escape");
      assert.ok(!await page.locator("#" + id).evaluate(el => el.open), name + ": Escape closes " + id);
    }

    // Theatre intelligence: each card has its picture, level, three figures and latest updates.
    assert.equal(await page.locator("#intelBoard h2").textContent(), "Featured theatres");
    assert.match(await page.locator("#intelBoard .intel-scope").textContent(), /^2 corridors, covering \d+ of 11 theatres$/);
    assert.equal(await page.locator("#intelBoard .today-section-head a").textContent(), "All 11 theatres →");
    assert.equal(await page.locator("#intelBoard .sea-photo:visible").count(), 2, name + ": both theatre cards show their picture");
    assert.ok((await page.locator("#intelBoard .sea-photo").first().evaluate(el => getComputedStyle(el).backgroundImage)).includes("sea-lanes.webp"));
    assert.equal(await page.locator("#intelBoard h3 .badge").count(), 2, name + ": a level on each card");
    assert.equal(await page.locator("#intelBoard .intel-facts li").count(), 6, name + ": three figures on each card");
    assert.ok(await page.locator("#intelBoard .intel-news li").count() >= 2, name + ": latest updates");
    const repeats = await page.evaluate(() => {
      const norm = t => t.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
      const above = new Set([...document.querySelectorAll("#gnChanges li > a, #todayChanges a.chg-title")].map(a => norm(a.textContent)));
      return [...document.querySelectorAll("#intelBoard .intel-news a span")].map(s => s.textContent).filter(t => above.has(norm(t)));
    });
    assert.deepEqual(repeats, [], name + ": corridor lists do not repeat headlines above");

    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), name + ": no sideways scroll");
    // Panels below the fold use content-visibility:auto, which a full-page capture leaves blank. Draw them all for the picture.
    await page.addStyleTag({content: ".view[data-view=overview] > * { content-visibility: visible !important; }"});
    await page.waitForTimeout(300);
    await page.screenshot({path: OUT + "today-layout-" + name + ".png", fullPage: true});
    await page.screenshot({path: OUT + "today-layout-" + name + "-first-screen.png"});
    assert.deepEqual(errors, []);
    await ctx.close();
  }
  console.log("Today layout passed at desktop and phone widths");
} finally {
  await browser.close();
}
