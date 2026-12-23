// Publisher text reaches the page through innerHTML, so every string in every data file is replaced with markup here and
// each view is opened. Nothing may become an element. Usage: node tests/injection_smoke.mjs http://localhost:8765/
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { chromium } from "playwright";

const base = new URL(process.argv[2] || "http://localhost:8765/");
const root = new URL("../", import.meta.url);
const MARKUP = `"'><img src=x data-injected onerror=window.__ran=1>`;
const LIVE = "Live wire row";
const VIEWS = ["overview", "overview/changes", "wires", "situation", "signals", "theatres", "theatres/hormuz", "theatres/iran/news",
  "countries", "scorecards", "scorecards/SA", "scenarios", "markets", "markets/calendar", "exposure", "map", "brief", "reports",
  "alerts", "tv", "method", "method/freshness", "method/sources", "ask", "following"];
const IDS = /^(id|theatre|tag|storyId|key|kind)$/; // changing these would hide the record instead of testing it

// text: markup in every string. links: script URLs. quotes: links that try to close their attribute.
const MODES = {
  text: v => /^https?:/i.test(v) ? v : v + MARKUP,
  links: v => /^https?:/i.test(v) ? "javascript:window.__ran=1//" + v : v,
  quotes: v => /^https?:/i.test(v) ? v + "#" + MARKUP : v,
};
function poison(value, change, key = "") {
  if (Array.isArray(value)) return value.map(v => poison(v, change, key));
  if (value && typeof value === "object") return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, poison(v, change, k)]));
  return typeof value !== "string" || IDS.test(key) || /^\d{4}-\d\d-\d\d/.test(value) ? value : change(value);
}
// The live wire comes from the Worker, straight from publishers' feeds.
function liveWire(mode) {
  const now = new Date().toISOString();
  const rows = JSON.parse(readFileSync(new URL("data/feed.json", root), "utf8")).items.slice(0, 60);
  return { generatedAt: now, sources: { configured: 39, attempted: 32, reachable: 32 }, items: rows.map((row, i) =>
    poison({ ...row, title: `${LIVE} ${i} ${row.title}`, t: now, publishedAt: now, url: `https://example.org/live/${i}` }, MODES[mode])) };
}
const found = page => page.evaluate(() => [
  ...(window.__ran ? ["a script ran"] : []),
  ...[...document.querySelectorAll("[data-injected],a[href^='javascript:' i],iframe[src^='javascript:' i]")].slice(0, 5)
    .map(e => (e.closest("[id]")?.id || "?") + ": " + e.outerHTML.slice(0, 120)),
]);

async function check(browser, mode) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await page.route(url => url.origin !== base.origin, route => {
    if (new URL(route.request().url()).pathname !== "/wire") return route.abort();
    return route.fulfill({ headers: { "access-control-allow-origin": "*" }, json: liveWire(mode) });
  });
  await page.route("**/data/**/*.json*", route => {
    const file = new URL("." + new URL(route.request().url()).pathname, root);
    if (!existsSync(file)) return route.fulfill({ status: 404 });
    return route.fulfill({ json: poison(JSON.parse(readFileSync(file, "utf8")), MODES[mode]) });
  });
  await page.goto(base.href);
  await page.waitForTimeout(2500);
  const problems = [];
  let escaped = 0, live = 0;
  for (const view of VIEWS) {
    await page.evaluate(v => { location.hash = v; }, view);
    await page.waitForTimeout(350);
    await page.evaluate(() => {
      document.querySelectorAll("details:not([open])").forEach(d => { d.open = true; });
      [...document.querySelectorAll("[data-url],.sc-title,[data-c],[data-rep],[data-kpi],[data-tip]")].filter(e => e.offsetParent).slice(0, 3).forEach(e => e.click());
    });
    await page.waitForTimeout(200);
    for (const hit of await found(page)) problems.push(`${mode} · ${view} · ${hit}`);
    if (await page.evaluate(() => document.body.textContent.includes("data-injected"))) escaped++;
    if (await page.evaluate(text => document.body.innerText.includes(text), LIVE)) live++;
    await page.keyboard.press("Escape");
  }
  if (mode !== "links") assert.ok(live, "live wire rows were displayed"); // rows without a usable link are dropped
  // The check itself must be able to fail.
  await page.evaluate(html => document.body.insertAdjacentHTML("beforeend", "<p>" + html), MARKUP);
  await page.waitForTimeout(300);
  assert.ok((await found(page)).length, "the detector sees injected markup");
  assert.ok(!await page.evaluate(() => window.__ran), "the content policy stops an injected handler");
  if (mode === "text") assert.ok(escaped > 10, `the altered text was displayed (${escaped} views)`);
  await page.close();
  return problems;
}

const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {});
try {
  const problems = (await Promise.all(Object.keys(MODES).map(mode => check(browser, mode)))).flat();
  assert.deepEqual(problems, []);
  console.log(`No data file can inject markup or a script link into ${VIEWS.length} views.`);
} finally {
  await browser.close();
}
