// The small file behind the first headlines must hold what the page would choose from the full wire.
import test from "node:test";
import assert from "node:assert/strict";
import { modules, topStories, topTexts } from "../scripts/top_stories.mjs";

const now = Date.parse("2026-12-14T16:00:00Z");
const hour = 3600e3;
const event = (key, title, hoursAgo, extra = {}) => ({ key, title, theatre: "iran", severity: 4, size: 1,
  first: new Date(now - (hoursAgo + 1) * hour).toISOString(), last: new Date(now - hoursAgo * hour).toISOString(),
  items: ["https://example.org/" + key], evidence: { status: "reported" }, ...extra });
const item = ({ key, title, last, theatre }) => ({ title, url: "https://example.org/" + key, eventKey: key, t: last, theatre });
const feed = events => ({ lastSuccessfulCheck: new Date(now).toISOString(), events, items: events.map(item) });
const site = modules();
const pick = events => topStories(feed(events), site, now).rows;

test("keeps severe, recent stories, each incident once, with a link into the site", () => {
  const rows = pick([
    event("a", "UAE strongly condemns renewed Iranian drone attack on Kuwait", 2),
    event("b", "Kuwait's air defences repel drone attacks", 3),
    event("c", "Refinery output rises", 1, { severity: 2 }),
    event("d", "Explosion reported in Isfahan", 40),
    event("e", "Tanker seized off Fujairah", 5, { theatre: "hormuz", evidence: { status: "confirmed", official: true, confirmers: ["UKMTO"], outlets: 2 } }),
  ]);
  assert.equal(rows.map(row => row.id).join(), "a,e");
  assert.equal(rows.map(row => row.confirmed).join(), "false,true");
  assert.ok(rows.every(row => row.href.startsWith("#event/")));
});

test("a material Gulf event leads, as on the page", () => {
  const rows = pick([event("a", "Clashes in Khartoum", 1, { theatre: "sudan" }),
    event("b", "Drones hit Ruwais refinery", 2, { theatre: "gulf", material: { gulf: true, kind: "gcc-security" } })]);
  assert.equal(rows[0].id, "b");
});

test("an empty wire gives an empty list, not an old one", () => {
  assert.equal(JSON.stringify(topStories({ items: [], events: [] }, site, now).rows), "[]");
});

test("the newest briefing's title and each featured theatre's line come with the headlines", () => {
  const taxonomy = { coverageGroups: [{ id: "hormuz", name: "Hormuz", theatres: ["hormuz", "iran"] }, { id: "redsea", name: "Red Sea", theatres: ["redsea"] }] };
  const desk = { cols: { snapshot: [["latest", { theatres: { iran: { line: "Talks stall." }, redsea: {} } }]], briefs: [["a", { date: "2026-12-13", title: "Old" }]] } };
  assert.deepEqual(topTexts(desk, { brief: { date: "2026-12-14", title: "New" } }, taxonomy),
    { brief: { date: "2026-12-14", title: "New" }, corridors: [{ id: "hormuz", name: "Hormuz", line: "Talks stall." }] });
  assert.equal(topTexts(desk, null, taxonomy).brief.title, "Old");
  assert.equal(topTexts(desk, { brief: { date: "2026-12-14", title: "New", wire: true } }, taxonomy).brief, null);
  assert.deepEqual(topTexts(null, null, {}), { brief: null, corridors: [] });
});
