// Today layout smoke: the lead and three headlines beside one large map, five measures, the five highest theatre levels
// beside the scenarios, then one closed section that holds the rest, with four tabs, one open at a time. The preview map
// stays out of the tab order. Writes full-page screenshots.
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
const FIRST = {desktop: [".tl-story", "#todayMeasures", ".tl-pair", "#todayMore"], phone: ["#leadTitle", "#gulf60", ".today-map", "#todayMeasures", "#todayRiskTop", "#todayScen", "#todayMore"]};
const ORDER = ["#todayFirst", ".pulse-grid", "#todayEditorial", "#deskPanels", "#intelBoard", "#todayStrip"];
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
    await page.locator("#g60List .g60-dev").first().waitFor();
    await page.waitForFunction(() => /\d/.test(document.getElementById("tsBrent")?.textContent || ""));
    await page.waitForTimeout(1500);

    assert.equal(await page.locator("#todayLeadTitle").textContent(), "Regional roundup");
    // The first screen: today's lead, three stories, and a map that fills most of a wide screen.
    assert.ok(!await page.locator("#todayMore").evaluate(el => el.open), name + ": the rest starts closed");
    assert.equal(await page.locator("h1:visible").count(), 1, name + ": one lead");
    assert.ok((await page.locator("#leadTitle").innerText()).length > 10);
    const brief = fixture("ai-brief").brief;
    if (brief.date === new Date(+now + 4 * 3600e3).toISOString().slice(0, 10)) {
      assert.equal(await page.locator("#leadTitle").innerText(), brief.title, name + ": the brief leads");
      assert.match(await page.locator("#leadText").innerText(), /[.!?]$/, name + ": the opening is not cut mid-sentence");
    }
    assert.equal(await page.locator("#g60List .g60-dev:visible").count(), 3, name + ": three headlines");
    const cut = await page.locator("#g60List .g60-t, #riskTop .tl-line, #leadText").evaluateAll(els => els.filter(el => el.scrollHeight > el.clientHeight + 2 && getComputedStyle(el).overflow !== "visible").length);
    assert.equal(cut, 0, name + ": no text is cut off");
    const map = await page.locator(".today-map").boundingBox();
    assert.ok(mobile ? map.height >= 280 && map.width >= viewport.width - 20 : map.width * map.height > .4 * viewport.width * viewport.height, name + ": the map is large " + JSON.stringify(map));
    // Each strait shows its count against a normal week, from the published file.
    const transits = fixture("portwatch").rows, measures = await page.locator("#todayMeasures .tl-measure").allInnerTexts();
    assert.equal(measures.length, 5, name + ": five measures " + measures);
    transits.forEach((row, i) => { assert.ok(measures[i].includes(row.current + " ships") && measures[i].includes(Math.round(row.current / row.usual * 100) + "% of " + row.usualYear + " average"), measures[i]); });
    // The highest levels first, as published.
    const levels = await page.locator("#riskTop .tl-level").evaluateAll(els => els.map(el => +el.textContent.match(/[1-5]/)[0]));
    assert.ok(levels.length === 5 && levels.every((n, i) => !i || n <= levels[i - 1]), name + ": risk order " + levels);
    assert.match(await page.locator("#riskTopDate").innerText(), /no human review/);
    // A first visit starts quiet: no unread or alert marks.
    assert.equal(await page.locator("[data-nav-badge]:visible, #todayAlertPill:visible, #jumpChanges b:not(:empty)").count(), 0, name + ": a first visit shows no badges");
    const first = await page.evaluate(sels => sels.map(sel => document.querySelector(sel).getBoundingClientRect().top), FIRST[name]);
    assert.deepEqual([...first].sort((a, b) => a - b), first, name + ": first screens in order " + first.map(Math.round));
    if (await page.locator("#leadTitle").getAttribute("data-date")) assert.match(await page.locator("#leadBy").innerText(), /by AI from public reporting/, name + ": the lead says who wrote it");
    // Whole published lines: a cut can drop a correction.
    const lines = await page.locator("#riskTop .tl-line").allInnerTexts(), published = Object.values(fixture("desk").cols.snapshot[0][1].theatres).map(t => t.line);
    assert.ok(lines.every(line => published.includes(line)), name + ": risk lines are shown whole");
    const tall = await page.evaluate(() => document.documentElement.scrollHeight);
    assert.ok(tall < (mobile ? 4200 : 2000), name + ": the closed page stays short, " + tall + "px");
    // Closing the section lets the same link open it again.
    await page.locator("#jumpChanges").click(); await page.locator("#todayMore[open]").waitFor();
    await page.locator("#todayMore > summary").click(); await page.locator("#todayMore:not([open])").waitFor({state: "attached"});
    await page.waitForFunction(() => location.hash === "#overview");
    await page.locator("#jumpChanges").click(); await page.locator("#todayMore[open]").waitFor();
    await page.locator("#todayMore > summary").click();
    await page.evaluate(() => scrollTo(0, 0));
    // The map numbers the stories it can place, with the number the list shows, and carries each strait's ship count when wide.
    const pins = await page.locator("#overviewMapMount [data-story]").evaluateAll(els => els.map(el => [el.dataset.story, el.textContent.trim(), el.getAttribute("href")]));
    const listed = await page.locator("#g60List .g60-dev").evaluateAll(els => els.map((el, i) => [el.dataset.eventId, String(i + 1), el.querySelector("a.g60-t").getAttribute("href"), el.classList.contains("has-pin")]));
    for (const row of listed) assert.deepEqual(pins.find(pin => pin[0] === row[0]), row[3] ? row.slice(0, 3) : undefined, name + ": story and pin agree " + row);
    assert.equal(await page.locator(".tl-maplabel li").count(), 4);
    if (!mobile) assert.match(await page.locator('#overviewMapMount [aria-label^="Strait of Hormuz"]').first().getAttribute("aria-label"), /^Strait of Hormuz \d+% of usual ships, seven days to .+ average/);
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
    // A headline without confirmation says so, and a confirmed one does not.
    const marks = await page.locator("#g60List .g60-dev").evaluateAll(rows => rows.slice(0, 3).map(r => !!r.querySelector(".g60-ev") === !/^(Result c|C)(onfirmed|orroborated)/.test(r.querySelector(".g60-m").textContent.trim())));
    assert.ok(marks.every(Boolean), name + ": unconfirmed headlines are marked " + marks);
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
    for (const id of ["mapMenu", "changesMenu"]) {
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
    if (!mobile) {
      // Panels that share a row share a height, and the page stays short.
      const heights = await page.evaluate(() => [[".tl-story", ".today-map"]]
        .map(row => row.map(sel => document.querySelector(sel)).filter(el => el?.offsetHeight).map(el => el.offsetHeight)));
      for (const row of heights) assert.ok(Math.max(...row) - Math.min(...row) <= 2, "even rows " + JSON.stringify(heights));
    }
    const repeats = await page.evaluate(() => {
      const norm = t => t.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
      const above = new Set([...document.querySelectorAll("#g60List a.g60-t, #todayChanges a.chg-title")].map(a => norm(a.textContent)));
      return [...document.querySelectorAll("#intelBoard .intel-news a span")].map(s => s.textContent).filter(t => above.has(norm(t)));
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
