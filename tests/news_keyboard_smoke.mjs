import assert from "node:assert/strict";
import fs from "node:fs";
import { chromium } from "playwright";
import { routeNewsFixtures, throttle } from "./lib/news_fixtures.mjs";

/* News triage by keyboard: j/k move (aria-current), o/Enter open the reader, s saves, m marks read and advances, u toggles,
   Shift+A marks the visible stories read (with Undo), f follows the theatre, g t / g s go to the rail / Saved, / searches, ? lists the keys; keys are ignored in text inputs; read and
   saved survive a reload; the nav badge equals the unread Signal stories; a saved search reproduces its list and, with
   alert on, flags matching stories as Watchlist hits. Fixture data (tests/fixtures/news-layout), pinned clock. */
const base = new URL(process.argv[2] || "http://localhost:8765/");
const out = process.argv[3] || "tests/out/news_keyboard";
fs.mkdirSync(out, { recursive: true });
const fixture = name => fs.readFileSync(new URL("./fixtures/news-layout/" + name, import.meta.url), "utf8");
const NOW = new Date("2026-12-17T08:00:00Z");
const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
let checks = 0;
const ok = (name) => { checks++; console.log("PASS", name); };

for (const width of [1440, 390]) {
  const context = await browser.newContext({ viewport: { width, height: 900 }, isMobile: width < 500, hasTouch: width < 500 });
  const page = await context.newPage();
  // A returning reader: a first visit shows no unread counts.
  await page.addInitScript(() => { localStorage.menaLastVisit ??= JSON.stringify(Date.now() - 12 * 3600e3); });
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  await throttle(page);
  await routeNewsFixtures(page, base);
  const L = n => `${width}px ${n}`;
  const cards = () => page.locator("#feed > .sc");
  const current = () => page.locator('#feed > .sc[aria-current="true"]');
  const key = k => page.keyboard.press(k);
  // The saved searches panel sits in the "more" menu: open whichever of the two is closed.
  const openSearches = async () => {
    if (!await page.locator("#nMore").evaluate(el => el.open)) await page.click("#nMore > summary");
    if (!await page.locator("#nSearches").evaluate(el => el.open)) await page.click("#nSearches > summary");
  };
  await page.goto(new URL("#wires", base).href);
  await page.waitForSelector("#feed > .sc");

  // Semantics
  assert.equal(await page.getAttribute("#feed", "role"), "feed");
  const first = cards().first();
  assert.equal(await first.getAttribute("role"), "article");
  assert.equal(await first.getAttribute("aria-posinset"), "1");
  assert.ok(Number(await first.getAttribute("aria-setsize")) >= 2 || await first.getAttribute("aria-setsize") === "-1");
  assert.ok(await first.getAttribute("aria-labelledby"));
  ok(L("feed semantics"));

  // Badge equals the unread Signal stories
  const total = await cards().count();
  const badge = async () => Number((await page.locator('[data-nav-badge="news"]').textContent()) || 0);
  await page.waitForFunction(() => document.querySelector('[data-nav-badge="news"]')?.textContent);
  assert.equal(await badge(), await page.locator("#feed > .sc:not(.read)").count(), "badge matches the unread Signal list");
  ok(L("nav badge matches unread Signal stories"));

  // j / k
  await key("j");
  assert.equal(await current().count(), 1);
  const k1 = await current().getAttribute("data-news-key");
  assert.equal(await first.getAttribute("aria-current"), "true");
  await key("j");
  assert.notEqual(await current().getAttribute("data-news-key"), k1);
  await key("k");
  assert.equal(await current().getAttribute("data-news-key"), k1);
  assert.ok(await page.evaluate(() => document.activeElement.closest("#feed > .sc") === document.querySelector('#feed > .sc[aria-current="true"]')), "focus follows the selection");
  ok(L("j and k move the selection and focus"));

  // s saves; m reads and advances; u toggles
  await key("s");
  assert.equal(await current().locator("[data-save]").getAttribute("aria-pressed"), "true");
  assert.ok(await page.evaluate(() => JSON.parse(localStorage.getItem("menaSaved")).length === 1));
  await key("s");
  assert.equal(await current().locator("[data-save]").getAttribute("aria-pressed"), "false");
  await key("s");
  const savedKey = await current().getAttribute("data-news-key");
  await key("m");
  assert.ok(await page.locator(`#feed > .sc[data-news-key="${savedKey}"]`).evaluate(e => e.classList.contains("read")), "m marks read");
  assert.equal(await page.evaluate(() => location.hash.startsWith("#map")), false, "m does not jump to the map on News");
  assert.notEqual(await current().getAttribute("data-news-key"), savedKey, "m advances");
  await key("k");
  await key("u");
  assert.ok(!(await current().evaluate(e => e.classList.contains("read"))), "u toggles back to unread");
  ok(L("s, m and u"));

  // f follows the selected story's theatre, and a second f unfollows it
  await page.evaluate(() => { window.__follow = []; document.addEventListener("mena:follow-toggled", e => window.__follow.push(e.detail)); });
  await key("f");
  const [f1] = await page.evaluate(() => window.__follow);
  assert.ok(f1 && f1.group === "theatres" && f1.on === true, "f follows the story's theatre");
  assert.ok(await page.evaluate(v => window.MenaWatchlist.has("theatres", v), f1.value));
  await key("f");
  assert.equal(await page.evaluate(v => window.MenaWatchlist.has("theatres", v), f1.value), false, "a second f unfollows");
  ok(L("f follows and unfollows the theatre"));

  // g then t focuses the theatre rail; g then s opens Saved (Back returns to the list)
  if (width >= 1200) {
    await key("g"); await key("t");
    assert.ok(await page.evaluate(() => !!document.activeElement?.closest("#wireRegions")), "g t focuses the theatre rail");
  }
  await key("g"); await key("s");
  await page.waitForFunction(() => location.hash.startsWith("#wires/saved"));
  await page.goBack();
  await page.waitForFunction(() => !location.hash.startsWith("#wires/saved"));
  await page.waitForSelector("#feed > .sc");
  await key("j"); await key("k"); // a story is selected again for the reader checks below
  assert.equal(await current().count(), 1);
  ok(L("g t and g s"));

  // o opens the reader; at desktop j keeps moving the list; Esc closes
  await key("o");
  await page.waitForFunction(() => location.hash.startsWith("#wires/story/"));
  await page.waitForSelector("#storyReader:not([hidden])");
  if (width >= 1200) {
    const before = await current().getAttribute("data-news-key");
    await key("j");
    assert.notEqual(await current().getAttribute("data-news-key"), before, "j still moves the list with the reader open");
  }
  await key("Escape");
  await page.waitForFunction(() => !location.hash.startsWith("#wires/story/"));
  ok(L("o opens the reader, Esc returns"));

  // Enter on the selection (focus on the card title keeps its native Enter)
  await page.waitForTimeout(400); // focus returns to the card after Esc
  await key("Enter");
  await page.waitForFunction(() => location.hash.startsWith("#wires/story/"));
  await key("Escape");
  await page.waitForFunction(() => !location.hash.startsWith("#wires/story/"));
  ok(L("Enter opens the reader"));

  // / focuses search; keys are ignored while typing
  await page.waitForTimeout(400); // the reader returns focus to the card after Esc
  await page.evaluate(() => document.activeElement.blur());
  await key("/");
  assert.equal(await page.evaluate(() => document.activeElement.id), "nq");
  const sel = await current().getAttribute("data-news-key");
  await page.keyboard.type("jmsu");
  assert.equal(await page.inputValue("#nq"), "jmsu");
  assert.equal(await current().count() ? await current().getAttribute("data-news-key") : sel, sel, "typing does not move the selection");
  await page.fill("#nq", "");
  await page.waitForFunction(() => !location.hash.includes("q="));
  await page.evaluate(() => document.activeElement.blur());
  ok(L("/ focuses search, keys suppressed in inputs"));

  // ? lists the keys
  await key("?");
  await page.waitForSelector("#kbdDlg[open]");
  const help = await page.innerText("#kbdDlg");
  for (const t of ["Mark visible read", "Next / previous story", "Open the story reader", "Toggle read / unread"]) assert.ok(help.includes(t), "help lists: " + t);
  await key("Escape");
  await page.waitForFunction(() => !document.querySelector("#kbdDlg[open]"));
  ok(L("? help overlay lists the News keys"));

  // Shift+A marks visible read, Undo restores
  await key("Shift+A");
  await page.waitForFunction(() => !document.querySelector("#feed > .sc:not(.read)"));
  assert.equal(await badge(), 0, "badge follows read state");
  await page.screenshot({ path: `${out}/${width}-all-read.png` });
  await page.click(".toast-undo .toast-act");
  await page.waitForFunction(() => document.querySelector("#feed > .sc:not(.read)"));
  assert.ok(await badge() > 0);
  ok(L("Shift+A marks visible read; Undo restores"));

  // Triage the whole list without the mouse
  await page.evaluate(() => document.activeElement.blur());
  await key("j");
  for (let i = 0; i < total + 2; i++) await key("m");
  assert.equal(await page.locator("#feed > .sc:not(.read)").count(), 0, "every story triaged by keyboard");
  ok(L("whole list triaged with j and m only"));

  // Read and saved survive a reload; read shows as text for screen readers
  await page.reload();
  await page.waitForSelector("#feed > .sc");
  assert.equal(await page.locator("#feed > .sc:not(.read)").count(), 0, "read state persists");
  assert.ok(await cards().first().locator(".sc-readsr").count(), "read is announced as text");
  const stored = await page.evaluate(() => JSON.parse(localStorage.getItem("menaRead")));
  assert.ok(stored.length >= total && stored.every(k => k.startsWith("~")), "read keys are hashed");
  assert.equal(await badge(), 0);
  ok(L("read state persists across reload"));

  // Unread filter and counts
  await page.evaluate(() => localStorage.removeItem("menaRead"));
  await page.goto(new URL("#wires", base).href); await page.reload();
  await page.waitForSelector("#feed > .sc");
  assert.match(await page.locator("#feed .sl-unread").first().innerText(), /unread/, "each block shows its unread count");

  // Saved search
  await page.goto(new URL("#wires?theatre=redsea", base).href);
  await page.waitForSelector("#feed > .sc");
  const listKeys = () => page.$$eval("#feed > .sc", els => els.map(e => e.dataset.newsKey));
  const redsea = await listKeys();
  await openSearches();
  await page.waitForFunction(() => /Red Sea/.test(document.getElementById("nSearchName")?.value || ""), null, { timeout: 15000 }); // the suggested name fills after the panel toggles
  assert.match(await page.inputValue("#nSearchName"), /Red Sea/);
  await page.fill("#nSearchName", "Red Sea watch");
  await page.check("#nSearchAlert");
  await page.click('#nSearchForm button[type=submit]');
  await page.waitForFunction(() => document.querySelector("#nSearchMsg")?.textContent.startsWith("Saved"));
  await page.screenshot({ path: `${out}/${width}-saved-search.png` });
  const wl = await page.evaluate(() => JSON.parse(localStorage.getItem("menaWatchlist.v1")));
  assert.deepEqual(wl.searches, [{ name: "Red Sea watch", query: "theatre=redsea", alert: true }]);
  await page.keyboard.press("Escape");
  await page.goto(new URL("#wires", base).href);
  await page.waitForSelector("#feed > .sc");
  await openSearches();
  await page.click("#nSearchList .news-search-open");
  await page.waitForFunction(() => location.hash === "#wires?theatre=redsea");
  // The feed re-renders after the hash change: wait for the filtered list to settle before comparing it.
  await page.waitForFunction(n => document.querySelectorAll("#feed > .sc").length === n, redsea.length, { timeout: 10000 }).catch(() => {});
  assert.deepEqual(await listKeys(), redsea, "the saved search reproduces the same list");
  assert.ok(await page.locator("#feed .sc-watch").first().innerText().then(t => /Red Sea watch/.test(t)), "alert names the saved search on the card");
  ok(L("saved search reproduces its list and alerts"));
  // Alert off removes the hit; remove deletes it
  await openSearches();
  await page.click("[data-search-alert]");
  await page.waitForFunction(() => !document.querySelector("#feed .sc-watch"));
  await page.click("[data-search-del]");
  assert.equal(await page.evaluate(() => JSON.parse(localStorage.getItem("menaWatchlist.v1")).searches.length), 0);
  ok(L("alert toggle and remove"));

  // Legacy storage migrates: plain URLs in menaRead become hashed and still read
  const probe = await page.evaluate(() => { const u = document.querySelector("#feed > .sc [data-wire-url]")?.dataset.wireUrl; return u; });
  await page.evaluate(u => localStorage.setItem("menaRead", JSON.stringify([u])), probe);
  await page.reload();
  await page.waitForSelector("#feed > .sc");
  assert.ok(await page.locator("#feed > .sc.read").count() >= 1, "an old URL entry still counts as read");
  ok(L("legacy menaRead entry migrates"));

  assert.deepEqual(errors, [], "page errors");
  await context.close();
}
await browser.close();
console.log(`News keyboard smoke passed: ${checks} checks`);
