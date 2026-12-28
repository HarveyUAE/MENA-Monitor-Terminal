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
  const rows = pick([event("a", "Clashes in Basra", 1, { theatre: "iraq" }),
    event("b", "Drones hit Ruwais refinery", 2, { theatre: "gulf", material: { gulf: true, kind: "gcc-security" } })]);
  assert.equal(rows[0].id, "b");
});

test("only the theatres Today lists are kept, and only the last day", () => {
  assert.equal(pick([event("a", "Clashes in Khartoum", 1, { theatre: "sudan" }), event("b", "Drones hit Ruwais refinery", 2, { theatre: "gulf" }),
    event("c", "Explosion reported in Isfahan", 25)]).map(row => row.id).join(), "b");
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

test("a repeat cannot renew Today or crowd out a fresh story below the table limit", () => {
  const at = hours => new Date(now - hours * hour).toISOString();
  const expired = Array.from({length:32}, (_,i) => event("old"+i, "Old bulletin "+i, 1, {newFactAt:at(36+i)}));
  const rows = pick([...expired,
    event("bad", "Invalid", 1, {newFactAt:"bad"}),
    event("future","Not yet",1,{newFactAt:at(-1)}),
    event("held","Excluded",1,{digestEligible:false}),
    event("new","Aden port reopens",1,{newFactAt:at(4)})]);
  assert.equal(rows.map(r=>r.id).join(), "new");
  assert.equal(rows[0].last, at(4));
});

test("lead balance requires a close, confirmed outcome and protects urgent first reports", () => {
  const {balanceLeads} = site.MenaEvents;
  const base = event("c", "Another incident", 4, {score:10});
  const other = event("d", "Airport reopens", 1, {theatre:"lebanon",score:8.5,evidence:{status:"confirmed",independentCount:2}});
  const pickLast = (changes={},alt={}) => balanceLeads([{...base,key:"a"},{...base,key:"b"},{...base,...changes},{...other,...alt}],3,now)[2].key;
  assert.equal(pickLast(),"d");
  for(const edits of [{severity:5},{evidence:{status:"confirmed"}},{evidence:{status:"reported",official:true}},{newFactAt:other.last}])
    assert.equal(pickLast(edits),"c");
  for(const edits of [{score:8.49},{theatre:"iran"},{severity:3},{evidence:{status:"confirmed",independentCount:1}},
    {newFactAt:new Date(now-13*hour).toISOString()},{title:"Drone shot down over Beirut"}])
    assert.equal(pickLast({},edits),"c");
});

test("fallback reports use the supplied clock and respect individual exclusions", () => {
  const report = (title, hours, more={}) => ({title,url:"https://example.org/"+title,severity:5,
    theatre:"iran", t:new Date(now-hours*hour).toISOString(), ...more});
  const items = [report("Excluded",1,{digestEligible:false}),report("Future",-1),report("Old",25),report("Eligible",2)];
  assert.equal(topStories({items},site,now).rows.map(r=>r.title).join(), "Eligible");
});

test("first paint and story cards retain the dispute even with several reporters or an official source", () => {
  for (const [state, caution] of [["active", "Disputed"], ["unresolved", "Unresolved"]]) {
    const evidence = {status:"disputed", independentCount:3, official:true, contestChecked:true, contest:{state,scope:"Closure"}};
    const [row] = pick([event("x", "Iran closes Strait of Hormuz", 1, {evidence})]);
    assert.equal(row.confirmed, false);
    assert.equal(row.caution, caution);
    assert.equal(site.MenaStoryCard.evidenceShort(evidence).text, caution + " · Closure");
  }
});

test("the main developments drop a plain repeat and never a second attack", () => {
  const { MenaEvents: events } = modules(), now = new Date().toISOString();
  const main = (...rows) => events.main(rows.map(([title, relatedEvents = []], i) => ({ title, relatedEvents, eventId: "e" + i, key: "k" + i, theatre: "redsea", first: now, last: now, severity: 4 })), 10).length;
  assert.equal(main(["Saudi air defences intercept Houthi drones over Riyadh"], ["Saudi Arabia's air defences intercept Houthi drones over Riyadh"]), 1);
  assert.equal(main(["Houthi drone strike hits power station in Jeddah"], ["Houthi drone strike hits power station in Riyadh"]), 2, "two cities");
  assert.equal(main(["Seven killed in Saudi strike on Taiz, Yemen"], ["Seven killed in Saudi strike on Sanaa, Yemen"]), 2, "the same toll in two cities");
  assert.equal(main(["Houthi drone downed near Riyadh as fighting intensifies"], ["Saudi air strikes target Houthis in Taiz", ["e0"]]), 2, "linked, but two events");
  assert.equal(main(["UKMTO #300 · Attack · Gulf of Oman"], ["Tanker struck off Fujairah"]), 1, "the map counts the notices");
});
