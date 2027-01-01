// The small file behind the first headlines must hold what the page would choose from the full wire.
import test from "node:test";
import assert from "node:assert/strict";
import { modules, topStories } from "../scripts/top_stories.mjs";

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

test("a ship attack that only UKMTO has reported is listed in plain words", () => {
  const rows = pick([event("n", "UKMTO #300 · Attack · Southern Red Sea", 1, { theatre: "redsea", evidence: { status: "confirmed", official: true },
    summary: { text: "UKMTO has received a report of an incident in the Jizan refinery, Saudi Arabia. A verified source reports a tanker has been struck." } })]);
  assert.equal(rows[0].title, "Attack on a ship reported at the Jizan refinery, Saudi Arabia");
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

test("words that several newsrooms report qualify at severity 2, and other stories there do not", () => {
  const rows = pick([event("talk","Trump weighs new strikes on Iran",1,{severity:2,prominent:true}), event("minor","Minister visits Muscat",1,{severity:2})]);
  assert.equal(rows.map(r=>r.id).join(), "talk");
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
  assert.equal(main(["Iran accuses Israel of assassinating scientist"], ["Iranian scientist was assassinated by Israel, Tasnim news agency reports"]), 1, "one killing");
  assert.equal(main(["Iran accuses Israel of assassinating scientist"], ["Iranian general was assassinated by Israel, Tasnim news agency reports"]), 2, "two victims");
  assert.equal(main(["Iran accuses Israel of assassinating scientist"], ["Second Iranian scientist assassinated in Isfahan"]), 2, "a second killing");
  assert.equal(main(["Houthis say they attacked four sites across Saudi Arabia"], ["'Siege for a siege': Houthis claim four attacks on Saudi infrastructure, vow to continue strikes"]), 1, "one claim");
  assert.equal(main(["Houthis say they attacked four sites across Saudi Arabia"], ["Houthis claim two attacks on Saudi ports"]), 2, "two claims");
  assert.equal(main(["Houthis claim three attacks on tankers in Red Sea"], ["Houthis say three strikes hit Sanaa airport"]), 2, "attacks by them and on them");
  assert.equal(main(["Houthis claim three attacks on Saudi ports"], ["Houthis say three Saudi strikes hit Sanaa airport"]), 2, "attacks by them and on them");
  assert.equal(main(["Vehicle Carrier Ablaze After Attack Off UAE Coast"], ["Projectile hits vehicle carrier in Gulf of Oman, UKMTO says"]), 1, "one car carrier");
  assert.equal(main(["Tanker ablaze after attack off UAE coast"], ["Projectile hits tanker in Gulf of Oman, UKMTO says"]), 2, "tankers are many");
  assert.equal(main(["US-Iran war: What UAE residents need to know today (Dec. 30, 2026) as tanker attacks spread"], ["Houthi drone downed near Riyadh as fighting intensifies"]), 1, "a guide is no development");
  assert.equal(main(["Houthi drone strike hits power station in Jeddah"], ["Houthi drone strike hits power station in Riyadh"]), 2, "two cities");
  assert.equal(main(["Seven killed in Saudi strike on Taiz, Yemen"], ["Seven killed in Saudi strike on Sanaa, Yemen"]), 2, "the same toll in two cities");
  assert.equal(main(["Houthi drone downed near Riyadh as fighting intensifies"], ["Saudi air strikes target Houthis in Taiz", ["e0"]]), 2, "linked, but two events");
  assert.equal(main(["UKMTO #300 · Attack · Gulf of Oman"], ["Tanker struck off Fujairah", ["e0"]]), 1, "the map counts the notices once a newspaper reports the attack");
  assert.equal(main(["UKMTO #300 · Attack · Southern Red Sea"], ["Houthi drone downed near Riyadh as fighting intensifies"]), 2, "an attack nobody has reported yet is listed");
  assert.equal(main(["UKMTO #300 · Attack · Southern Red Sea"], ["UKMTO #299 · Attack · Strait of Hormuz"], ["UKMTO #301 · Advisory · Red Sea"]), 1, "only the newest");
  assert.equal(main(["UKMTO #300 · Attack · Southern Red Sea"], ["Tanker struck by projectile in Red Sea near Jizan refinery"]), 1, "a newspaper has it");
  assert.equal(main(["UKMTO #300 · Attack · Southern Red Sea"], ["Two crew die as tanker hit off Djibouti sinks"]), 2, "another ship, somewhere else");
  // What is listed beside a notice from two hours ago in the Strait of Hormuz.
  const hour0 = h => new Date(Date.now() - h * 36e5).toISOString();
  const cars = (first, other) => events.main([["Vehicle Carrier Ablaze After Attack Off UAE Coast", first, 1], ["Projectile hits vehicle carrier in Gulf of Oman, UKMTO says", other, 8]]
    .map(([title, began, last], i) => ({ title, theatre: "hormuz", eventId: "c" + i, key: "c" + i, first: hour0(began), last: hour0(last), severity: 4 })), 10).length;
  assert.equal(cars(9, 12), 1, "one attack, though one story was updated for hours");
  assert.equal(cars(9, 15), 2, "two attacks, six hours apart");
  const beside = (title, first, extra = {}, notice = 2) => events.main([{ title, theatre: "hormuz", eventId: "p", key: "p", first: new Date(Date.now() - first * hour).toISOString(), last: new Date().toISOString(), severity: 4, ...extra },
    { title: "UKMTO #300 · Attack · Strait of Hormuz", theatre: "hormuz", eventId: "n", key: "n", first: new Date(Date.now() - notice * hour).toISOString(), last: new Date(Date.now() - notice * hour).toISOString(), severity: 4 }], 10).length;
  assert.equal(beside("Tanker struck by projectile in Strait of Hormuz", 1), 1, "a newspaper has it");
  assert.equal(beside("Tanker struck by projectile in Strait of Hormuz", 2.5), 1, "a newspaper had it just before the notice");
  assert.equal(beside("Qatari gas carrier struck in Strait of Hormuz", 20), 2, "an older attack, published again");
  assert.equal(beside("Qatari gas carrier struck in Strait of Hormuz", 20, { relatedEvents: ["n"] }), 2, "linked, but older");
  for (const market of ["Oil prices dip despite Gulf tanker attacks", "Oil Edges Lower With Hormuz Flows and Tanker Attacks in Focus", "Oil Steadies With US-Iran Deadlock and Attacks on Ships in Focus", "Brent climbs as tankers hit in Hormuz"]) assert.equal(beside(market, 1), 2, market);
  assert.equal(beside("Oil tanker struck in Strait of Hormuz", 1), 1, "an oil tanker is a ship");
  for (const large of ["Hormuz tanker attacks threaten Gulf marine life", "Iran steps up attacks on tankers around Strait of Hormuz to squeeze oil trade", "Ships avoid Hormuz after US strikes on Iran"]) assert.equal(beside(large, 1), 2, large);
  assert.equal(beside("US strikes IRGC vessels in Strait of Hormuz", 1), 2, "the other side's boats");
  // A story that ranks below the last line listed does not keep the notice out.
  const far = (title, i) => ({ title, theatre: "redsea", eventId: "f" + i, key: "f" + i, first: new Date(Date.now() - hour).toISOString(), last: new Date().toISOString(), severity: 4 });
  const short = events.main([far("Seven killed in Saudi strike on Taiz", 1), far("Fuel queues grow across Aden", 2), far("UKMTO #300 · Attack · Strait of Hormuz", 3), far("Tanker struck by projectile in Strait of Hormuz", 4)].map(row => /Hormuz/.test(row.title) ? { ...row, theatre: "hormuz" } : row), 2);
  assert.equal(short.map(row => row.eventId).join(), "f1,f3", "ranked below the last line, it takes that line");
  assert.ok(events.main([far("Seven killed in Saudi strike on Taiz", 1), far("UKMTO #300 · Attack · Strait of Hormuz", 3), far("Fuel queues grow across Aden", 2), far("Tanker struck by projectile in Strait of Hormuz", 4)].map(row => /Hormuz/.test(row.title) ? { ...row, theatre: "hormuz" } : row), 2).some(row => row.eventId === "f3"), "the notice takes its line");
  assert.equal(beside("US strikes sink Iranian navy vessels near Strait of Hormuz", 1), 2, "warships");
  const open = (title, relatedEvents = []) => main(["UKMTO #301 · Attack · Southern Arabian Gulf"], [title, relatedEvents]);
  assert.equal(open("Another vessel hits mine in Gulf, near Hormuz"), 2, "a notice that names only a sea needs a link to be told");
  assert.equal(open("Another vessel hits mine in Gulf, near Hormuz", ["e0"]), 1);
  assert.equal(beside("US aircraft carrier hits Iranian missile sites near Hormuz", 1), 2, "not a merchant ship");
  assert.equal(beside("Oil prices dip despite Gulf tanker attacks", 1, {}, 7), 1, "after six hours the map alone counts it");
});
