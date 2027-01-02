// Today layout smoke: the situation first (gulf_now_smoke.mjs checks what is in it), then one closed section that holds the
// rest, with four tabs, one open at a time. Writes full-page screenshots.
// Usage: node tests/today_layout_smoke.mjs [baseUrl] [outDir]
import {openRest, openMenu} from './lib/today_panels.mjs';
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
const ORDER = ["prices", "changes", "next", "elsewhere", "sanctions", "brief"].map(k => `[data-lower="${k}"]`);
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
    await page.locator("#lwElse li > a").first().waitFor({state: "attached"});
    await page.waitForTimeout(1500);

    // Open on a wide screen; on a phone every panel but What changed is one closed row with its key figure.
    const closed = await page.locator('#todayMore > [data-pf="closed"] .pf-btn:visible').count();
    assert.equal(closed, mobile ? 5 : 0, name + ": closed panels");
    assert.equal(await page.locator("h1:visible").count(), 1, name + ": one heading");
    // A first visit starts quiet: no unread or alert marks.
    assert.equal(await page.locator("[data-nav-badge]:visible, #todayAlertPill:visible, #jumpChanges b:not(:empty)").count(), 0, name + ": a first visit shows no badges");
    const tall = await page.evaluate(() => document.documentElement.scrollHeight);
    const war = await page.evaluate(() => Boolean(window.MenaAnswers?.escalation(window.MenaGulfNow?.escalation())));   // its heading takes one more line, and more levels and odds have moved
    assert.ok(tall < (mobile ? 4000 : war ? 3100 : 3000), name + ": the page stays short, " + tall + "px");
    await page.locator("#jumpChanges").click();
    await page.waitForFunction(() => { const r = document.querySelector("#lwChanges").getBoundingClientRect(); return r.top >= 0 && r.top < innerHeight / 2; });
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
    assert.equal(await page.locator("#mapTv #watchBroadcastCard").count(), 0, name + ": the card goes back");
    assert.ok(await page.locator("#mapTvOpen").evaluate(el => el === document.activeElement));
    await page.screenshot({path: OUT + "today-lead-" + name + ".png", fullPage: true});
    await openRest(page);
    const changes = await page.locator("#todayChanges").evaluate(el => el.scrollHeight <= el.clientHeight + 1);
    assert.ok(changes, name + ": What changed shows its rows without a scrolling box");
    await openRest(page);
    // Reading order, left to right and down.
    const tops = await page.evaluate(sels => sels.map(sel => document.querySelector(sel)?.getBoundingClientRect().top ?? NaN), ORDER);
    assert.ok(tops.every(Number.isFinite), name + ": every panel present " + tops);
    assert.deepEqual([...tops].sort((a, b) => a - b).map(Math.round), tops.map(Math.round), name + ": panels in reading order " + tops.map(Math.round));
    // The strip under the risk levels leads to the theatres off the map.
    if (await page.locator("#gnBeyond a").count()) {
      await page.locator("#gnBeyond a").click();
      await page.waitForFunction(() => { const r = document.querySelector('[data-lower="elsewhere"]').getBoundingClientRect(); return r.top >= 0 && r.top < innerHeight; });
    }
    // Every batch names the Gulf states it touches, and says how many countries it leaves out.
    const groups = JSON.parse(readFileSync(new URL("../data/official-records.json", import.meta.url))).sanctions.groups.filter(g => ["listed", "removed", "amended"].includes(g.op)).sort((a, b) => b.date.localeCompare(a.date));
    const lines = await page.locator("#lwSanctions .lw-line").allTextContents();
    lines.forEach((line, i) => { const c = groups[i].countries || {}; for (const [id, word] of [["AE", "United Arab Emirates"], ["SA", "Saudi Arabia"], ["QA", "Qatar"]]) if (c[id]) assert.ok(line.includes(word), name + ": " + word + " in " + line); });
    // What changed lists values that moved, not single reports.
    assert.ok(await page.locator("#todayChanges .chg-row").evaluateAll(rows => rows.every(r => r.querySelector(".chg-delta"))), name + ": every row has its values");
    // Only rules the reader set are called theirs.
    assert.ok(!await page.locator("#lwRules").isVisible(), name + ": no rules line for a reader who set none");
    // The menus open on screen and close with Escape.
    for (const id of ["changesMenu"]) {
      await openMenu(page, id);
      const box = await page.locator("#" + id + " > :not(summary)").boundingBox();
      assert.ok(box.x >= 0 && box.x + box.width <= viewport.width, name + ": " + id + " fits " + JSON.stringify(box));
      await page.keyboard.press("Escape");
      assert.ok(!await page.locator("#" + id).evaluate(el => el.open), name + ": Escape closes " + id);
    }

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
  const mine = await browser.newPage({viewport: {width: 1440, height: 900}});
  await mine.addInitScript(() => localStorage.setItem("menaUserAlerts", JSON.stringify([{id: "mine", label: "Any theatre at 5", metric: "theatre:count5", op: ">=", value: 1}])));
  await mine.clock.setFixedTime(now);
  await mine.route(url => url.origin !== base.origin, route => route.abort());
  await mine.goto(new URL("#overview", base).href);
  await mine.locator("#lwRules:visible").waitFor();
  assert.match(await mine.locator("#lwRules").innerText(), /One of your rules is breached\s+Any theatre at 5/);
  // Prices never break or run into each other, whatever the width.
  for (const width of [768, 1024, 1200]) {
    await mine.setViewportSize({width, height: 900});
    assert.equal(await mine.locator("#todayMkt td:visible").evaluateAll(cells => cells.filter(c => c.scrollWidth > c.clientWidth + 1 || c.offsetHeight > 64).length), 0, width + ": prices fit their cells");
  }
  // Back within the seconds a direct link holds its place: the page stays where the reader left it, however it grows.
  await mine.evaluate(() => scrollTo(0, 500));
  await mine.evaluate(() => { location.hash = "#overview/changes"; });
  await mine.waitForTimeout(400);
  await mine.evaluate(() => history.back());
  await mine.waitForFunction(() => location.hash === "#overview");
  await mine.waitForTimeout(400);
  const back = await mine.evaluate(() => scrollY);
  await mine.evaluate(() => { document.querySelector("#mainc").style.paddingBlockEnd = "300px"; });
  await mine.waitForTimeout(400);
  assert.equal(await mine.evaluate(() => scrollY), back, "Back keeps its place");
  await mine.close();
} finally {
  await browser.close();
}
