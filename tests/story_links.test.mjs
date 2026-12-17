import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
const L = createRequire(import.meta.url)("../story-links.js");
const fixture = JSON.parse(readFileSync(new URL("./fixtures/news-layout/news.json", import.meta.url), "utf8"));
const feed = JSON.parse(readFileSync(new URL("./fixtures/news-layout/feed.json", import.meta.url), "utf8"));
const NOW = Date.parse("2026-12-17T08:00:00Z");

const story = (extra = {}) => ({
  eventId: "abc123def0", tag: "Shipping", theatre: "redsea", first: "2026-12-16T17:29:11Z", material: { kind: "shipping-energy" },
  impact: { theatre: "redsea", geo: { lat: 15.5, lon: 42.5, zoom: 5.5, layer: "shipping" }, tv: "redsea", countries: ["YE", "SA"], entities: ["Houthis", "UKMTO"],
    markets: [{ id: "brent", why: "Oil price risk" }, { id: "gold", why: "Safe haven" }],
    scenarios: [{ set: "redsea", indicator: "Bab el-Mandeb", direction: "raise" }, { set: "redsea", indicator: "Bab el-Mandeb", direction: "raise" }] },
  ...extra,
});

test("a fully described story gets every link of the contract", () => {
  const l = L.for(story(), { now: NOW });
  assert.equal(l.story, "#wires/story/abc123def0");
  assert.equal(l.feed, "#wires?theatre=redsea");
  assert.equal(l.theatre, "#theatres/redsea");
  assert.equal(l.map, "#map/24h/shipping/15.50,42.50,5.5?event=abc123def0");
  assert.equal(l.markets, "#markets/chart/brent");
  assert.deepEqual(l.instruments.map((i) => i.href), ["#markets/chart/brent", "#markets/chart/gold"]);
  assert.equal(l.scenario, "#scenarios?set=redsea&indicator=Bab%20el-Mandeb");
  assert.equal(l.scenarios.length, 1, "duplicate scenario lines collapse");
  assert.match(l.situation, /^#situation\/redsea\/7d\?at=2026-12-16T17%3A29%3A11\.000Z$/);
  assert.equal(l.tv, "#tv?scope=redsea");
  assert.deepEqual(l.countries.map((c) => [c.profile, c.feed]), [["#scorecards/YE", "#wires?country=YE"], ["#scorecards/SA", "#wires?country=SA"]]);
  assert.deepEqual(l.follow, { story: "abc123def0", theatre: "redsea", countries: ["YE", "SA"], entities: ["Houthis", "UKMTO"] });
  assert.equal(l.changes, "#overview/changes?event=abc123def0");
});

test("the map layer is the theatre's own layer, else the story's topic, and the window follows the story's age", () => {
  const plain = (tag) => story({ tag, impact: { ...story().impact, geo: { lat: 31.6, lon: 34.6, zoom: 5.5, layer: "default" } } });
  assert.match(L.for(story({ tag: "Conflict" }), { now: NOW }).map, /^#map\/24h\/shipping\//, "a chokepoint theatre opens on shipping");
  assert.match(L.for(plain("Conflict"), { now: NOW }).map, /^#map\/24h\/conflict\//);
  assert.match(L.for(plain("Energy"), { now: NOW }).map, /\/energy\//);
  assert.match(L.for(plain("Politics"), { now: NOW }).map, /\/default\//);
  assert.equal(L.windowFor("2026-12-17T06:00:00Z", NOW), "6h");
  assert.equal(L.windowFor("2026-12-16T00:00:00Z", NOW), "48h");
  assert.equal(L.windowFor("2026-12-01T00:00:00Z", NOW), "7d");
  assert.equal(L.windowFor("junk", NOW), "24h");
});

test("instruments: charted series link to the chart, others to a section, none invented", () => {
  assert.equal(L.instrumentHref("japan-lng"), "#markets/chart/japan-lng");
  assert.equal(L.instrumentHref("urea"), "#markets/chart/urea");
  assert.equal(L.instrumentHref("tasi-index"), "#markets/commodities");
  assert.equal(L.instrumentHref("index-tasi"), "#markets/indices");
  assert.equal(L.instrumentHref("bad id!"), "");
  const none = L.for(story({ impact: { theatre: "iraq" } }), { now: NOW });
  assert.equal(none.markets, "");
  assert.deepEqual(none.instruments, []);
  assert.equal(L.for(story({ tag: "Markets", impact: { theatre: "gulf" } })).markets, "#markets/indices");
});

test("a story without data has no links rather than broken ones", () => {
  for (const input of [null, undefined, {}, { eventId: "bad id" }, { impact: {} }]) {
    const l = L.for(input);
    for (const k of ["story", "feed", "theatre", "map", "markets", "scenario", "situation", "tv", "changes"]) assert.equal(l[k], "", k);
    assert.deepEqual(l.countries, []);
  }
});

test("only material events link to the Changes log, only three theatres to Situation", () => {
  assert.equal(L.for(story({ material: undefined })).changes, "");
  assert.equal(L.for(story({ impact: { ...story().impact, theatre: "iraq" }, theatre: "iraq" })).situation, "");
  assert.match(L.for(story({ impact: { ...story().impact, theatre: "hormuz" }, theatre: "hormuz" })).situation, /^#situation\/hormuz\/7d/);
  assert.equal(L.for(story({ tag: "Sanctions", impact: { theatre: "iran" }, theatre: "iran" })).situation, "#situation/sanctions/7d");
});

test("feed routes carry only the filters given and escape them", () => {
  assert.equal(L.feedHref({}), "#wires");
  assert.equal(L.feedHref({ theatre: "hormuz", topic: "Energy", country: "ir", q: "oil & gas" }), "#wires?theatre=hormuz&topic=Energy&country=IR&q=oil%20%26%20gas");
  assert.deepEqual(L.parseQuery("#map/24h/default/1,2,3?event=ab12&x=a%20b"), { event: "ab12", x: "a b" });
  assert.deepEqual(L.parseQuery("#map"), {});
});

test("every link for every fixture story is a valid hash route with no undefined", () => {
  let seen = 0;
  for (const raw of fixture.events) {
    const ev = { ...feed.events.find((e) => e.key === raw.key), ...raw };
    const l = L.for(ev, { now: NOW });
    const hrefs = [l.story, l.feed, l.theatre, l.map, l.markets, l.scenario, l.situation, l.tv, l.changes,
      ...l.instruments.map((i) => i.href), ...l.scenarios.map((s) => s.href), ...l.countries.flatMap((c) => [c.profile, c.feed])].filter(Boolean);
    for (const h of hrefs) { assert.match(h, L.SAFE, h); assert.doesNotMatch(h, /undefined|NaN|null/, h); seen++; }
    assert.ok(l.story && l.feed && l.map && l.theatre, "every fixture story has a story, feed, map and theatre link: " + raw.title);
  }
  assert.ok(seen > 100);
});
