// Today shows each incident once. Several headlines about one drone attack on Kuwait, or one round of tanker
// strikes in Hormuz, count as one incident; different places or different kinds of incident stay apart.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const source = readFileSync(new URL("../events.js", import.meta.url), "utf8");
const window = {};
const document = { readyState: "loading", addEventListener() {} };
vm.runInNewContext(source, { window, document, console, setInterval, clearInterval, setTimeout, clearTimeout });
const { sameIncident, distinctRows } = window.MenaEvents;
const t = "2026-12-14T12:00:00Z", later = "2026-12-14T15:00:00Z";
const row = (key, title, theatre, last = t) => ({ key, title, theatre, last, items: ["https://example.org/" + key] });

const condemns = row("a", "UAE strongly condemns renewed Iranian drone attack on Kuwait", "iran");
const claims = row("b", "Iran's IRGC claims to have targeted US drone communication center in Kuwait - report", "iran", later);
const repel = row("c", "Kuwait's air defences repel drone attacks", "iran");

test("reports of one drone attack on Kuwait are one incident", () => {
  assert.ok(sameIncident(condemns, claims));
  assert.ok(sameIncident(condemns, repel));
  assert.equal(distinctRows([condemns, claims, repel], 3, { incidents: true }).map(r => r.key).join(), "a");
});

test("tanker strikes in Hormuz group; the same words a day apart or in another theatre do not", () => {
  const ablaze = row("d", "Three tankers ablaze after hitting naval mines in Strait of Hormuz, Iran's navy says", "hormuz");
  const five = row("e", "Update: Iran Says Five Tankers Hit Naval Mines In Strait Of Hormuz, US Denies", "hormuz", later);
  assert.ok(sameIncident(ablaze, five));
  assert.ok(!sameIncident(ablaze, { ...five, last: "2026-12-16T12:00:00Z" }));
  assert.ok(!sameIncident(ablaze, { ...five, theatre: "iran" }));
});

test("different places or different kinds of incident stay apart", () => {
  const taiz = row("f", "Hospital struck in Taiz as fighting intensifies across Yemen", "redsea");
  const hodeidah = row("g", "Yemen's Houthis say Saudi strike on Hodeidah hospital kills seven people", "redsea");
  const protest = row("h", "Kuwait parliament debates budget as protests continue", "iran");
  assert.ok(!sameIncident(taiz, hodeidah), "Yemen alone does not join two strikes in different cities");
  assert.ok(!sameIncident(condemns, protest), "same place, no shared kind of incident");
  assert.equal(distinctRows([condemns, taiz, hodeidah], 3, { incidents: true }).length, 3);
});

test("without the incidents option the News list keeps its own rule", () => {
  assert.equal(distinctRows([condemns, claims, repel], 3).length, 3);
});

test("a change-log row and a feed event match on the event key", () => {
  assert.ok(sameIncident({ key: "a", title: "Anything", theatre: "gulf", at: Date.parse(t) }, condemns));
});

test("LNG carrier and tanker reports share one slot, airlines remain separate", () => {
  const tanker = row("t", "Qatari LNG tanker damaged after attack in Strait of Hormuz", "hormuz");
  assert.ok(sameIncident(tanker, row("u", "Qatar LNG carrier hit by unidentified object in Strait of Hormuz", "hormuz", later)));
  assert.ok(!sameIncident(tanker, row("v", "Air carrier suspends flights over Hormuz", "hormuz", later)));
});

test("a repeated headline in the briefing and change log needs no incident keywords", () => {
  const brief = row("a", "Central bank holds rates", "gulf");
  const change = { key: "b", title: " Central bank   HOLDS rates ", theatre: "gulf", at: Date.parse(later) };
  assert.ok(sameIncident(brief, change));
  assert.ok(!sameIncident(brief, { ...change, at: Date.parse(later) + 86400000 }));
  assert.ok(!sameIncident(brief, { ...change, theatre: "iran" }));
  assert.ok(!sameIncident({ ...brief, title: "Oil +2%" }, { ...change, title: "Oil -2%" }));
  assert.ok(!sameIncident({ ...brief, title: "" }, { ...change, title: "" }));
});

test("the briefing fills a duplicate's slot with the next distinct development", () => {
  const first = row("a", "Oil prices climb", "gulf");
  const duplicate = row("b", first.title, "gulf", later);
  const second = row("c", "Talks resume", "gulf");
  assert.equal(distinctRows([first, duplicate, second], 2, { incidents: true }).map(r => r.key).join(), "a,c");
});

test("UKMTO attribution does not split the same offshore tanker sinking across theatres", () => {
  const first = row("a", "Tanker Sinks After Attack Off Djibouti, Multiple Casualties Reported", "redsea");
  const update = row("b", "UKMTO gets report that tanker sunk off Djibouti after strike from projectile", "hormuz", later);
  assert.ok(sameIncident(first, update));
  for (const title of ["Tanker sunk off Oman", "Tanker damaged off Djibouti", "Freighter sunk off Djibouti"]) {
    assert.ok(!sameIncident(first, { ...update, title }));
  }
  assert.ok(!sameIncident(first, { ...update, last: "2026-12-16T12:00:00Z" }));
});

test("assassination updates use the named location in a supporting headline within 24 hours", () => {
  const a = row("blast", "Explosion near Tehran kills two in suspected assassination", "iran");
  const b = row("report", "Israel suspected in Iranian scientist assassination", "iran", later);
  const report = {eventKey:b.key, url:b.items[0], title:"Suspected assassination of scientist near Tehran"};
  const ranked = window.MenaEvents.rowsFrom({events:[a,b], items:[report]}).rows;
  assert.ok(sameIncident(...ranked));
  assert.ok(!sameIncident(a,b), "country alone is insufficient");
  assert.ok(!sameIncident(a,{...ranked[1],last:"2026-12-16T09:00:00Z"}));
  assert.ok(!sameIncident(a,{...ranked[1],incidentTitles:["Assassination near Natanz"]}));
});

test("group a conversation across feed keys and spelling variants without changing evidence", () => {
  const one = {t, title:"Eisenkot and Sisi discuss Gaza in phone call", entities:["Gadi Eisenkot","Abdel Fattah al-Sisi"], eventKey:"one"};
  const two = {t:later, title:"Sissi congratulates Eizenkot", eventKey:"two"};
  const other = {t:later, title:"Eisenkot and Sisi meeting expected", eventKey:"three"};
  const tomorrow = {...two,t:"2026-12-15T02:00:00Z",eventKey:"four"};
  const reports = window.MenaEvents.relatedGroups([one,two,other,tomorrow]);
  assert.equal(reports.length,3);
  assert.equal(reports[0].first,one);
  assert.equal(reports[0].related[0],two);
  assert.equal(one.eventKey,"one");
  assert.equal(two.eventKey,"two");
});

test("a leader with nothing new for twelve hours gives the top to a serious story that has something new", () => {
  const { freshLead } = window.MenaEvents, now = Date.parse("2026-12-26T10:00:00Z"), ago = h => new Date(now - h * 3600e3).toISOString();
  const story = (key, hours, more = {}) => ({ key, severity: 4, size: 5, newFactAt: ago(hours), score: 10, evidence: { independentCount: 2 }, ...more });
  const keys = rows => freshLead(rows, now).map(r => r.key).join("");
  assert.equal(keys([story("a", 11), story("b", 1)]), "ab");
  assert.equal(keys([story("a", 13), story("b", 14), story("c", 2), story("d", 1, { material: { gulf: true } })]), "dabc");
  for (const weak of [{ severity: 3 }, { digestEligible: false }, { score: 7 }, { title: "Middle East latest: Saudi Arabia intercepts drones" }, { title: "Coalition says it destroyed Houthi drone heading towards Riyadh" }, { title: "Middle East war: Trump warns Iran" },
    { evidence: { independentCount: 1 } }, { evidence: { independentCount: 2, status: "claimed" } }, { evidence: { independentCount: 2, partisanOnly: true } }])
    assert.equal(keys([story("a", 13), story("b", 1, weak)]), "ab");
  for (const title of ["US fighter jet downed over Iran", "Missiles heading for Riyadh: airport evacuated", "Houthi drones intercepted, debris sets Aramco refinery alight"])
    assert.equal(keys([story("a", 13), story("b", 1, { title })]), "ba", title);
  assert.equal(keys([story("a", 13), story("b", 1, { title: "UKMTO #267 · Attack · Gulf of Oman" })]), "ab");
  assert.equal(keys([{ key: "a", severity: 4 }, story("b", 1)]), "ab", "a feed from before the field keeps its order");
});

test("an unconfirmed story gives the top to a confirmed one of nearly the same rank, and only to that", () => {
  const { freshLead } = window.MenaEvents, now = Date.parse("2026-12-26T10:00:00Z"), at = new Date(now - 3600e3).toISOString();
  const story = (key, status, more = {}) => ({ key, severity: 4, newFactAt: at, score: 10, evidence: { status, independentCount: 3, ...more.evidence }, ...more.row });
  const keys = rows => freshLead(rows, now).map(r => r.key).join("");
  for (const status of ["claimed", "attributed", "reported"]) {
    assert.equal(keys([story("a", status), story("b", "attributed"), story("c", "confirmed", { row: { score: 8 } })]), "cab", status);
    assert.equal(keys([story("a", status), story("c", "confirmed", { row: { score: 7.9 } })]), "ac", "too far below " + status);
    assert.equal(keys([story("a", status), story("b", "reported")]), "ab", "nothing confirmed to replace it");
  }
  assert.equal(keys([story("a", "confirmed"), story("b", "confirmed", { row: { material: { gulf: true } } })]), "ab");
  assert.equal(freshLead([], now).length, 0);
});

test("the attack on Ras Isa port is one incident in two headlines", () => {
  const t = "2026-12-25T20:00:00Z";
  assert.ok(sameIncident({ key: "a", theatre: "redsea", last: t, title: "Vessel was struck at Yemen's Ras Isa port, military sources say" },
    { key: "b", theatre: "redsea", last: t, title: "Houthis say Saudi attack on Yemen's Ras Isa port killed two, vessel struck off Saudi Arabia" }));
});

test("a commander's death and confirmation share a lead only with supporting identity", () => {
  const first = {...row("x", "Hezbollah's top military commander killed in Israeli air strike", "lebanon"),
    incidentTitles:["Hezbollah military commander Bilal Abu Issa killed near Beirut"]};
  const confirmed = {...row("y","Hezbollah confirms death of chief of staff in Israeli strike","lebanon"),
    incidentTitles:["Hezbollah chief of staff Bilal Abou Issa killed"]};
  assert.ok(sameIncident(first,confirmed));
  assert.ok(!sameIncident(first,{...confirmed,incidentTitles:[]}));
  const title="Hezbollah military chief Bilal Abu Issa killed in Beirut strike";
  for (const other of [title.replace("Hezbollah","Hezbollah denies"), title.replace("Bilal","Karim")]) {
    const a=row("1",title,"lebanon"), b=row("2",other,"lebanon");
    assert.ok(!sameIncident(a,b));
    assert.equal(distinctRows([a,b],2,{incidents:true}).length,2);
  }
});
