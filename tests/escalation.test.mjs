// Major-escalation mode: the headline by rule, odds under review and the pinned story. No file changes nothing.
import {test} from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";
import {modules, topStories} from "../scripts/top_stories.mjs";
import "../page-answers.js";

const {escalation, strikes, underReview, reviewReason, assumesIran} = globalThis.MenaAnswers;
const now = Date.parse("2027-01-02T08:30:00Z"), hour = 36e5, at = hours => new Date(now - hours * hour).toISOString();
const file = extra => ({version: 1, checkedAt: at(.5), active: true, since: "2027-01-01T22:24:00Z", lastMet: at(1), set: "iran",
  attackers: ["US", "IL"], targets: ["IR"], theatres: ["iran"], reach: ["SA", "AE", "QA", "KW", "BH"], leadEventId: "lead", ...extra});
const first = "The US and Israel are striking Iran.";

test("the headline says who is striking whom, then which Gulf states were fired at", () => {
  assert.equal(strikes(file({reach: []}), now), first);
  assert.equal(strikes(file({reach: ["SA", "KW"]}), now), first + " Iran has fired at Saudi Arabia and Kuwait.");
  assert.equal(strikes(file({reach: ["SA", "AE", "QA", "KW", "BH", "OM"]}), now), first + " Iran has fired at Saudi Arabia, the UAE, Qatar, Kuwait, Bahrain and Oman.");
  assert.equal(strikes(file({reach: ["SA", "AE", "QA", "KW", "BH", "OM"]}), now, 100), first + " Iran has fired at Saudi Arabia, the UAE, Qatar and 3 other Gulf states.");
  assert.equal(strikes(file({attackers: ["IL"], reach: []}), now), "Israel is striking Iran.");
  assert.equal(strikes(file({lastMet: at(3.9), reach: []}), now), first);
  assert.equal(strikes(file({lastMet: at(4), reach: []}), now), "The US and Israel struck Iran.");
});
test("no file, an inactive one, a stale one or an unknown side says nothing", () => {
  for (const none of [undefined, null, {}, {version: 1, active: false, checkedAt: at(0), last: file()}, file({checkedAt: at(6.1)}), file({attackers: ["<b>"]})]) assert.equal(strikes(none, now), "");
  assert.equal(escalation(file({checkedAt: at(6.1)}), now), null);
  assert.equal(escalation(file({checkedAt: at(-48)}), now), null);   // nor one from far ahead of the reader's clock
});
test("odds are under review only when set before the strikes, and only for the set named", () => {
  assert.equal(underReview(file(), "iran", "2027-01-01T18:00:00Z", now), true);
  assert.equal(underReview(file(), "iran", "2027-01-02T06:00:00Z", now), false);
  assert.equal(underReview(file(), "redsea", "2027-01-01T18:00:00Z", now), false);
  assert.equal(underReview(undefined, "iran", "2027-01-01T18:00:00Z", now), false);
  assert.equal(underReview(file({checkedAt: at(7)}), "iran", "2027-01-01T18:00:00Z", now), false);
  assert.equal(reviewReason("2027-01-01T18:00:00Z"), "These estimates were set on 1 Jan, before the strikes began.");
  assert.equal(assumesIran({id: "redsea", resolution: {condition: {set: "iran", outcome: "base"}}}), true);
  assert.equal(assumesIran({id: "redsea"}), false);
});

// The verdict on Today, from situation-now.js in a sandbox with no page.
function verdict(files, levels = {iran: 5, YE: 5}) {
  const src = readFileSync(new URL("../situation-now.js", import.meta.url), "utf8")
    .replace("window.MenaGulfNow = {", "window.seed = v => { Object.assign(data, v); asked = true; }; window.MenaGulfNow = {");
  const level = n => ({level: n, assessedAt: new Date().toISOString()});
  const snapshot = {theatres: {iran: level(levels.iran)}, states: {YE: level(levels.YE)}, chokepoints: {hormuz: {ladder: "Closed", assessedAt: new Date().toISOString()}}};
  const window = {MenaAnswers: globalThis.MenaAnswers};
  vm.runInContext(src, vm.createContext(Object.assign(window, {window, Event, location: {hash: ""}, innerWidth: 1440, setTimeout() {}, setInterval() {}, addEventListener() {},
    fetch: () => Promise.reject(new Error("offline")), history: {}, document: {getElementById: () => null, querySelector: () => null, querySelectorAll: () => [], addEventListener() {}, dispatchEvent() {}}})));
  window.seed({desk: {cols: {snapshot: [["latest", snapshot]]}}, ...files});
  return window.MenaGulfNow.verdict(window.MenaGulfNow.gates());
}
const live = extra => file({checkedAt: new Date().toISOString(), lastMet: new Date().toISOString(), ...extra});

test("Today leads with the strikes, and the strait sentence moves below", () => {
  const plain = verdict({}), war = verdict({escalation: live({reach: []})});
  assert.equal(war.head, first);
  assert.ok(war.sub.startsWith(plain.head));
  assert.match(war.sub, /Iran and Yemen are at the highest risk level/);
  assert.doesNotMatch(verdict({escalation: live()}, {iran: 4, YE: 5}).sub, /highest risk level/);
  for (const off of [{version: 1, active: false, checkedAt: new Date().toISOString()}, live({checkedAt: "2026-01-01T00:00:00Z"}), undefined]) assert.equal(JSON.stringify(verdict({escalation: off})), JSON.stringify(plain));
});

test("the named story is first on Today and in top.json, once, and only while the wire holds it", () => {
  const event = (id, title, hoursAgo, extra = {}) => ({key: "key-" + id, eventId: id, title, theatre: "iran", severity: 4, size: 1, first: at(hoursAgo + 1), last: at(hoursAgo),
    items: ["https://example.org/" + id], evidence: {status: "reported"}, ...extra});
  const feed = events => ({lastSuccessfulCheck: at(0), events, items: events.map(e => ({title: e.title, url: e.items[0], eventKey: e.key, t: e.last, theatre: e.theatre}))});
  const site = modules(), ids = (events, esc) => topStories(feed(events), site, now, esc).rows.map(r => r.id);
  const others = [event("a", "Drones hit Ruwais refinery", 1, {theatre: "gulf"}), event("b", "Kuwait's air defences repel missile attack", 2, {theatre: "gulf"})];
  const lead = event("lead", "US and Israel launch strikes on Iran", 9, {severity: 3});
  assert.notEqual(ids([...others, lead])[0], "lead");
  const pinned = ids([...others, lead], file());
  assert.equal(pinned[0], "lead");
  assert.equal(pinned.filter(id => id === "lead").length, 1);
  assert.deepEqual(ids(others, file()), ids(others));
  const held = [...others, {...lead, digestEligible: false}];
  assert.deepEqual(ids(held, file()), ids(held));
  assert.deepEqual(ids([...others, lead], file({checkedAt: at(7)})), ids([...others, lead]));
});
