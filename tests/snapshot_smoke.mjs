// Reproduce stale-snapshot and route regressions with deterministic responses.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { chromium } from "playwright";

const base = new URL(process.argv[2] || "http://localhost:8765/");
const fixture = name => JSON.parse(readFileSync(new URL(`../data/${name}.json`, import.meta.url), "utf8"));
const desk = fixture("desk");
const legacyFeed = {...fixture("feed"), newsEvidenceSchema:1};
// This exercises a completed draft, even when the published file is a source-only fallback.
const brief = {...fixture("ai-brief"), model:"fixture-model"};
// Simulate the desk archive as of the original draft, before the next edition.
desk.cols.briefs=desk.cols.briefs.filter(([date])=>date<=brief.brief.date);
const scenarios = Object.fromEntries(desk.cols.scenarios);
const midnight = Date.parse(brief.brief.date + "T00:00:00Z");
const firstTime = new Date(Math.max(midnight, Date.parse(brief.generatedAt)) + 1e3);
const nextTime = new Date(firstTime.getTime() + 24 * 36e5);
// Pin an expired assessment independently of the collector and briefing clocks.
const assessed = new Date(+firstTime - 10 * 864e5).toISOString();
Object.fromEntries(desk.cols.scorecards).latest.asOf = assessed;
const original = {...brief, generatedAt:firstTime.toISOString(), brief:{...brief.brief, title:"First briefing fixture"}};
const next = {...brief, generatedAt:nextTime.toISOString(), brief:{...brief.brief,
  date:new Date(midnight + 24 * 36e5).toISOString().slice(0, 10), title:"Latest briefing fixture"}};
function poll(page, path, status) {
  return page.waitForResponse(response => response.url().endsWith(`/data/${path}.json`) && response.status() === status);
}

const browser = await chromium.launch(process.env.CHROMIUM_PATH ? {executablePath:process.env.CHROMIUM_PATH} : {});
try {
  const page = await browser.newPage({viewport:{width:1440,height:900}, ignoreHTTPSErrors:true});
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.clock.install({time:firstTime});
  await page.route(url => url.origin !== base.origin, route => route.abort());
  let deskDown = false, draftDown = false, draft = original;
  // Exercise the legacy daily-brief outage independently of the production feed schema.
  await page.route("**/data/feed.json", route => route.fulfill({json:legacyFeed}));
  await page.route("**/data/desk.json", route => deskDown ? route.fulfill({status:503}) : route.fulfill({json:desk}));
  await page.route("**/data/ai-brief.json", route => draftDown ? route.fulfill({status:503}) : route.fulfill({json:draft}));
  const archivedEdition = {date:"2026-01-05", title:"Archived briefing fixture", bottomLine:"An older edition kept outside desk.json."};
  let archiveRequests = 0;
  await page.route("**/data/briefs-archive.json", route => { archiveRequests++; route.fulfill({json:{version:1, briefs:[[archivedEdition.date, archivedEdition]]}}); });

  await page.goto(new URL("#scenarios", base).href);
  await page.locator("#ledger th").nth(1).waitFor({state:"attached"});
  assert.equal(archiveRequests, 0, "the brief archive is not downloaded before the Brief view opens");
  assert.equal(await page.locator("#ledger th").nth(1).textContent(), scenarios.iran.cases[0].name);
  await page.locator("#scPick [data-scs=redsea]").click();
  assert.equal(await page.locator("#ledger th").nth(1).textContent(), scenarios.redsea.cases[0].name);
  assert.match(await page.locator("#resCrit").textContent(), /Resolution criteria/);

  await page.evaluate(() => { location.hash = "brief"; });
  await page.getByRole("heading",{name:original.brief.title,exact:true}).waitFor();
  const archived = page.locator("#bArch a").nth(1);
  await archived.click();
  await page.waitForFunction(() => location.hash.startsWith("#brief/"));
  // The hash changes before the archived briefing renders, so wait for the title to change rather than read it at once.
  await page.waitForFunction(title => document.getElementById("bTitle")?.textContent !== title, original.brief.title, {timeout:10000}).catch(() => {});
  assert.notEqual(await page.locator("#bTitle").textContent(), original.brief.title);
  // Editions older than the desk's few come from the brief archive, fetched once when the Brief view opens.
  await page.evaluate(date => { location.hash = "brief/" + date; }, archivedEdition.date);
  await page.getByRole("heading",{name:archivedEdition.title,exact:true}).waitFor();
  assert.ok(await page.locator(`#bArch a[href="#brief/${archivedEdition.date}"]`).count(), "the archived edition is listed");
  assert.equal(archiveRequests, 1);
  await page.evaluate(() => { location.hash = "brief"; });
  await page.getByRole("heading",{name:original.brief.title,exact:true}).waitFor();

  draftDown = true;
  await Promise.all([poll(page,"ai-brief",503),page.clock.fastForward(16 * 60e3)]);
  await page.waitForTimeout(250);
  assert.equal(await page.locator("#bTitle").textContent(), original.brief.title);

  draftDown = false;
  draft = next;
  await page.clock.setFixedTime(nextTime);
  await Promise.all([poll(page,"ai-brief",200),page.clock.fastForward(16 * 60e3)]);
  await page.getByRole("heading",{name:next.brief.title,exact:true}).waitFor();

  await page.evaluate(() => { location.hash = "map"; });
  const count = page.locator("[data-ml-count=risk]");
  const status = page.locator("[data-ml-age=risk]");
  await page.waitForFunction(() => Number(document.querySelector("[data-ml-count=risk]")?.textContent) > 0);
  const expectedCount = await count.textContent();
  const label = await page.evaluate(at => MenaProv.assessment("scores", at), assessed);
  assert.match(label, /^Out of date · Assessed/);
  assert.equal((await status.textContent()).trim(), label);
  deskDown = true;
  await page.clock.setFixedTime(new Date(nextTime.getTime() + 5 * 60e3));
  await Promise.all([poll(page,"desk",503),page.locator("#mapRefresh").click()]);
  await page.waitForTimeout(500);
  assert.equal(await count.textContent(), expectedCount);
  assert.equal((await status.textContent()).trim(), label);

  deskDown = false;
  await Promise.all([poll(page,"desk",200),page.locator("#mapRefresh").click()]);
  assert.equal(await count.textContent(), expectedCount);
  assert.equal((await status.textContent()).trim(), label);
  // A successful new snapshot without a valid latest scorecard supersedes the old layer.
  // The archive must not become a substitute for the published release.
  const scores = Object.fromEntries(desk.cols.scorecards).latest;
  desk.cols.scorecards = [["archive", scores], ["latest", {...scores, countries:[]}]];
  await page.clock.setFixedTime(new Date(nextTime.getTime() + 10 * 60e3));
  await Promise.all([poll(page,"desk",200),page.locator("#mapRefresh").click()]);
  await page.waitForFunction(() => document.querySelector("[data-ml-count=risk]")?.textContent.trim() === "0");
  assert.match(await status.textContent(), /unavailable/i);
  assert.deepEqual(errors, []);
  console.log("Scenario ledger, daily brief rollover, map failure, recovery and invalidation passed.");
} finally {
  await browser.close();
}
