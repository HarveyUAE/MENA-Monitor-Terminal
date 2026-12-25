// Phones: long sections start closed, long lists start short, and anything that points inside one opens it.
import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = new URL(process.argv[2] || "http://localhost:8765/");
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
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
      desk.cols.briefs = [[brief.date, brief]];
      await route.fulfill({ json: desk });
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
    assert.ok(!await page.locator("#osRowsMore").isVisible());
  }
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
