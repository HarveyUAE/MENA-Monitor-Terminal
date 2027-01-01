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

const story = (rows, summary) => ({ lead: rows[0], items: rows, summary });
const store = (keys = [], copies = {}) => {
  const k = memory(keys), c = memory(copies);
  return { k, c, make: () => T.createSaved({ load: k.load, save: k.save, loadCopies: c.load, saveCopies: c.save, idOf }) };
};

test("saved rewrites URL entries to eventIds and keeps unknown ones", () => {
  const { k, make } = store(["https://a.test/1", "https://a.test/unknown"]), saved = make();
  assert.ok(saved.has(row("https://a.test/1", "evt1")), "matches by URL before the wire is read");
  assert.ok(saved.sync([story([row("https://a.test/1", "evt1")])]));
  assert.deepEqual(k.get(), ["evt1", "https://a.test/unknown"]);
  assert.ok(saved.has(row("https://zzz.test/", "evt1")));
  assert.deepEqual(saved.lost(), ["https://a.test/unknown"], "nothing was kept for it");
  assert.equal(saved.toggle(row("https://a.test/1", "evt1")), false);
  assert.equal(saved.toggle(row("https://n.test/", "evt9")), true);
  saved.forget(saved.lost());
  assert.deepEqual(k.get(), ["evt9"]);
});

test("a saved story outlives the wire, in a new visit too", () => {
  const { c, make } = store(), first = make(), x = { ...row("https://a.test/1", "evt1"), severity: 5, storySeverity: 2, approvedUpdate: { text: "assessed" }, evidence: { status: "confirmed" } };
  const summary = { text: "The publisher's words.", publisher: "A", url: x.url, kind: "publisher" };
  first.toggle(x, story([x, row("https://b.test/2", "evt1")], summary), 5);
  assert.deepEqual(first.offWire(), [], "still on the wire");
  const later = make();
  later.sync([story([row("https://c.test/3", "evt3")])]);
  const [{ key, copy }] = later.offWire();
  assert.equal(key, "evt1");
  assert.equal(copy.items[0].storySeverity, 2, "the settled severity");
  assert.deepEqual([copy.at, copy.total, copy.items.map(i => i.url), copy.summary.text], [5, 2, ["https://a.test/1", "https://b.test/2"], summary.text]);
  assert.doesNotMatch(JSON.stringify(c.get()), /assessed|confirmed/, "assessments can be corrected later, so they are not copied");
  assert.equal(later.find("https://b.test/2").key, "evt1");
  assert.ok(later.has({ ...copy.items[1], eventId: "", savedKey: key }));
});

test("a copy follows the story while it is on the wire, and a later visit without a summary keeps the old one", () => {
  const { c, make } = store(), saved = make(), x = row("https://a.test/1", "evt1");
  saved.toggle(x, story([x], { text: "Words", publisher: "A", url: x.url }));
  assert.equal(saved.sync([story([x])]), false, "nothing new, nothing written");
  assert.ok(saved.sync([story([x, row("https://b.test/2", "evt1")])]));
  assert.deepEqual([c.get().evt1.total, c.get().evt1.summary.text], [2, "Words"]);
  assert.ok(saved.sync([story([row("https://a.test/1", "evt7")])], { resolve: k => k === "evt1" ? "evt7" : "" }), "merged into another event");
  assert.deepEqual(saved.keys(), ["evt7"]);
  assert.ok(saved.sync([story([row("https://a.test/1")])]), "filed without an eventId");
  assert.deepEqual([saved.keys(), saved.has(row("https://a.test/1")), saved.offWire()], [["https://a.test/1"], true, []]);
});

test("removing a saved story can be undone, and saving it again needs no wire", () => {
  const { k, c, make } = store(), saved = make(), [a, b] = [row("https://a.test/1", "evt1"), row("https://b.test/2", "evt2")];
  saved.toggle(a, story([a])); saved.toggle(b, story([b]));
  saved.sync([]);
  const entry = saved.take({ ...a, savedKey: "evt1" });
  assert.deepEqual([k.get(), Object.keys(c.get())], [["evt2"], ["evt2"]]);
  saved.putBack(entry);
  assert.deepEqual([k.get(), saved.offWire().map(s => s.key)], [["evt1", "evt2"], ["evt1", "evt2"]]);
  saved.take(a);
  assert.equal(saved.toggle(a), true);
  assert.ok(c.get().evt1);
});

test("damaged copies are ignored, a full browser is reported, and another tab's change is read without writing", () => {
  const { k, c, make } = store(["evt1", "evt2"], { evt1: { items: [null, { title: 5 }] }, evt2: 7, evt3: { items: [row("https://z.test/")] } });
  assert.deepEqual(make().lost(), ["evt1", "evt2"]);
  const full = T.createSaved({ ...memory([]), saveCopies: () => false, idOf }), x = row("https://a.test/1", "evt1");
  full.toggle(x, story([x]));
  assert.equal(full.stored(), false);
  const saved = make();
  saved.keys(); k.save(["evt9"]); c.save({ evt9: { items: [row("https://n.test/", "evt9")] } });
  saved.reload();
  saved.sync([story([{ ...row("https://n.test/", "evt9"), title: "New headline" }])], { write: false });
  assert.deepEqual([saved.keys(), saved.offWire(), c.get().evt9.items[0].title], [["evt9"], [], "https://n.test/"]);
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

test("a saved report follows the correct split child without dragging the old summary along", () => {
  const {c,make} = store(), saved = make();
  const keep = row("https://a.test/1","one"), other = row("https://b.test/2","one");
  saved.toggle(keep, story([keep,other],{text:"Superseded",publisher:"B",url:other.url}));
  saved.sync([story([other]),story([{...keep,eventId:"two"}])]);
  assert.deepEqual(saved.keys(),["two"]);
  assert.equal(c.get().two.summary,undefined);
});

test("revision or withdrawn update invalidates a saved excerpt and a recycled URL cannot move the save", () => {
  for(const change of [{correction:{at:"2026-12-17"}},{updateRemovedAt:"2026-12-17"}]){
    const {c,make} = store(), saved=make(), source=row("https://a.test/1","one");
    saved.toggle(source,story([source],{text:"Superseded",publisher:"A",url:source.url}));
    saved.sync([story([{...source,...change}])]);
    assert.equal(c.get().one.summary,undefined);
    saved.sync([story([{...source,eventId:"two",title:"Unrelated new story"}])]);
    assert.match(saved.keys()[0],/^copy-/);
    assert.equal(saved.offWire()[0].copy.items[0].title, source.title);
    assert.equal(saved.has({...source,eventId:"two",title:"Unrelated new story"}),false);
  }
});

test("a URL-only save remains a separate local copy when a live page changes subject", () => {
  const {make}=store(), saved=make(), a=row("https://a.test/live"), b={...a,title:"Unrelated",eventId:"other"};
  saved.toggle(a,story([a]));
  saved.sync([story([b])]);
  assert.equal(saved.has(b),false);
  const [{key,copy}]=saved.offWire();
  assert.match(key,/^copy-/);
  assert.equal(copy.items[0].title,a.title);
  assert.equal(saved.find(key).copy,copy);
  assert.equal(saved.toggle(b,story([b])),true);
  assert.equal(saved.size(),2);
  saved.take({...a,savedKey:key});
  assert.equal(saved.has(b),true);
});

test("only changes observed after the read edition reopen a stable event", () => {
  const io = memory([]);
  const x = row("a", "story"), y = row("b", "story");
  const event = {eventId:"story"}, eventOf = () => event;
  const first = Date.parse("2026-12-27T12:00Z"), next = first + 60000;
  const read = T.createRead({...io,idOf,eventOf,edition:()=>first});
  read.add(x);
  event.last = "2026-12-27T12:01Z";
  event.materialRevision = "routine-copy-edit";
  assert.ok(read.has(y));
  event.changeLog = [{at:new Date(next).toISOString(),kind:"correction",sourceId:"ref"}];
  assert.equal(read.has(y),false);
  assert.equal(read.changes(event).length,1);
  const loaded = T.createRead({...io,idOf,eventOf,edition:()=>next});
  assert.equal(loaded.has(x),false);
  loaded.add([x,y]);
  assert.ok(loaded.has(y));
  assert.equal(loaded.size(),1);
  assert.deepEqual(loaded.changes(event),[]);
  loaded.add(x,first);
  assert.ok(loaded.has(x));
  loaded.remove(y);
  assert.equal(loaded.has(x),false);
  assert.deepEqual(loaded.changes(event),[]);
});

test("legacy URLs have no invented change baseline", () => {
  const io = memory(["a"]);
  const event = {eventId:"e",changeLog:[{at:"2026-12-27T12:01Z",sourceId:"ref"}]};
  const read = T.createRead({...io,idOf,eventOf:()=>event});
  assert.ok(read.has(row("a","e")));
  assert.deepEqual(read.changes(event),[]);
});
