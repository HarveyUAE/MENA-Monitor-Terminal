// A saved story stays after its reports leave the wire: in the list, in the reader, after a reload, with Undo.
// Usage: node tests/saved_stories_smoke.mjs [baseUrl]
import { chromium } from "playwright";
import assert from "node:assert/strict";
import { routeNewsFixtures, fixtureText } from "./lib/news_fixtures.mjs";
const base = new URL(process.argv[2] || "http://localhost:8765/");
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH });

async function run(width) {
  const context = await browser.newContext({ viewport: { width, height: 800 } });
  const page = await context.newPage(), errors = [], ok = text => console.log(`ok ${width}px: ${text}`);
  page.setDefaultTimeout(12000);
  page.on("pageerror", error => errors.push(error.message));
  await routeNewsFixtures(page, base);
  const load = async hash => { await page.goto("about:blank"); await page.goto(new URL(hash, base).href); };
  const cards = page.locator("#feed > .sc"), heading = name => page.getByRole("heading", { name });

  await load("#wires");
  const star = cards.locator("[data-save]");
  await star.first().waitFor();
  const saved = [];
  for (const i of [0, 1]) {
    saved.push({ title: await cards.nth(i).locator(".sc-title").innerText(), url: await star.nth(i).getAttribute("data-wire-url") });
    await star.nth(i).click();
  }
  const copies = await page.evaluate(() => Object.values(JSON.parse(localStorage.menaSavedCopies)));
  assert.deepEqual(copies.map(c => c.items[0].url).sort(), saved.map(s => s.url).sort());
  ok("saving a story keeps a copy");

  // The next edition no longer carries the first story.
  const gone = new Set(copies.find(c => c.items[0].url === saved[0].url).items.map(x => x.url)), key = copies.find(c => c.items[0].url === saved[0].url).items[0].eventId;
  const feed = JSON.parse(fixtureText("feed.json")), index = JSON.parse(fixtureText("news.json"));
  const events = new Set(feed.items.filter(x => gone.has(x.url)).map(x => x.eventKey));
  feed.items = feed.items.filter(x => !events.has(x.eventKey)); feed.events = feed.events.filter(e => !events.has(e.key));
  index.items = (index.items || []).map(x => events.has(x.eventKey) ? { ...x, url: "", eventKey: "" } : x); index.events = (index.events || []).filter(e => !events.has(e.key));
  await page.route("**/data/feed.json", r => r.fulfill({ json: feed }));
  await page.route("**/data/news.json", r => r.fulfill({ json: index }));
  await page.route("**/data/wire-archive.json", r => r.fulfill({ status: 404, body: "" }));
  await load("#wires/saved");
  await page.getByText("No longer on the wire", { exact: true }).waitFor();
  assert.equal(await cards.count(), 2);
  const kept = cards.nth(1);
  assert.equal(await kept.locator(".sc-title").innerText(), saved[0].title);
  assert.match(await kept.locator(".sc-kept").innerText(), /^Copy saved .*2026\. It no longer updates\.$/);
  assert.equal(await cards.nth(0).locator(".sc-kept").count(), 0);
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  ok("it stays in Saved after the wire drops it");

  await kept.locator("a.sc-title").click();
  const reader = page.locator("#storyReader");
  await reader.getByText("Saved copy, no longer updated").waitFor();
  assert.equal(await reader.getByRole("link", { name: /Read full article/ }).getAttribute("href"), saved[0].url);
  const button = reader.locator(`[data-save][data-wire-url="${saved[0].url}"]`);
  assert.equal(await button.innerText(), "Saved");
  await button.click();
  assert.equal(await button.innerText(), "Save");
  await page.locator(".toast-act").last().click();
  assert.equal(await button.innerText(), "Saved");
  await button.click();
  await page.keyboard.press("Escape");
  await reader.waitFor({ state: "hidden" });
  assert.equal(await cards.count(), 1);
  await page.locator(".toast-act").last().click(); // Undo outlasts the reader
  assert.equal(await cards.count(), 2);
  if (key) { await load("#wires/story/" + key); await reader.getByText("Saved copy, no longer updated").waitFor(); }
  ok("its reader opens, from a link too, and a removal can be undone");

  await load("#wires/saved");
  await cards.nth(1).locator("[data-save]").click();
  await page.waitForFunction(() => document.querySelectorAll("#feed > .sc").length === 1);
  await load("#wires/saved");
  await cards.first().waitFor();
  assert.equal(await cards.count(), 1);
  assert.deepEqual(await page.evaluate(() => [JSON.parse(localStorage.menaSaved).length, Object.keys(JSON.parse(localStorage.menaSavedCopies)).length]), [1, 1]);
  ok("removing it removes the copy");

  // A publisher repurposes a live URL. The stored headline must still
  // open its own copy, even when the old save only identified a URL.
  const former = "Oman announces new port safety rules";
  await page.evaluate(({url,title})=>{
    const item={url,title,source:"Regional desk",t:"2026-12-16T12:00:00Z",theatre:"hormuz",tag:"Shipping"};
    localStorage.removeItem("menaRead");
    localStorage.menaSaved=JSON.stringify([url]);
    localStorage.menaSavedCopies=JSON.stringify({[url]:{at:Date.now(),items:[item],total:1}});
  },{url:saved[1].url,title:former});
  await load("#wires/saved");
  const original=cards.locator("a.sc-title").filter({hasText:former});
  await original.waitFor();
  assert.match(await original.getAttribute("href"), /wires[/]story[/]copy-/);
  const readKeys = () => page.evaluate(() => JSON.parse(localStorage.menaRead || "[]"));
  assert.deepEqual(await readKeys(), []);
  await original.click();
  await reader.getByText("Saved copy, no longer updated").waitFor();
  assert.deepEqual(await readKeys(), []);
  assert.ok((await reader.innerText()).includes(former));
  assert.ok(!(await reader.innerText()).includes(saved[1].title));
  await page.keyboard.press("Escape");
  await reader.waitFor({state:"hidden"});
  ok("a recycled URL keeps its old local copy separate");

  // An entry from before copies were kept has nothing to show: say so once, and let the reader clear it.
  await page.evaluate(() => { localStorage.menaSaved = '["evt-long-gone"]'; localStorage.removeItem("menaSavedCopies"); });
  await load("#wires/saved");
  await heading("No saved stories to show").waitFor();
  await page.getByText("One story you saved earlier left the wire").waitFor();
  await page.getByRole("button", { name: "Remove it from Saved" }).click();
  await heading("No saved stories yet").waitFor();
  ok("an old entry without a copy is explained and can be cleared");

  // Another tab saves a story: this one shows it without a reload.
  const other = await context.newPage();
  await routeNewsFixtures(other, base);
  await other.goto(new URL("#wires", base).href);
  await other.locator("#feed > .sc [data-save]").first().click();
  await cards.first().waitFor();
  ok("a story saved in another tab appears");
  assert.deepEqual(errors, []);
  await context.close();
}

// Use an independent browser profile so the two editions share only this reader's history.
async function changesSinceRead(width) {
  const context = await browser.newContext({ viewport: { width, height: 800 } });
  const page = await context.newPage(), errors = [];
  page.setDefaultTimeout(12000);
  page.on("pageerror", error => errors.push(error.message));
  await routeNewsFixtures(page, base);
  const feed = JSON.parse(fixtureText("feed.json")), index = JSON.parse(fixtureText("news.json"));
  const reader = page.locator("#storyReader"), changes = reader.locator(".rd-changes");
  const load = async () => {
    await page.goto("about:blank");
    await page.goto(new URL("#wires", base).href);
    await page.locator("#feed > .sc[data-event-id] a.sc-title").first().waitFor();
  };
  await load();
  const ids = await page.locator("#feed > .sc[data-event-id]:has(a.sc-title)").evaluateAll(cards => cards.map(c => c.dataset.eventId));
  const source = ids.map(id => feed.items.find(row => row.eventId === id && row.sourceId && !row.claimRole &&
    feed.items.filter(x => x.sourceId === row.sourceId).length === 1 &&
    index.events.some(event => event.eventId === id))).find(Boolean);
  assert.ok(source, "a visible story has a uniquely attributable source");
  const card = page.locator(`#feed > .sc[data-event-id="${source.eventId}"]`);
  const open = async () => {
    await card.locator("a.sc-title").click();
    await reader.locator("[data-save]").waitFor();
  };
  await open();
  assert.equal(await changes.count(), 0);

  const at = new Date(Date.parse(feed.lastSuccessfulCheck) + 60000).toISOString();
  const delta = "Injured 3 to 5";
  for (const [file, doc] of [["feed", feed], ["news", index]]) {
    doc.lastSuccessfulCheck = doc.checkedAt = at;
    doc.events.find(event => event.eventId === source.eventId).changeLog = [
      { at, kind: "number-change", delta, sourceId: source.sourceId }
    ];
    await page.route(`**/data/${file}.json`, route => route.fulfill({ json: doc }));
  }
  await load();
  await card.locator(".sc-changed").waitFor();
  await open();
  await changes.getByText(delta, { exact: false }).first().waitFor();
  assert.equal(await changes.getByRole("link").getAttribute("href"), source.url);

  await load();
  await card.waitFor();
  assert.equal(await card.locator(".sc-changed").count(), 0);
  await open();
  assert.equal(await changes.count(), 0);
  assert.deepEqual(errors, []);
  console.log(`ok ${width}px: a changed figure reopens a read story once and cites its source`);
  await context.close();
}

try {
  await Promise.all([1022, 390].map(run));
  await Promise.all([1022, 390].map(changesSinceRead));
} finally { await browser.close(); }
