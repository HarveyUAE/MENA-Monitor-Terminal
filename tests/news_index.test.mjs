// news-index.js: the slim story index as the page reads it, and its fallback to feed.json.
import assert from "node:assert/strict";
import test from "node:test";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const api = require("../news-index.js");

const index = {
  version: 1, generatedAt: "2026-12-16T20:00:00Z",
  items: [
    { t: "2026-12-16T17:00:00Z", title: "Tanker sinks", source: "gCaptain", url: "https://g.example/a", grade: "B3", eventKey: "k1" },
    { t: "2026-12-16T18:00:00Z", title: "Tanker lost off Aden", source: "Gulf News", url: "https://n.example/b", eventKey: "k1" }],
  events: [{ key: "k1", impact: { theatre: "redsea", markets: [], scenarios: [], tv: "redsea" },
    summary: { text: "A tanker sank.", kind: "publisher", publisher: "gCaptain", url: "https://g.example/a" },
    primaryRecords: [{ label: "UKMTO notice", url: "https://ukmto.example/1" }], arabicCount: 2,
    evidence: { status: "confirmed", label: "Corroborated by 2 newsrooms" },
    timeline: [{ kind: "first", i: 0 }, { t: "2026-12-16T18:00:00Z", kind: "confirmation", i: 1 }] }],
};

test("an event is returned untouched until an index arrives, and when the index does not list it", () => {
  const feedEvent = { key: "k1", title: "Tanker sinks" };
  assert.equal(api.decorate(feedEvent), feedEvent);
  api.adopt(index);
  assert.equal(api.decorate({ key: "nope" }).impact, undefined);
});

test("the index fills the fields a feed.json event lacks and resolves timeline entries to full rows", () => {
  api.adopt(index);
  const out = api.decorate({ key: "k1", title: "Tanker sinks", evidence: { status: "confirmed" }, timeline: [{ t: "x", url: "u" }] });
  assert.equal(out.impact.tv, "redsea");
  assert.equal(out.summary.kind, "publisher");
  assert.equal(out.primaryRecords[0].url, "https://ukmto.example/1");
  assert.equal(out.arabicCount, 2);
  assert.equal(out.evidence.label, "Corroborated by 2 newsrooms");
  assert.equal(out.evidence.status, "confirmed");
  assert.deepEqual(out.timeline.map((e) => [e.kind, e.source, e.url]), [["first", "gCaptain", "https://g.example/a"], ["confirmation", "Gulf News", "https://n.example/b"]]);
  assert.equal(out.timeline[0].t, index.items[0].t);
  assert.equal(out.timeline[1].grade, "C3");
});

test("fields the feed event already carries are kept", () => {
  api.adopt(index);
  const own = { key: "k1", impact: { theatre: "own" }, evidence: { label: "Own label" }, timeline: [{ kind: "first", url: "u", t: "x" }] };
  const out = api.decorate(own);
  assert.equal(out.impact.theatre, "own");
  assert.equal(out.evidence.label, "Own label");
  assert.equal(out.timeline[0].url, "u");
});

test("a malformed document is ignored and the previous index stays", () => {
  api.adopt(index);
  api.adopt({ version: 2, events: [] });
  api.adopt(null);
  assert.equal(api.peek().generatedAt, index.generatedAt);
});

test("summaryDoc hands story-summary.js the summaries keyed by event", () => {
  api.adopt(index);
  const doc = api.summaryDoc();
  assert.equal(doc.version, 1);
  assert.equal(doc.stories.k1.text, "A tanker sank.");
});

test("reused keys cannot reattach withdrawn AI notes or stale context", () => {
  api.adopt({ ...index, generatedAt: "next", events: [{ ...index.events[0], title: "Earlier", note: {why:"stale"} }] });
  assert.equal(api.decorate({key:"k1", title:"Earlier"}).note, undefined);
  assert.equal(api.decorate({key:"k1", title:"Revised"}).impact, undefined);
});
