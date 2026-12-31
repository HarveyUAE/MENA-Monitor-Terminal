// Phones: long sections start closed, long lists start short, and anything that points inside one opens it.
import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.argv[2] || "http://localhost:8765/");
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
const why = "The shipping delay raises freight costs for Gulf importers and could push up delivered prices after existing stocks run out. The next scheduled shipment will show whether the disruption persists.";
const open = async (width, hash) => {
  const page = await browser.newPage({ viewport: { width, height: 844 }, hasTouch: width < 600, reducedMotion: "reduce" });
  page.errors = [];
  page.on("pageerror", e => page.errors.push(e.message));
  page.setDefaultTimeout(12000);
  await page.route(url => url.origin !== base.origin, r => r.abort());
  // The live brief may have only one section. Keep jump targets and sources deterministic.
  if (hash === "#brief") {
    const brief = {
      date: "2026-12-24", title: "Daily brief", bottomLine: "Shipping update",
      sections: ["Shipping", "Markets", "Energy", "Trade"].map(h => ({ h, points: [h + " update"] })),
      sources: [{ t: "Shipping report", url: "https://example.org/report" }],
    };
    hash += "/" + brief.date;
    await page.route("**/data/ai-brief.json*", route => route.fulfill({ status: 404 }));
    await page.route("**/data/desk.json*", async route => {
      const desk = await (await route.fetch()).json();
      desk.cols.briefs = [[brief.date, brief], ["2026-12-23", { ...brief, date: "2026-12-23" }]];
      await route.fulfill({ json: desk });
    });
  }
  if (hash === "#wires") {
    await page.route("**/data/feed.json*", async route => {
      const feed = await (await route.fetch()).json();
      for (const event of feed.events) {
        const ref = feed.items.find(item => item.eventKey === event.key);
        if (ref) event.note = { kind: "ai", at: new Date().toISOString(), inputRevision: "a".repeat(64), refs: [ref], why };
      }
      await route.fulfill({ json: feed });
    });
  }
  await page.goto(new URL(hash, base).href);
  return page;
};
try {
  // Daily brief: the first section is open, the rest are closed, and the toggle says so.
  let page = await open(390, "#brief");
  const sections = page.locator("#bBody > .bsec");
  await page.locator("#bBody > .bsec .pf-btn").first().waitFor();
  const body = i => sections.nth(i).locator("ul, ol, .grid").first();
  assert.ok(await body(0).isVisible(), "the first section starts open");
  assert.ok(!await body(2).isVisible(), "a later section starts closed");
  const toggle = sections.nth(2).locator(".pf-btn");
  assert.equal(await toggle.getAttribute("aria-expanded"), "false");
  assert.ok((await toggle.getAttribute("aria-label")).length > 2, "the toggle is named after its section");
  const box = await toggle.boundingBox();
  assert.ok(box.width >= 44 && box.height >= 44, "the toggle is a 44px target");
  await toggle.click();
  assert.ok(await body(2).isVisible(), "the toggle opens the section");
  assert.equal(await toggle.getAttribute("aria-expanded"), "true");
  // A reader's choice survives a redraw.
  await page.evaluate(() => renderBrief());
  await page.waitForFunction(() => document.querySelectorAll("#bBody > .bsec")[2]?.dataset.pf === "open");
  await sections.nth(2).locator("h3").click();
  assert.ok(!await body(2).isVisible(), "the heading closes it");
  // The jump menu opens what it jumps to.
  await page.selectOption("#briefJump", "3");
  assert.ok(await body(3).isVisible(), "Jump to section opens the section");
  await page.evaluate(() => renderBrief());
  await sections.nth(3).locator(".pf-btn").waitFor();
  assert.ok(await body(3).isVisible(), "a jump survives redraw");
  await page.evaluate(() => { location.hash = "#brief/2026-12-23"; });
  await page.locator('#bDate[datetime="2026-12-23"]').waitFor({ state: "attached" });
  await sections.nth(3).locator(".pf-btn").waitFor();
  assert.ok(!await body(3).isVisible(), "a different date starts closed");
  await page.click("#briefSources");
  assert.ok(await page.locator("#bSrc li").first().isVisible(), "Sources opens the source list");
  assert.deepEqual(page.errors, []);
  await page.close();

  // A long list starts short and opens in one tap.
  page = await open(390, "#signals");
  await page.locator("#osRows > li").first().waitFor();
  const total = await page.locator("#osRows > li").count();
  if (total > 12) {
    assert.equal(await page.locator("#osRows > li:visible").count(), 12);
    await page.click("#osRowsMore");
    assert.equal(await page.locator("#osRows > li:visible").count(), total);
    assert.ok(await page.locator("#osRows > li").nth(12).evaluate(el => el === document.activeElement));
    assert.ok(!await page.locator("#osRowsMore").isVisible());
  }
  assert.deepEqual(page.errors, []);
  await page.close();

  page = await open(390, "#scenarios");
  const second = page.locator("#scCases .case").nth(1).locator(".pf-btn");
  await second.click();
  assert.equal(await second.getAttribute("aria-expanded"), "true");
  await page.locator('[data-scs="redsea"]').click();
  await page.locator('#scCases [data-case-key^="redsea|"] .pf-btn').first().waitFor();
  assert.equal(await second.getAttribute("aria-expanded"), "false");
  await page.locator('[data-scs="iran"]').click();
  await page.locator('#scCases [data-case-key^="iran|"] .pf-btn').first().waitFor();
  assert.equal(await second.getAttribute("aria-expanded"), "true");
  await page.locator("#rngNote").waitFor();
  await page.evaluate(() => { location.hash = "#scorecards"; });
  await page.locator("#detT").filter({hasText:/^Why .+ scores \d/}).waitFor();
  assert.equal(await page.locator("#detCard").getAttribute("data-pf"), "open", "the reasons stay open on a phone");
  await page.locator("#scoreHistCard > summary").click();
  await page.waitForFunction(() => document.querySelector("#scoreHist svg")?.getBoundingClientRect().width > 200);
  assert.equal(await page.locator("#scoreNews").getAttribute("data-pf"), "closed");
  await page.evaluate(() => { location.hash = "#method"; });
  await page.locator("#lvdefs .pf-btn").waitFor();
  assert.equal(await page.locator("#lvdefs").getAttribute("data-pf"), "open");
  assert.deepEqual(page.errors, []);
  await page.close();

  // Exercise the actual touch button rules, even at desktop widths.
  page = await open(390, "#map");
  for (const [view, id, count] of [["map", "mapList", 8], ["signals", "osRows", 12], ["situation", "sitList", 14]]) {
    await page.evaluate(v => { location.hash = "#" + v; }, view);
    await page.locator('[data-view="' + view + '"]:visible').first().waitFor();
    const more = page.locator("#" + id + "More");
    // Keep the list long enough even on quiet days.
    await page.evaluate(({ id, count }) => {
      const list = document.getElementById(id);
      while (list.children.length <= count) list.append(Object.assign(document.createElement("li"), { textContent: "Extra row" }));
    }, { id, count });
    await more.waitFor();
    for (const width of [600, 768, 1440]) {
      await page.setViewportSize({ width, height: 844 });
      assert.ok(!await more.isVisible(), view + " at " + width);
    }
    await page.setViewportSize({ width: 390, height: 844 });
    await page.emulateMedia({ media: "print" });
    assert.ok(!await more.isVisible(), view + " in print");
    await page.emulateMedia({ media: "screen" });
    for (const density of ["standard", "reading", "compact"]) {
      await page.evaluate(d => { document.documentElement.dataset.density = d; }, density);
      assert.equal(await more.isVisible(), density === "compact", view + " in " + density);
    }
  }
  assert.deepEqual(page.errors, []);
  await page.close();

  page = await open(390, "#wires");
  const impact = page.locator("#feed .sc-why").first();
  await impact.waitFor({ state: "attached" });
  assert.ok(!await impact.isVisible());
  await impact.locator("..").locator(".sc-title").click();
  const callout = page.locator(".rd-why-callout:visible").first();
  await callout.waitFor();
  assert.equal((await callout.innerText()).replace(/\s+/g, " "), "Why it matters AI-drafted " + why);
  assert.ok(await callout.evaluate(el => el.scrollHeight <= el.clientHeight));
  assert.deepEqual(page.errors, []);
  await page.close();

  // Desktop, and the roomier densities on a phone, show everything.
  page = await open(1440, "#brief");
  await page.locator("#bBody > .bsec").nth(2).waitFor();
  assert.ok(await page.locator("#bBody > .bsec ul").nth(2).isVisible());
  assert.equal(await page.locator(".pf-btn:visible, .pf-more:visible").count(), 0, "no toggles on desktop");
  await page.setViewportSize({ width: 390, height: 844 });
  const later = page.locator("#bBody > .bsec ul").nth(2);
  assert.ok(!await later.isVisible(), "compact folds on resize to phone width");
  await page.emulateMedia({ media: "print" });
  assert.ok(await later.isVisible(), "print shows folded content");
  await page.emulateMedia({ media: "screen" });
  for (const density of ["standard", "reading"]) {
    await page.evaluate(value => { document.documentElement.dataset.density = value; }, density);
    assert.ok(await later.isVisible(), density + " density has no folds");
  }
  await page.evaluate(() => { document.documentElement.dataset.density = "compact"; });
  await page.setViewportSize({ width: 599, height: 844 });
  assert.ok(!await later.isVisible(), "compact folds at 599px");
  await page.setViewportSize({ width: 600, height: 844 });
  assert.ok(await later.isVisible(), "compact shows everything at 600px");
  await page.close();
  console.log("Phone folds passed");
} finally { await browser.close(); }
