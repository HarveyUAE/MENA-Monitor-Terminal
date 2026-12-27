import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
const WC = createRequire(import.meta.url)("../wire-clusters.js");

const STOP = new Set("the a an and or of to in on for with as at by from after over amid says said".split(" "));
const toks = s => new Set(String(s).toLowerCase().replace(/[^a-z0-9 ]/g, " ").split(/\s+/).filter(w => w.length > 3 && !STOP.has(w)));
const arr = v => (Array.isArray(v) ? v : []);
const t = h => new Date(Date.UTC(2026, 11, 17, h)).toISOString();
const row = (title, extra = {}) => ({ title, t: t(6), theatre: "hormuz", source: "Outlet", url: "https://x.test/" + encodeURIComponent(title), ...extra });
const make = (rows, feed = {}) => {
  let current = rows, snapshot = feed;
  const api = WC.create({ feed: () => snapshot, rows: () => current, toks, arr, HOUR: 36e5 });
  return { api, set: (r, f) => { current = r; if (f) snapshot = f; } };
};

test("incident cities use the collector's site, alias and ambiguity cases", () => {
  const cases = JSON.parse(readFileSync(new URL("./incident_sites.json", import.meta.url), "utf8"));
  for (const [headline, city] of cases) assert.equal(WC.incidentSite(headline), city, headline);
});

test("a generic headline cannot bridge two explicit cities in legacy or live clusters, even for one publisher", () => {
  const generic = "Sudan army drone strike kills three civilians";
  const a = generic + " in Khartoum", b = generic + " in Omdurman";
  assert.ok(WC.reportConflict(a,b) && WC.reportConflict(b,a));
  assert.ok(!WC.reportConflict(a,generic) && !WC.reportConflict(generic,b));
  for (const eventKey of ["old", undefined]) {
    for (const [first, second] of [[a,b], [b,a]]) {
      for (const titles of [[generic,first,second],[first,generic,second],[first,second,generic]]) {
        const rows = titles.map(title=>row(title, {eventKey, source:"Sudan Tribune", theatre:"sudan"}));
        const groups = make(rows,{events:[{key:"old",title:generic}]}).api.wireEvents();
        assert.equal(groups.length,2);
        assert.equal(new Set(groups.flatMap(g=>g.items)).size,rows.length);
        for (const g of groups) {
          assert.ok(!g.ranked && (!eventKey || g.splitEvent));
          assert.equal(g.items.filter(x=>x.title!==generic).length,1);
        }
      }
    }
  }
});

test("legacy rankings cannot cross cities and spelling variants keep the same ranked story", () => {
  const event = {key:"old",title:"Airstrike hits El Fasher"};
  const groupFor = city => make([row("Airstrike hits "+city,{eventKey:event.key})],{events:[event]}).api.wireEvents()[0];
  assert.equal(groupFor("Nyala").ranked,undefined);
  assert.equal(groupFor("Al-Fashir").ranked,event);
});

test("a conflicting city in any pair of story, source and summary blocks the summary", () => {
  const a = "New shelling in Khan Yunis", b = "New shelling in Rafah", generic = "New shelling reported";
  assert.equal(WC.summaryMatches(a,b),false);
  assert.equal(WC.summaryMatches(a,generic,b),false);
  assert.equal(WC.summaryMatches(generic,b,a),false);
  assert.equal(WC.summaryMatches(a,"Artillery shelling near Khan Younis.",generic),true);
  assert.equal(WC.summaryMatches(a,"The hospital received three patients."),true);
});

test("legacy published maritime groups and live fallback keep distinct incidents apart", () => {
  const headlines = [
    "Tanker hit by unidentified projectile off Iraq",
    "Tanker hit by unidentified projectile",
    "Tanker hit by unidentified projectile off UAE coast",
    "Tanker hit by unidentified projectile off Iraq's Faw",
    "Tanker hit by unidentified projectile near Jazan",
  ];
  for (const eventKey of ["old", undefined]) {
    const rows = headlines.map(title => row(title, {eventKey}));
    const groups = make(rows, {events:[{key:"old", title:headlines[0]}]}).api.wireEvents();
    assert.equal(groups.length, 3);
    assert(groups.some(group=>group.items.includes(rows[0]) && group.items.includes(rows[3])));
    assert(groups.every(group=>!group.ranked));
  }
});

test("reports carrying the same eventKey form one published story with its ranked event", () => {
  const rows = [row("Tanker hit off Djibouti", { eventKey: "e1" }), row("UKMTO confirms tanker strike", { eventKey: "e1", t: t(7) }), row("Unrelated budget talks")];
  const { api } = make(rows, { events: [{ key: "e1", title: "UKMTO confirms tanker strike", severity: 3 }] });
  const groups = api.wireEvents();
  const published = groups.find(g => g.ranked);
  assert.equal(published.items.length, 2);
  assert.equal(published.lead.title, "UKMTO confirms tanker strike", "the lead is the report whose title is the event title");
  assert.equal(groups.length, 2);
});

test("rows with no eventKey fall back to headline similarity within 48 hours", () => {
  const a = row("Iran seizes tanker near Hormuz after warning shots");
  const b = row("Tanker seized near Hormuz after warning shots, Iran says", { t: t(8) });
  const far = row("Tanker seized near Hormuz after warning shots, Iran says", { t: new Date(Date.UTC(2026, 11, 10)).toISOString() });
  const { api } = make([a, b, far]);
  const groups = api.wireEvents();
  assert.equal(groups.length, 2, "the week-old copy stays apart");
  assert.equal(groups.find(g => g.items.includes(a)).items.length, 2);
});

test("pickLead prefers a Reuters byline, then a row with a why, then weight", () => {
  const { api } = make([]);
  const plain = row("Plain", { weight: 5 }), why = row("Why", { why: "context" }), wire = row("Wire", { summary: "LONDON (Reuters) - something happened" });
  assert.equal(api.pickLead([plain, why, wire]).title, "Wire");
  assert.equal(api.pickLead([plain, why]).title, "Why");
});

test("reportingOrigin names the agency from the source or the dateline", () => {
  const { api } = make([]);
  assert.equal(api.reportingOrigin({ source: "AP News" }), "Associated Press");
  assert.equal(api.reportingOrigin({ source: "Gulf Daily", summary: "DUBAI (Reuters) - oil rose" }), "Reuters");
  assert.equal(api.reportingOrigin({ source: "Gulf Daily", summary: "No dateline" }), "");
});

test("filteredEvents keeps only matching reports and re-picks the lead", () => {
  const a = row("Alpha one", { eventKey: "e1" }), b = row("Alpha two", { eventKey: "e1" });
  const { api } = make([a, b], { events: [{ key: "e1", title: "Alpha one" }] });
  const out = api.filteredEvents([b]);
  assert.equal(out.length, 1);
  assert.equal(out[0].matchCount, 1);
  assert.equal(out[0].lead, b);
});

test("wireEvents is cached until the rows or the feed change, or invalidate() is called", () => {
  const rows = [row("One")];
  const m = make(rows);
  const first = m.api.wireEvents();
  assert.equal(m.api.wireEvents(), first);
  m.api.invalidate();
  assert.notEqual(m.api.wireEvents(), first);
  const second = m.api.wireEvents();
  m.set([row("One"), row("Two")]);
  assert.notEqual(m.api.wireEvents(), second);
});

test("sameHeadline compares an exact report, not just its location or topic", () => {
  const base = row("Hormuz: Iran’s navy seizes 3 tankers off Muscat.");
  const copies = [
    row("HORMUZ — Iran's navy seizes 3 tankers off Muscat"),
    row("Hormuz, Iran's navy seizes 3 tankers off Muscat | Reuters", {source:"Reuters (via Google News)"}),
    {title:"Hormuz – Iran’s navy seizes 3 tankers off Muscat - Gulf News", source:"Gulf News", last:t(30)},
    {title:"Hormuz: Iran's navy seizes 3 tankers off Muscat", publishedAt:t(7)},
  ];
  for (const copy of copies) {
    assert.equal(WC.sameHeadline(base, copy), true, copy.title);
    assert.equal(WC.sameHeadline(copy, base), true);
  }
  for (const change of ["3:4", "seizes:releases", "seizes:does not seize", "Muscat:Salalah", ".:?"]) {
    assert.equal(WC.sameHeadline(base, row(base.title.replace(...change.split(":")))), false);
  }
  assert.equal(WC.sameHeadline(base, {...base, t:t(31)}), false);
  assert.equal(WC.sameHeadline(base, {...base, t:""}), false);
  assert.equal(WC.sameHeadline(base, {...base, title:base.title+" - Iran"}), false);
  assert.equal(WC.sameHeadline(row("Dubai GDP growth: -1.5%"), row("Dubai GDP growth: +1.5%")), false);
  assert.equal(WC.sameHeadline(row("Dubai GDP growth: 1.5%"), row("Dubai GDP growth: 15%")), false);
  assert.equal(WC.sameHeadline(row("Breaking news"),row("Breaking news")), false);
  const rows = [base,...copies].map((item,i)=>({...item, eventKey:"k"+i}));
  assert.equal(make(rows).api.wireEvents().length, 5, "presentation copies never pool evidence across published keys");
});

test("a statement headline never carries another speaker's summary", () => {
  const head = "GCC Secretary-General Condemns Repeated Iranian Attacks on Kuwait";
  assert.equal(WC.summaryMatches(head, "The UAE on Tuesday condemned an attack on Kuwait.", "UAE condemns attack"), false);
  assert.equal(WC.summaryMatches(head, "The GCC chief condemned the attack.", "Gulf bloc condemns attack"), true);
  assert.equal(WC.summaryMatches(head, "Text from the same report.", head), true);
});

test("a generic report cannot bridge a Hormuz transit and an offshore Saudi strike", () => {
  const transit = "Tanker struck by unknown projectile while transiting Hormuz: UKMTO";
  const generic = "Tanker struck by unknown projectile";
  const saudi = "Tanker struck by unknown projectile off Saudi Arabia";
  for (const place of ["Jubail", "Al Jubayl", "Al-Jubail", "Saudi Arabia", "Iraq", "Yemen"]) {
    const coast = generic + " off " + place;
    assert.equal(WC.locationConflict(coast, transit), true, place);
    assert.equal(WC.locationConflict(transit, coast), true, place);
  }
  for (const place of ["UAE", "Oman", "Iran"]) {
    const coast = generic + " near " + place;
    assert.equal(WC.locationConflict(coast, transit), false, place);
    assert.equal(WC.locationConflict(transit, coast), false, place);
  }
  assert.equal(WC.locationConflict(generic + " in the Strait of Hormuz", saudi), true);
  assert.equal(WC.locationConflict(generic + " off Saudi Arabia", generic + " near Jubail"), false);
  for (const eventKey of ["old", undefined]) {
    for (const titles of [[transit, generic, saudi], [saudi, generic, transit], [generic, transit, saudi]]) {
      const items = titles.map(title=>row(title, {eventKey}));
      const groups = make(items,{events:[{key:"old", title:transit}]}).api.wireEvents();
      assert.equal(groups.flatMap(g=>g.items).length, items.length);
      assert(groups.every(g=>!g.ranked && !(g.items.some(x=>x.title===transit) && g.items.some(x=>x.title===saudi))));
    }
  }
});

test("a maritime card rejects incidentally related summaries and unrelated live-blog intros", () => {
  const saudi = "Tanker struck by unknown projectile off Saudi Arabia";
  const transit = "Tanker struck by unknown projectile while transiting Hormuz";
  const crew = "All crew members safe, no environmental impact reported following late Saturday incident northeast of Jubail, says UKMTO";
  assert.equal(WC.summaryMatches(saudi,crew),true);
  assert.equal(WC.summaryMatches(transit,crew),false);
  assert.equal(WC.summaryMatches(saudi,"The vessel was able to continue its voyage.",transit),false);
  assert.equal(WC.summaryMatches(transit,"The tanker was struck while in the Strait of Hormuz."),true);
  assert.equal(WC.summaryMatches(transit,"The tanker was struck while in the Strait of Hormuz, near Iran."),false);
  assert.equal(WC.summaryMatches(saudi,"Israeli strikes in Lebanon kill civilians and Hezbollah’s military chief as regional tensions escalate following a tanker attack near Saudi Arabia."),false);
  assert.equal(WC.summaryMatches(saudi,"Israeli strikes in Lebanon killed civilians. A tanker was hit off Saudi Arabia."),false);
  assert.equal(WC.summaryMatches("Flights resume","[Follow our live blog for updates] Flights resumed."),false);
});

test("an official source name does not authenticate a search redirect",()=>{
  const report = {source:"IMF",label:"official",url:"https://www.imf.org/en/press"};
  assert.ok(WC.directOfficial(report));
  for(const url of ["https://news.google.com/article","https://www.imf.org.example/press","https://www.imf.org@news.example/a"]){
    assert.ok(!WC.directOfficial({...report,url}));
  }
  assert.ok(!WC.locationConflict("Tanker struck off Saudi Arabia","Tanker bound for the Strait of Hormuz struck by projectile"));
});

test("numbered official amendments cannot inherit a roundup from a stale cluster", () => {
  const notice=row("UKMTO #267 · Attack · Gulf of Oman",{eventKey:"shared"});
  const roundup=row("Two Tankers Attacked Off Oman, UKMTO Says",{eventKey:"shared"});
  const groups=make([notice,roundup],{events:[{key:"shared",title:notice.title}]}).api.wireEvents();
  assert.equal(groups.length,2);
  assert.ok(groups.every(group=>group.splitEvent && !group.ranked));
  assert.ok(!WC.summaryMatches(notice.title,"Two tankers were attacked.",roundup.title));
});
