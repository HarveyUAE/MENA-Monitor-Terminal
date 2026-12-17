import fs from "node:fs";

/* Serve every data file the News tab depends on from tests/fixtures/news-layout, so a smoke never reads the day's data.
   Refresh the fixtures with the steps in tests/README.md ("News fixtures"). desk.json keeps its non-news collections but loses
   its news rows, which would otherwise merge live headlines into the wire. */
const dir = new URL("../fixtures/news-layout/", import.meta.url);
export const NEWS_FIXTURE_NOW = new Date("2026-12-17T08:00:00Z");
export const fixtureText = name => fs.readFileSync(new URL(name, dir), "utf8");
const NAMES = ["feed", "news", "summaries", "impact-rules", "theatre-levels", "alerts", "primary-records", "fiscal-breakevens", "commodities", "market-quotes", "tv", "situation", "situation-assessments"];

export async function routeNewsFixtures(page, base, { pinClock = true, blockExternal = true } = {}) {
  if (pinClock) await page.clock.setFixedTime(NEWS_FIXTURE_NOW);
  if (blockExternal) await page.route(url => url.origin !== base.origin, r => r.abort());
  for (const name of NAMES) {
    if (!fs.existsSync(new URL(name + ".json", dir))) continue;
    await page.route("**/data/" + name + ".json", r => r.fulfill({ contentType: "application/json", body: fixtureText(name + ".json") }));
  }
  await page.route("**/data/desk.json", async route => {
    const desk = JSON.parse(fixtureText("desk.json"));
    if (desk?.cols) desk.cols.news = [];
    await route.fulfill({ json: desk });
  });
}

/* CPU throttling for slow-runner checks: SMOKE_CPU_THROTTLE=4 node tests/<smoke>.mjs ... */
export async function throttle(page) {
  const rate = Number(process.env.SMOKE_CPU_THROTTLE || 1);
  if (rate > 1) await (await page.context().newCDPSession(page)).send("Emulation.setCPUThrottlingRate", { rate });
}
