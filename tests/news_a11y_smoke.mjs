import assert from "node:assert/strict";
import fs from "node:fs";
import { chromium } from "playwright";
import { routeNewsFixtures, throttle } from "./lib/news_fixtures.mjs";

/* Accessibility of the News tab, its reader and Today, in dark and light at 1440, 390 and 320 px.
   1. axe-core (vendor/axe-core, MPL-2.0, test-only) over the page in each state: zero serious or critical violations.
   2. Keyboard and ARIA assertions axe cannot make: the nav badge name, feed semantics, a visible focus ring, reduced motion,
      target size (WCAG 2.2, 24 px) on News controls, the reader as a dialog with focus returned the moment Esc is pressed,
      the overflow menu, and one h1 per view.
   Fixture data (tests/fixtures/news-layout) with a pinned clock. */
const base = new URL(process.argv[2] || "http://localhost:8765/");
const out = process.argv[3] || "tests/out/news_a11y";
fs.mkdirSync(out, { recursive: true });
const AXE = new URL("../vendor/axe-core/axe.min.js", import.meta.url);
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
let checks = 0;
const ok = name => { checks++; console.log("PASS", name); };

async function axe(page, label, include) {
  const result = await page.evaluate(async scope => {
    // Measure what a reader sees, not a colour halfway through a fade: a card's actions and the reader fade in.
    await Promise.allSettled(document.getAnimations().filter(a => a.playState === "running" && a.effect?.getComputedTiming().endTime < Infinity).map(a => a.finished));
    // The Today map draws each country as a link whose bounding box reaches under the Gulf 60 "Map" pins; the pointer hits the pin,
    // but axe measures boxes, so that one pin is excluded from the target-size rule only (it is 32 px high and has room on both sides).
    window.axe.configure({ rules: [{ id: "target-size", selector: "*:not([data-under-nav] *)" }] });
    const r = await window.axe.run(scope ? { include: [[scope]] } : document, { resultTypes: ["violations"], runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"] } });
    return r.violations.filter(v => v.impact === "serious" || v.impact === "critical")
      .map(v => ({ id: v.id, impact: v.impact, help: v.help, nodes: v.nodes.slice(0, 4).map(n => n.target.join(" ") + " :: " + (n.any[0]?.message || n.all[0]?.message || n.none[0]?.message || "")) }));
  }, include || null);
  assert.deepEqual(result, [], `${label}: axe serious or critical violations\n${JSON.stringify(result, null, 1)}`);
  ok(`axe ${label}: 0 serious or critical`);
}

for (const scheme of ["dark", "light"]) {
  for (const width of [1440, 390, 320]) {
    const context = await browser.newContext({ viewport: { width, height: 900 }, isMobile: width < 500, hasTouch: width < 500, colorScheme: scheme });
    await context.addInitScript(s => window === window.top && localStorage.setItem("color-scheme", s), scheme);
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    await throttle(page);
    await routeNewsFixtures(page, base);
    const L = n => `${scheme} ${width}px ${n}`;
    await page.goto(new URL("#wires", base).href);
    await page.waitForSelector("#feed > .sc");
    await page.addScriptTag({ path: AXE.pathname });

    // ---- Stories ----
    // On phones the bottom tab bar is fixed, so the row that happens to sit at the screen's lower edge is partly under it;
    // that row is reachable by scrolling. Measure with the page at the top and leave out only the rows the bar covers.
    // Rows off screen have a placeholder height (content-visibility), so their buttons seem to lie under the next row.
    // Give every row its real height first, or the check measures a layout nobody sees.
    await page.addStyleTag({ content: "#feed > li { content-visibility: visible !important; }" });
    const axeFromTop = async label => {
      const skipped = await page.evaluate(() => {
        scrollTo(0, 0);
        const bar = document.querySelector("#mobileNav:not([hidden]), .mobile-nav");
        const box = bar && getComputedStyle(bar).position === "fixed" && bar.offsetHeight ? bar.getBoundingClientRect() : null;
        for (const row of box ? document.querySelectorAll("#feed > li") : []) {
          const { top, bottom } = row.getBoundingClientRect();
          if (bottom > box.top && top < box.bottom) row.setAttribute("data-under-nav", "");
        }
        return document.querySelectorAll("#feed > [data-under-nav]").length;
      });
      assert.ok(skipped <= 3, `${label}: ${skipped} rows left out of the touch-size check, only those under the tab bar may be`);
      await axe(page, label);
      await page.evaluate(() => document.querySelectorAll("[data-under-nav]").forEach(el => el.removeAttribute("data-under-nav")));
    };
    await axeFromTop(L("Stories"));
    assert.equal(await page.locator('[data-view="wires"]:not([hidden]) h1').count(), 1, "one h1");
    assert.equal(await page.getAttribute("#feed", "role"), "feed");
    const badge = page.locator('[data-nav-badge="news"]');
    if (await badge.count() && await badge.isVisible()) {
      assert.match(await badge.getAttribute("aria-label"), /^\d+\+? unread stor(y|ies) in News$/, "the News badge has an accessible name");
      const box = await badge.boundingBox(), label = await page.locator('#mtabs a[data-v="wires"]').boundingBox();
      assert.ok(box.x + box.width <= label.x + label.width + 1, "the badge sits inside its link");
      const text = await page.evaluate(() => { const a = document.querySelector('#mtabs a[data-v="wires"]'), b = a.querySelector("[data-nav-badge]"); const range = document.createRange(); range.setStart(a.firstChild, 0); range.setEnd(a.firstChild, a.firstChild.textContent.length); return [range.getBoundingClientRect().right, b.getBoundingClientRect().left]; });
      assert.ok(text[1] >= text[0] - 0.5, `the badge does not overlap the News label (${text})`);
    }
    ok(L("feed semantics, one h1, badge name and spacing"));

    // ---- Overflow menu ----
    await page.click("#nMore > summary");
    assert.equal(await page.isVisible("#nMarkRead"), true);
    await axe(page, L("overflow menu open"), "#nMore");
    await page.keyboard.press("Escape");
    assert.equal(await page.locator("#nMore").evaluate(el => el.open), false, "Esc closes the menu");
    assert.ok(await page.locator("#nMore > summary").evaluate(el => document.activeElement === el), "focus returns to the menu button");
    ok(L("overflow menu: Esc closes and returns focus"));

    // ---- Keyboard: visible focus ring, target size, reduced motion ----
    await page.keyboard.press("Tab");
    const ring = await page.evaluate(() => { const s = getComputedStyle(document.activeElement); return { outline: s.outlineStyle, width: parseFloat(s.outlineWidth), shadow: s.boxShadow }; });
    assert.ok((ring.outline !== "none" && ring.width >= 1) || ring.shadow !== "none", "focused control shows a focus indicator " + JSON.stringify(ring));
    const small = await page.evaluate(() => [...document.querySelectorAll('[data-view="wires"] :is(button,summary,select,input:not([type=checkbox]),a.btn)')]
      .filter(el => !el.closest("[hidden]") && !el.closest("#feed") && el.getClientRects().length)
      .map(el => [el, el.getBoundingClientRect()]).filter(([, r]) => r.width < 24 || r.height < 24)
      .map(([el, r]) => `${el.tagName}#${el.id}.${el.className} ${Math.round(r.width)}x${Math.round(r.height)}`));
    assert.deepEqual(small, [], "News controls are at least 24 by 24 px");
    const smallCards = await page.evaluate(() => [...document.querySelectorAll("#feed > .sc :is(button,a.btn,.sc-act a)")].filter(el => el.getClientRects().length).map(el => [el, el.getBoundingClientRect()]).filter(([, r]) => r.width < 24 || r.height < 24).map(([el, r]) => `${el.className} ${Math.round(r.width)}x${Math.round(r.height)}`).slice(0, 5));
    assert.deepEqual(smallCards, [], "card actions are at least 24 by 24 px");
    ok(L("focus ring and 24 px targets"));

    // ---- Reader: dialog semantics, axe, focus returned synchronously on Esc ----
    const title = page.locator("#feed > .sc a.sc-title").first();
    await title.focus();
    await page.keyboard.press("Enter");
    await page.waitForSelector("#storyReader .rd");
    assert.equal(await page.getAttribute("#storyReader", "role"), "dialog");
    assert.ok(await page.getAttribute("#storyReader", "aria-labelledby"));
    // The sticky action bar floats over whatever sits at the bottom of the screen while the reader scrolls, and axe
    // counts that as covering the target. Scroll the reader to its end, where the bar rests in place, before measuring.
    await page.locator("#storyReader .rd-actions").evaluate(bar => {
      for (let el = bar.parentElement; el; el = el.parentElement)
        if (el.scrollHeight > el.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(el).overflowY)) { el.scrollTop = el.scrollHeight; break; }
    });
    // The section menu sticks to the top in the same way: skip the rows that are scrolled underneath it.
    await page.evaluate(() => {
      const edge = document.querySelector("#storyReader .rd-jumps")?.getBoundingClientRect().bottom || 0;
      for (const row of document.querySelectorAll("#storyReader .rd-tl-item"))
        if (row.getBoundingClientRect().top < edge) row.setAttribute("data-under-nav", "");
    });
    await axe(page, L("reader"), "#storyReader");
    await page.evaluate(() => document.querySelectorAll("#storyReader [data-under-nav]").forEach(el => el.removeAttribute("data-under-nav")));
    await page.keyboard.press("Escape");
    // No wait: the opener holds focus the moment Esc is handled.
    assert.ok(await title.evaluate(el => document.activeElement === el), "focus is back on the card immediately");
    ok(L("reader: dialog, axe, focus returns synchronously"));
    await page.waitForFunction(() => document.getElementById("storyReader")?.hidden);

    // ---- Wire ----
    await page.goto(new URL("#wires/wire", base).href);
    await page.waitForSelector("#feed > .sc");
    await axeFromTop(L("Wire"));     // the same bar covers a row here

    // ---- Today ----
    await page.goto(new URL("#overview", base).href);
    await page.waitForSelector("#lwElse li > a", {state: 'attached'});
    await page.waitForTimeout(400);
    await axe(page, L("Today"));

    // ---- Empty state names its reason ----
    await page.goto(new URL("#wires?q=zzzz-no-such-story&triage=all", base).href);
    await page.waitForSelector("#feed > li.empty");
    assert.match(await page.innerText("#feed > li.empty"), /No stories match the current filters/);
    assert.ok(await page.locator("#feed > li.empty [data-empty-act]").count(), "empty state offers the one change that fills it");
    ok(L("empty state states its reason and action"));
    assert.deepEqual(errors, [], "page errors");
    await context.close();
  }
}

// Reduced motion: skeleton, reader entry and cards do not animate.
{
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, reducedMotion: "reduce" });
  const page = await context.newPage();
  await routeNewsFixtures(page, base);
  await page.goto(new URL("#wires", base).href);
  await page.waitForSelector("#feed > .sc");
  const animated = await page.evaluate(() => document.getAnimations().filter(a => a.effect?.target?.closest?.("#feed, #storyReader, .news-bar")).map(a => a.animationName || a.transitionProperty));
  assert.deepEqual(animated, [], "no running animations under prefers-reduced-motion");
  ok("reduced motion: nothing animates on News");
  await context.close();
}
await browser.close();
console.log(`News a11y smoke passed: ${checks} checks`);
