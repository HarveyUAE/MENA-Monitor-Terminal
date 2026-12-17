import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const T = require("../news-triage.js");
const SS = require("../saved-searches.js");
const NS = require("../news-state.js");

const memory = initial => { let v = initial; return { load: () => v, save: x => { v = x; }, get: () => v }; };
const row = (url, eventId = "") => ({ url, title: url, t: "2026-12-17T00:00:00Z", eventId });
const idOf = r => r.eventId || "";

test("legacy read URLs are hashed on load and still match", () => {
  const io = memory(["https://a.test/1", "https://a.test/2"]);
  const read = T.createRead({ ...io, idOf });
  assert.ok(read.has(row("https://a.test/1")));
  assert.ok(!read.has(row("https://a.test/3")));
  read.add(row("https://a.test/3"));
  assert.ok(io.get().every(k => k.startsWith("~")), "stored keys are hashed");
  assert.equal(io.get().length, 3);
});

test("a story read by eventId is read for every report, and unread removes both keys", () => {
  const io = memory([]);
  const read = T.createRead({ ...io, idOf });
  read.add(row("https://a.test/x", "evt1"));
  assert.ok(read.has(row("https://b.test/other", "evt1")), "another report of the same story");
  assert.ok(read.remove(row("https://b.test/other", "evt1")));
  assert.ok(!read.has(row("https://a.test/x", "evt1")));
});

test("read keeps the newest 2000 keys", () => {
  const io = memory([]);
  const read = T.createRead({ ...io, idOf });
  read.add(Array.from({ length: 2100 }, (_, i) => row("https://a.test/" + i)));
  assert.equal(read.size(), 2000);
  assert.ok(!read.has(row("https://a.test/0")) && read.has(row("https://a.test/2099")));
});

test("saved migrates URL entries to eventIds and keeps unknown ones", () => {
  const io = memory(["https://a.test/1", "https://a.test/unknown"]);
  const saved = T.createSaved({ ...io, idOf });
  assert.ok(saved.has(row("https://a.test/1", "evt1")), "matches by URL before migration");
  assert.ok(saved.migrate([row("https://a.test/1", "evt1")]));
  assert.deepEqual(io.get(), ["evt1", "https://a.test/unknown"]);
  assert.ok(saved.has(row("https://zzz.test/", "evt1")));
  assert.equal(saved.toggle(row("https://a.test/1", "evt1")), false);
  assert.deepEqual(io.get(), ["https://a.test/unknown"]);
  assert.equal(saved.toggle(row("https://n.test/", "evt9")), true);
});

test("saved searches: clean, query round trip, suggested name", () => {
  const rows = SS.clean([{ name: " Hormuz  energy ", query: "#theatre=hormuz&topic=Energy", alert: true }, { name: "hormuz energy", query: "q=x" }, { name: "bad", query: "<script>" }, { name: "", query: "q=y" }]);
  assert.deepEqual(rows, [{ name: "Hormuz energy", query: "theatre=hormuz&topic=Energy", alert: true }]);
  const state = { ...NS.defaultState(), theatre: "hormuz", tag: "Energy", q: "tanker", triage: "unread" };
  const query = SS.queryOf(NS, state);
  assert.deepEqual(NS.parseNewsRoute(SS.hrefOf({ query })).state, state, "the saved query reproduces the same filter");
  assert.equal(SS.queryOf(NS, NS.defaultState()), "");
  assert.equal(SS.suggestName(state, { theatre: () => "Hormuz" }), "Hormuz, Energy, \u201ctanker\u201d, unread");
});

test("a saved-search alert matches on theatre, country, topic, source type and text only", () => {
  const compile = (query, alert = true) => SS.compile(NS, [{ name: "n", query, alert }]);
  const [rule] = compile("theatre=hormuz&topic=Energy&q=tanker");
  const meta = { theatre: "hormuz", countries: ["IR"], tag: "Energy", label: "wire" };
  assert.ok(SS.hit(rule, "Tanker rates jump", meta));
  assert.ok(!SS.hit(rule, "Tanker rates jump", { ...meta, theatre: "redsea" }));
  assert.ok(!SS.hit(rule, "Port closed", meta), "text must match");
  assert.ok(!SS.hit(rule, "Tanker", { ...meta, tag: "Conflict" }));
  assert.ok(SS.hit(compile("topic=Politics")[0], "x", { tag: "Diplomacy" }), "Diplomacy counts as Politics");
  assert.ok(SS.hit(compile("country=IR")[0], "x", meta) && !SS.hit(compile("country=KW")[0], "x", meta));
  assert.deepEqual(compile("triage=unread&multi=1"), [], "no content filter, no alert");
  assert.deepEqual(compile("theatre=hormuz", false), [], "alert off compiles to nothing");
});
