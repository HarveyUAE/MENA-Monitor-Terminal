// Today layout smoke: one page with every panel open (no panel switch, no "More" section, no 60-second briefing that
// repeats the brief), panels in reading order, Brent at the start of the market strip, corridor lists that do not
// repeat the headlines above them, and the preview map kept out of the tab order. Writes full-page screenshots.
// Usage: node tests/today_layout_smoke.mjs [baseUrl] [outDir]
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
const ORDER = ["#todayFirst", "#todayStrip", "#intelBoard", ".pulse-grid", ".hub-exec-row", ".hub-geo-grid", ".today-utility", ".pulse-impact", ".today-briefing"];
try {
  for (const [name, viewport, mobile] of [["desktop", {width: 1440, height: 900}, false], ["phone", {width: 390, height: 844}, true]]) {
    const ctx = await browser.newContext({viewport, isMobile: mobile, hasTouch: mobile});
    const page = await ctx.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.clock.setFixedTime(now);
    await page.route(url => url.origin !== base.origin, route => route.abort());
    await page.goto(new URL("#overview", base).href);
    await page.locator("#tsLights button[data-dive]").first().waitFor();
    await page.locator("#g60List .g60-dev").first().waitFor();
    await page.waitForFunction(() => /\d/.test(document.getElementById("tsBrent")?.textContent || ""));
    await page.waitForTimeout(1500);

    // One page: nothing behind a panel switch, no repeated briefing, no "More" section.
    assert.equal(await page.locator("#deskPanels, [data-panel], [data-panel-group], #todayEditorial, #jumpBrief, #openDives").count(), 0, name + ": no panel switch or 60-second briefing");
    const heads = await page.locator('[data-view="overview"] h2').evaluateAll(hs => hs.filter(h => !h.closest("[hidden]")).map(h => h.textContent.trim()));
    assert.ok(!heads.some(h => /^More /.test(h) || /60-second/i.test(h)), name + ": headings " + heads.join(" | "));
    assert.equal(await page.locator("#todayLeadTitle").textContent(), "Regional roundup");

    // Reading order: first screen, then theatre risk, theatre intelligence, markets and scenarios, brief, indicators and TV, utilities, roundup.
    const tops = await page.evaluate(sels => sels.map(sel => document.querySelector(sel)?.getBoundingClientRect().top ?? NaN), ORDER);
    assert.ok(tops.every(Number.isFinite), name + ": every panel present " + tops);
    assert.deepEqual([...tops].sort((a, b) => a - b), tops, name + ": panels in reading order " + tops.map(Math.round));
    for (const sel of ["#watchBroadcastCard", "#todayChokeFreight", "#todayBreakevens", "#todayImpl", "#todayNext", "#todayRisk"])
      assert.ok(await page.locator(sel).evaluate(el => !el.closest("[hidden]")), name + ": " + sel + " is on the page");

    // Brent leads the strip and is in view at load.
    const tape = await page.evaluate(() => {
      const t = document.getElementById("regionalTape"), b = document.getElementById("tsBrent");
      const tr = t.getBoundingClientRect(), br = b.getBoundingClientRect();
      return {scroll: t.scrollLeft, visible: br.left >= tr.left - 1 && br.left < tr.right};
    });
    assert.ok(tape.scroll === 0 && tape.visible, name + ": Brent is in view at the start of the strip " + JSON.stringify(tape));

    // Headlines: more than one row, one name for the event scale.
    if (await page.locator(".event-severity").count())
      assert.match(await page.locator(".event-severity").first().innerText(), /^Severity \d · /i);
    // Theatre intelligence: each card has its picture, a level badge per theatre, strait status and weekly ships.
    assert.equal(await page.locator("#intelBoard > h2").textContent(), "Theatre intelligence");
    assert.equal(await page.locator("#intelBoard .sea-photo:visible").count(), 2, name + ": both theatre cards show their picture");
    assert.ok((await page.locator("#intelBoard .sea-photo").first().evaluate(el => getComputedStyle(el).backgroundImage)).includes("sea-lanes.webp"));
    assert.equal(await page.locator("#intelBoard .badge").count(), 3, name + ": Hormuz, Iran and Red Sea levels");
    assert.equal(await page.locator("#intelBoard .intel-levels .num").count(), 2, name + ": weekly ship counts");
    if (!mobile) {
      // Panels that share a row share a height, and the page stays short.
      const heights = await page.evaluate(() => [["[data-corridor=hormuz]", "[data-corridor=redsea]"], ["#todayMkt", "#todayScen"], [document.querySelector(".hub-brief-col").offsetHeight ? ".hub-brief-col" : "#todayBrief", "#todayImpl"], ["#todayChokeFreight", "#todayBreakevens", "#watchBroadcastCard"]]
        .map(row => row.map(sel => document.querySelector(sel)).filter(el => el?.offsetHeight).map(el => el.offsetHeight)));
      for (const row of heights) assert.ok(Math.max(...row) - Math.min(...row) <= 2, "even rows " + JSON.stringify(heights));
    }
    // Theatre headlines are shown whole, and the six priority levels are on a laptop's first screen.
    const cut = await page.locator("#intelBoard .intel-headlines a span").evaluateAll(es => es.filter(e => e.scrollHeight > e.clientHeight + 1).map(e => e.textContent));
    assert.deepEqual(cut, [], name + ": theatre headlines are not cut off");
    if (!mobile) {
      const levels = await page.locator("#tsLights").evaluate(el => el.getBoundingClientRect().bottom + scrollY);
      assert.ok(levels <= viewport.height, "risk levels end at " + levels);
      const straits = await page.locator("#todayLadder a").evaluateAll(es => es.map(e => e.offsetHeight));
      assert.ok(straits.length && straits.every(h => h <= 30), "one line per strait " + straits);
    }
    const repeats = await page.evaluate(() => {
      const norm = t => t.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
      const above = new Set([...document.querySelectorAll("#g60List a.g60-t, #todayChanges a.chg-title")].map(a => norm(a.textContent)));
      return [...document.querySelectorAll("#intelBoard .intel-headlines a span")].map(s => s.textContent).filter(t => above.has(norm(t)));
    });
    assert.deepEqual(repeats, [], name + ": corridor lists do not repeat headlines above");

    // The preview map is for the eye: its pins are not tab stops.
    const mapStops = await page.locator('#overviewMapMount a:not([tabindex="-1"]):not(.crossing-tag)').count();
    assert.ok(mapStops <= 3, name + ": preview map adds " + mapStops + " tab stops");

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
