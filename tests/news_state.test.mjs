import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const NS = require("../news-state.js");
const SL = require("../storylines.js");

const now = Date.parse("2026-12-16T06:00:00Z");
const iso = h => new Date(now - h * 3600e3).toISOString();
const rep = (title, extra = {}) => ({ title, t: iso(1), url: "https://x.test/" + encodeURIComponent(title), theatre: "hormuz", tag: "Shipping", label: "wire", grade: "B3", source: "Wire", severity: 3, ...extra });
const wrap = items => ({ lead: items[0], items });

function deps(extra = {}) {
  const read = new Set(), saved = new Set();
  return {
    isRead: x => read.has(x.url), isSaved: x => saved.has(x.url), read, saved,
    publisherPreview: () => false, reportUpdate: () => false, approvedNews: () => null,
    inCtry: (x, c) => c === "all" || (x.countries || []).includes(c), topicOf: t => t === "Diplomacy" ? "Politics" : t || "Other",
    broadEvents: new Set(), events: L => L.map(x => wrap([x])), storylines: SL, eventPrimaryRecords: () => [],
    visibleEventUpdate: () => false, sameIncident: () => false, ...extra,
  };
}
const build = (news, state, o = {}) => NS.buildStories({ news, state: { ...NS.defaultState(), ...state }, live: false, deps: deps(o.deps), ...o });

test("the default state serialises to the bare route and parses back", () => {
  assert.equal(NS.serialiseNewsRoute(NS.defaultState()), "#wires");
  assert.deepEqual(NS.parseNewsRoute("#wires"), { state: NS.defaultState(), mode: null, story: null });
});

test("every filter survives a serialise and parse round trip", () => {
  const state = { hours: 6, start: now, tag: "Energy", theatre: "hormuz", label: "wire", country: "IR", triage: "unread", q: "tanker & crew / 100%", hideAgg: true, primaryOnly: true, multi: true, exp: "gulf", lens: "energy", confirmedOnly: true };
  for (const mode of [null, "stories", "wire"]) {
    const hash = NS.serialiseNewsRoute(state, { mode });
    assert.match(hash, /^#wires/);
    assert.deepEqual(NS.parseNewsRoute(hash), { state, mode, story: null });
  }
});

test("#wires/saved keeps working and the old and new forms agree", () => {
  const parsed = NS.parseNewsRoute("#wires/saved");
  assert.equal(parsed.state.triage, "saved");
  assert.equal(NS.serialiseNewsRoute(parsed.state), "#wires/saved");
  assert.equal(NS.parseNewsRoute("#wires/saved?theatre=hormuz").state.theatre, "hormuz");
  assert.equal(NS.serialiseNewsRoute({ ...NS.defaultState(), triage: "saved", theatre: "hormuz" }), "#wires/saved?theatre=hormuz");
});

test("the example link from the plan restores its filters", () => {
  const { state } = NS.parseNewsRoute("#wires?theatre=hormuz&topic=Energy");
  assert.equal(state.theatre, "hormuz");
  assert.equal(state.tag, "Energy");
  assert.equal(NS.serialiseNewsRoute(state), "#wires?theatre=hormuz&topic=Energy");
});

test("parameters are order-free and bad values fall back to the default", () => {
  const a = NS.parseNewsRoute("#wires?topic=Energy&theatre=hormuz").state;
  const b = NS.parseNewsRoute("#wires?theatre=hormuz&topic=Energy").state;
  assert.deepEqual(a, b);
  const bad = NS.parseNewsRoute("#wires?topic=Bogus&triage=nope&src=x&theatre=a/b<script>&country=%00&multi=yes").state;
  assert.deepEqual(bad, NS.defaultState());
  assert.equal(NS.parseNewsRoute("#wires?q=" + "a".repeat(500)).state.q.length, 120);
});

test("other routes are not News routes", () => {
  for (const hash of ["#overview", "#wireless", "#event/wire/x", "", undefined, "#signals/area=x"]) assert.equal(NS.parseNewsRoute(hash), null, String(hash));
});

test("the mode is only in the path and never changes the filters", () => {
  assert.equal(NS.parseNewsRoute("#wires/wire").mode, "wire");
  assert.equal(NS.parseNewsRoute("#wires/stories?theatre=iran").mode, "stories");
  assert.equal(NS.parseNewsRoute("#wires/bogus").mode, null);
  assert.equal(NS.serialiseNewsRoute({ ...NS.defaultState(), triage: "all" }, { mode: "stories" }), "#wires/stories?triage=all");
});

test("Everything is a triage value, and the Wire clusters stories instead of listing reports", () => {
  const news = [rep("Tanker seized near Hormuz", { severity: 1 }), rep("Port talks resume", { theatre: "gulf", severity: 1 })];
  const stories = build(news, { triage: "all" });
  assert.equal(stories.byReport, undefined, "there is no per-report mode any more");
  assert.equal(stories.cl.length, 2);
  assert.match(stories.count.text, /^2 stories from 2 reports$/);
  const wire = build(news, { triage: "all" }, { live: true });
  assert.equal(wire.cl.length, 2, "Wire lists stories, one row each");
  assert.match(wire.count.text, /^2 stories from 2 reports$/);
  assert.match(build([news[0]], { triage: "all" }).count.text, /^1 story from 1 report$/);
  // Mode and triage are independent: every pairing is defined.
  for (const live of [false, true]) for (const triage of NS.TRIAGES) {
    const m = build(news, { triage }, { live });
    assert.equal(m.live, live);
    assert.ok(Array.isArray(m.cl), `${live}/${triage}`);
  }
});

test("the Wire clusters duplicates into one row and orders stories by their latest report", () => {
  const dup = [rep("Basra tanker hit", { t: iso(5), url: "https://x.test/a" }), rep("Basra tanker hit by drones", { t: iso(1), url: "https://x.test/b" })];
  const other = rep("Fujairah anchorage debris", { t: iso(2), url: "https://x.test/c" });
  const events = L => [wrap([L[0], L[1]]), wrap([L[2]])];
  const wire = NS.buildStories({ news: [...dup, other], state: { ...NS.defaultState(), triage: "all" }, live: true, deps: deps({ events }) });
  assert.equal(wire.cl.length, 2, "two reports of one development are one row");
  assert.equal(wire.cl[0].items.length, 2);
  assert.equal(wire.cl[0].items[1].url, "https://x.test/b");
  assert.equal(wire.groups, null, "the Wire has no storyline sections");
});

test("daily activity per theatre fills seven buckets, oldest first", () => {
  const news = [rep("a", { t: iso(1) }), rep("b", { t: iso(2) }), rep("c", { t: iso(30) }), rep("d", { t: iso(24 * 9) })];
  const out = NS.dailyByTheatre(news, now);
  assert.equal(out.hormuz.length, 7);
  assert.equal(out.hormuz[6], 2, "today");
  assert.equal(out.hormuz[5], 1, "yesterday");
  assert.equal(out.hormuz.reduce((a, b) => a + b, 0), 3, "older than a week is dropped");
});

test("Signal hides low-severity events, Everything shows them", () => {
  const low = [rep("Routine statement", { severity: 1 })];
  assert.equal(build(low, { triage: "signal" }).cl.length, 0);
  assert.equal(build(low, { triage: "all" }).cl.length, 1);
  const empty = build(low, { triage: "signal" });
  assert.match(empty.empty, /Signal hides 1 story of lower severity/);
  assert.deepEqual(empty.emptyAction, { key: "triage-all", label: "Show them" });
  assert.equal(empty.hiddenBySignal, 1);
  assert.equal(build(low, { triage: "all" }).hiddenBySignal, 0);
});

test("an empty list says why and offers the one change that fills it", () => {
  const news = [rep("A Hormuz tanker", { countries: ["IR"] })];
  const none = build(news, { triage: "all", q: "zzzz-no-match" });
  assert.match(none.empty, /No stories match/);
  assert.deepEqual(none.emptyAction, { key: "clear", label: "Clear filters" });
  assert.match(build([], { triage: "all" }).empty, /fills at the next refresh/);
  assert.equal(build([], { triage: "all" }).emptyAction, null);
});

test("filters: topic, theatre, country, source type, aggregators, search and read state", () => {
  const news = [
    rep("A Hormuz tanker", { countries: ["IR"] }),
    rep("B Red Sea attack", { theatre: "redsea", tag: "Conflict", label: "regional", countries: ["YE"] }),
    rep("C relay copy", { label: "aggregator", tag: "Energy" }),
  ];
  const d = deps();
  const count = state => NS.buildStories({ news, state: { ...NS.defaultState(), triage: "all", ...state }, live: true, deps: d }).cl.length;
  assert.equal(count({}), 3);
  assert.equal(count({ tag: "Conflict" }), 1);
  assert.equal(count({ theatre: "redsea" }), 1);
  assert.equal(count({ country: "YE" }), 1);
  assert.equal(count({ label: "aggregator" }), 1);
  assert.equal(count({ hideAgg: true }), 2);
  assert.equal(count({ q: "  RED sea " }), 1);
  d.read.add(news[0].url);
  assert.equal(count({ triage: "unread" }), 2, "unread hides read reports");
  d.saved.add(news[1].url);
  assert.equal(count({ triage: "saved" }), 1);
  assert.equal(count({ triage: "tier1" }), 3);
});

test("an empty Saved list offers all saved stories only when a filter is on", () => {
  const news = [rep("Red Sea convoy", { theatre: "redsea" })];
  const run = state => NS.buildStories({ news, state: { ...NS.defaultState(), triage: "saved", ...state }, live: false, deps: deps({}) });
  assert.equal(run({}).emptyAction, null);
  assert.deepEqual(run({ theatre: "hormuz" }).emptyAction, { key: "saved", label: "Show all saved" });
});

test("copies of saved stories follow the stories still on the wire, whatever their dates", () => {
  const kept = { ...rep("Kept", { t: iso(1) }), savedKey: "k" }, onWire = rep("On the wire", { t: iso(30) }), all = [kept, onWire];
  const events = rows => all.filter(x => rows.includes(x)).map(x => ({ lead: x, items: [x], matchItems: [x], ...(x.savedKey ? { kept: {} } : {}) }));
  for (const live of [true, false]) {
    const m = NS.buildStories({ news: all, state: { ...NS.defaultState(), triage: "saved" }, live, deps: { ...deps({}), isSaved: () => true, events } });
    assert.deepEqual(m.cl.map(c => c.lead.title), ["On the wire", "Kept"]);
  }
});

test("Smart Lenses filter Gulf Direct, Energy & Shipping, and Confirmed stories cleanly", () => {
  const mk = (title, extra, ranked) => ({ lead: rep(title, extra), items: [rep(title, extra)], ranked });
  const clusters = [
    mk("Tanker struck in Hormuz", { theatre: "hormuz", tag: "Shipping" }, { theatre: "hormuz", exposure: "gulf-direct", evidence: { status: "confirmed", independentCount: 2 } }),
    mk("Beirut border clashes", { theatre: "lebanon", tag: "Conflict" }, { theatre: "lebanon", exposure: "regional", evidence: { status: "claimed", partisanOnly: true, independentCount: 0 } }),
    mk("OPEC+ holds crude quota", { theatre: "opec", tag: "Energy" }, { theatre: "opec", exposure: "transmission", evidence: { status: "confirmed", official: true } }),
  ];
  const news = clusters.map(c => c.lead);
  const events = pool => clusters.filter(c => pool.some(x => x.url === c.lead.url));
  const run = state => NS.buildStories({ news, state: { ...NS.defaultState(), triage: "all", ...state }, live: true, deps: deps({ events }) }).cl.length;
  assert.equal(run({ exp: "gulf" }), 1);
  assert.equal(run({ lens: "energy" }), 2);
  assert.equal(run({ confirmedOnly: true }), 2);
  assert.equal(NS.parseNewsRoute("#wires?exp=gulf&ev=confirmed&lens=energy").state.confirmedOnly, true);
});

test("the rail counts reports per theatre and keeps the selected theatre at zero", () => {
  const rows = NS.theatreCounts([rep("a"), rep("b"), rep("c", { theatre: "redsea" })], "iran");
  assert.deepEqual(rows, [["all", 3], ["hormuz", 2], ["redsea", 1], ["iran", 0]]);
});

test("storyline grouping and leads match the Storylines module", () => {
  const news = [
    rep("Houthis vow retaliation after coalition strikes in Sanaa", { theatre: "redsea", severity: 4, tag: "Conflict" }),
    rep("Tanker struck off Fujairah", { severity: 4 }),
    rep("Minor opinion piece", { severity: 1 }),
  ];
  const model = build(news, { triage: "signal" });
  const direct = SL.group(SL.signal(news.map(x => wrap([x])).map(c => ({ ...c, ranked: undefined }))));
  assert.deepEqual(model.groups.map(g => g.storyline.id), direct.map(g => g.storyline.id));
  assert.deepEqual(model.cl.map(c => c.lead.title), direct.flatMap(g => g.events).map(c => c.lead.title));
  assert.ok(model.leadRows.length >= 1 && model.leadRows.length <= 5);
  assert.equal(model.withPublicRow, true, "the public-sources slot appears only on the unfiltered Stories list");
  assert.equal(build(news, { triage: "signal", tag: "Conflict" }).withPublicRow, false);
});

test("the list is windowed: only a page of events is shown outside storylines", () => {
  const news = Array.from({ length: 130 }, (_, i) => rep("Report " + i, { t: iso(i / 10 + 1) }));
  const model = build(news, { triage: "all" }, { live: true, cap: NS.PAGE, narrow: true });
  assert.equal(model.cl.length, 130);
  assert.equal(model.shown.length, NS.PAGE);
});

test("active filter count drives the Filters button", () => {
  assert.equal(NS.activeCount(NS.defaultState()), 0);
  assert.equal(NS.activeCount({ ...NS.defaultState(), tag: "Energy", q: "  ", multi: true }), 2);
});

test("a story route keeps the list filters and round trips", () => {
  const p = NS.parseNewsRoute("#wires/story/abc123?theatre=hormuz&mode=wire");
  assert.equal(p.story, "abc123");
  assert.equal(p.state.theatre, "hormuz");
  assert.equal(p.mode, "wire");
  const url = "https://x.test/a?b=1";
  const hash = NS.serialiseNewsRoute(p.state, { mode: "wire", story: url });
  assert.equal(NS.parseNewsRoute(hash).story, url);
  assert.equal(NS.serialiseNewsRoute(p.state, { mode: "wire" }), "#wires/wire?theatre=hormuz");
});

test("the theatre filter uses the event theatre the card shows, and the rail counts agree", () => {
  const a = rep("Tanker hit", { theatre: "horn", url: "https://x.test/a" });
  const b = rep("Tanker hit, second report", { theatre: "horn", url: "https://x.test/b" });
  const c = rep("Gulf item", { theatre: "gulf", url: "https://x.test/c" });
  // One story whose reports sit in the horn theatre while the event itself is redsea.
  const story = { items: [a, b], lead: a, ranked: { theatre: "redsea" } };
  const other = { items: [c], lead: c };
  const events = L => [story, other].map(s => ({ ...s, items: s.items.filter(x => L.includes(x)) })).filter(s => s.items.length);
  const d = { events, eventTheatre: s => (s.ranked && s.ranked.theatre) || s.lead.theatre };
  const model = state => NS.buildStories({ news: [a, b, c], state: { ...NS.defaultState(), triage: "all", ...state }, live: true, deps: deps(d) });
  assert.equal(model({ theatre: "redsea" }).cl.length, 1, "event theatre redsea matches although the reports say horn");
  assert.equal(model({ theatre: "horn" }).cl.length, 0, "report-level theatre no longer matches");
  const every = model({ theatre: "redsea" }).cl.every(s => d.eventTheatre(s) === "redsea");
  assert.ok(every);
  const m = model({});
  assert.deepEqual(NS.theatreCountsByEvent(m.theatreRows, "all", m.eventTheatre), [["all", 3], ["redsea", 2], ["gulf", 1]]);
});

test("Wire groups after sorting, preserves evidence per story and retains every report", () => {
  const older = rep("Earlier account", {t:iso(3)});
  const newest = rep("Latest account", {t:iso(1)});
  const separate = rep("Another event", {t:iso(2)});
  const evidence = {status:"attributed"};
  const d = deps({
    events: pool => pool.map(x=>({...wrap([x]),ranked:{evidence:x===newest?evidence:{status:"confirmed"}}})),
    relatedGroups: ([a,b,c]) => [{first:a,related:[c]}, {first:b,related:[]}],
  });
  const model=NS.buildStories({news:[older,newest,separate],state:NS.defaultState(),live:true,deps:d});
  assert.deepEqual(model.cl.map(c=>c.lead), [newest,separate]);
  assert.deepEqual(model.cl[0].items,[newest]);
  assert.equal(model.cl[0].ranked.evidence,evidence);
  assert.equal(model.cl[0].related[0].lead,older);
  assert.equal(model.cl[0].related[0].ranked.evidence.status,"confirmed");
  assert.equal(model.L.length,3);
});

test("top slots compare secondary locations without hiding accounts from storylines", () => {
  const a = rep("Suspected assassination of scientist", { severity: 4 });
  const b = rep("Suspected assassination near Tehran", { severity: 4 });
  const c = rep("Assassination near Tehran under investigation", { severity: 4 });
  const model = build([a, b, c], { triage: "signal" }, { deps: deps({
    events: () => [wrap([a, b]), wrap([c])],
    eventTheatre: () => "iran",
    sameIncident: (x, y) => [x, y].every(r => r.theatre === "iran" && r.incidentTitles.some(t => t.includes("Tehran"))),
  }) });
  assert.equal(model.leadRows.length, 1);
  assert.equal(model.groups.flatMap(g => g.events).length, 2);
  assert.equal(a.incidentTitles, undefined);
});

test("the News lead window leaves older developments accessible in groups and Wire", async () => {
  const {modules} = await import("../scripts/top_stories.mjs");
  const {currentDevelopment,balanceLeads} = modules().MenaEvents;
  const news = [rep("Port shuts after blast"),rep("Freight traffic resumes")];
  const d = deps({now,currentDevelopment,balanceLeads,events:rows=>rows.map(x=>({...wrap([x]),
    ranked:{theatre:x.theatre,severity:4,last:x.t,newFactAt:iso(x===news[0]?38:1),score:x===news[0]?10:5}}))});
  const result = build(news,{triage:"signal"},{deps:d});
  assert.deepEqual(result.leadRows.map(c=>c.lead), [news[1]]);
  assert.equal(result.groups.flatMap(g=>g.events).length,2);
  assert.equal(build(news,{triage:"signal"},{deps:d,live:true}).cl.length,2);
});
