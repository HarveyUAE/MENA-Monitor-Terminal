import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const S = createRequire(import.meta.url)("./storylines.js");

const now = Date.parse("2026-12-11T06:00:00Z");
const iso = (h) => new Date(now - h * 3600e3).toISOString();
const ev = (title, theatre, severity, extra = {}) => ({ lead: { title, theatre, t: iso(1) }, items: [{ title, theatre, t: iso(1), severity, label: extra.label || "national" }], ranked: extra.ranked });

test("a Houthi strike on Riyadh is a Gulf story, other Houthi news stays with the Red Sea", () => {
  assert.equal(S.assign(ev("Houthi drones hit landmark tower in Riyadh", "redsea", 4)).id, "gulf-security");
  assert.equal(S.assign(ev("Houthis vow retaliation after coalition strikes in Sanaa", "redsea", 3)).id, "red-sea");
});

test("events with no theatre and no keyword land in Unassigned, shown last", () => {
  const groups = S.group([ev("Vatican hosts interfaith summit", "", 2), ev("Tanker struck off Fujairah", "hormuz", 4)]);
  assert.equal(groups.at(-1).storyline.id, "unassigned");
  assert.equal(groups[0].storyline.id, "gulf-security");
});

test("signal keeps severity 3 and up, severity 2 only with two outlets, and relay-only events need 3", () => {
  const two = ev("Iran parliament debates budget", "iran", 2);
  two.items[0].source = "First outlet";
  two.items.push({ ...two.items[0], source: "Second outlet" });
  const kept = S.signal([
    ev("Minor opinion piece", "iran", 1),
    ev("Single-outlet routine story", "iran", 2),
    two,
    ev("Relay only, routine", "iran", 2, { label: "aggregator" }),
    ev("Relay only, serious", "iran", 3, { label: "aggregator" })
  ]).map((e) => e.lead.title);
  assert.deepEqual(kept, ["Iran parliament debates budget", "Relay only, serious"]);
});

test("storylines keep the config order with the Gulf first", () => {
  const ids = S.group([ev("Israeli strike in Gaza", "levant", 4), ev("Tanker struck off Fujairah", "hormuz", 3)]).map((g) => g.storyline.id);
  assert.deepEqual(ids, ["gulf-security", "israel-gaza"]);
});

test("near-identical headlines in one storyline fold into the more severe event", () => {
  const groups = S.group([
    ev("Saudi air defences destroy two drones launched at Riyadh", "gulf", 3),
    ev("Saudi air defences destroy drones launched at Riyadh and south", "gulf", 4)
  ]);
  assert.equal(groups[0].events.length, 1);
  assert.equal(S.severity(groups[0].events[0]), 4);
  assert.equal(groups[0].events[0].items.length, 2);
});

test("the ranked event's severity wins over item scores", () => {
  assert.equal(S.severity(ev("x", "iran", 2, { ranked: { severity: 4 } })), 4);
});

test("a story without a ranked event shows the severity that the readers settled, not its reports'", () => {
  const story = ev("Iranian media airs AI-generated video", "iran", 5);
  assert.equal(S.severity(story), 5);
  story.items[0].storySeverity = 2;
  assert.equal(S.severity(story), 2);
});

test("each event says why it belongs, and off-topic news from a storyline's area is not forced in", () => {
  const war = S.explain(ev("Israeli strikes hit Iranian air defences near Isfahan", "iran", 4));
  assert.equal(war.storyline.id, "iran-war");
  assert.equal(war.reason, "Reported from this area and mentions Israeli");
  const gas = S.explain(ev("Carbon monoxide poisoning kills 98 in Iran as cold snap grips country", "iran", 3));
  assert.equal(gas.storyline.id, "other-news");
  assert.match(gas.reason, /not about it/);
  const named = S.explain(ev("Tanker struck off Fujairah", "hormuz", 4));
  assert.equal(named.reason, "Names Fujairah and a security development");
  const groups = S.group([ev("Carbon monoxide poisoning kills 98 in Iran", "iran", 3), ev("Vatican hosts summit", "", 2), ev("Tanker hit in Hormuz", "hormuz", 4)]);
  assert.deepEqual(groups.map((g) => g.storyline.id), ["hormuz", "other-news", "unassigned"]);
  assert.ok(groups[0].events[0].storylineReason);
});

test("Gulf geography alone does not assign attacks", () => {
  assert.notEqual(S.assign(ev("Dubai airport reports record passenger traffic", "gulf", 3)).id, "gulf-security");
  assert.equal(S.assign(ev("Doha hosts talks on Gaza ceasefire", "levant", 3)).id, "israel-gaza");
  assert.notEqual(S.assign(ev("Gulf sovereign funds increase investment", "gulf", 3)).id, "gulf-security");
  assert.notEqual(S.assign(ev("Somali military helicopter crash kills 13", "nile", 3)).id, "gulf-security");
});

test("Signal honours backend independence and excludes rolling teasers",()=>{
  const copy=ev("Two newspaper copies", "gulf", 2, {ranked:{evidence:{independentCount:1}}});
  copy.items.push({...copy.items[0],source:"Second outlet"});
  const live=ev("Live updates", "gulf", 4, {ranked:{digestEligible:false}});
  assert.equal(S.signal([live,copy]).length,0);
});

test("Signal keeps a serious unverified tanker warning but cannot promote reprints at level two", () => {
  const warning = ev("Oil tanker catches fire after hitting mine in Strait of Hormuz: Iran", "hormuz", 4,
    {label:"state",ranked:{severity:4,digestEligible:true,evidence:{partisanOnly:true,independentCount:0}}});
  const copies = ev("Tanker update", "hormuz", 2);
  copies.items = ["A","B"].map(source=>({...copies.items[0],source,reportingOrigin:"Reuters"}));
  assert.deepEqual(S.signal([warning,copies]),[warning]);
});

test("Signal surfaces diplomatic and macro decisions without changing severity", () => {
  const item = text => ev(text, "gulf", 1, {ranked:{digestEligible:true,severity:1,evidence:{independentCount:1}}});
  const good = ["Sudan recalls its ambassador from Ethiopia", "UK withdraws diplomats from Iran", "UAE Central Bank cuts 2027 growth forecast"].map(item);
  const bad = ["UK denies withdrawing diplomats from Iran", "IMF praises lower inflation", "Central bank likely to cut rates", "US must lift sanctions", "UK embassy shuts for holidays"].map(item);
  assert.deepEqual(S.signal([...good, ...bad],now), good);
  assert.ok(good.every(c=>S.severity(c)===1));
  assert.equal(S.signal(good,now+24*36e5).length,0);
  good[0].ranked.evidence.partisanOnly=true;
  good[1].ranked.digestEligible=false;
  good[2].ranked.evidence.status="disputed";
  assert.equal(S.signal(good,now).length,0);
});

test("News lead diversity preserves sources and distinguishes denials", () => {
  const a=ev("Tanker hit at Jizan refinery","hormuz",4);
  const b=ev("Tanker struck at Jazan refinery","hormuz",3);
  assert.ok(S.leadTopic(a));
  assert.equal(S.leadTopic(a),S.leadTopic(b));
  const denial=ev("Operator denies tanker hit at Jizan refinery","hormuz",3);
  assert.equal(S.group([a,denial]).flatMap(g=>g.events).length,2);
  assert.equal(S.leadTopic(ev("Oil prices jump after attacks","gulf",2)), "oil-prices");
  assert.equal(S.leadTopic(ev("Oil refinery catches fire","gulf",4)), "");
});

test("Different ranked events never pool their reporting through headline overlap", () => {
  for (const titles of [["UAE Central Bank cuts growth forecast to 9.4%", "UAE Central Bank raises growth forecast to 10.4%"],
                        ["UK withdraws diplomats from Iran", "France withdraws diplomats from Iran"]]) {
    const rows=titles.map((title,i)=>ev(title,"gulf",3,{ranked:{key:String(i),severity:3}}));
    const all=S.group(rows).flatMap(g=>g.events);
    assert.equal(all.length,2);
    assert.ok(all.every(c=>c.items.length===1));
  }
});

test("only recent, eligible, independently covered major events earn a bounded placement lift", () => {
  const evidence = {status:"confirmed", provenance:true, contestChecked:true, partisanOnly:false, independentCount:12};
  const score = (overrides = {}, changes = {}, label = "national") => S.placement(ev("Major regional development", "iran", 3,
    {label, ranked:{digestEligible:true, severity:3, newFactAt:iso(1), evidence:{...evidence,...changes}, ...overrides}}), now, 5);
  assert.ok(score() > 5 && score() < score({newFactAt:iso(0)}));
  assert.equal(score({newFactAt:iso(0)},{independentCount:200}),7.5);
  for (const r of [{digestEligible:false},{severity:2},{newFactAt:iso(-1)},{newFactAt:iso(3)},{newFactAt:null}])
    assert.equal(score(r),5);
  for (const e of [{independentCount:5},{independentCount:"20"},{status:"contested"},{partisanOnly:true},{provenance:false},{contestChecked:false}])
    assert.equal(score({}, e),5);
  assert.equal(score({}, {}, "aggregator"),5);
});

test("original language shortcuts use only current and usable reports", () => {
  const { recentOriginals } = createRequire(import.meta.url)("./news-coverage.js");
  const item = {lang:"ar",source:"Outlet",t:iso(1),place:"Egypt",title:"خبر",url:"https://example.org"};
  const regional = {health:[],items:[item,...[{t:iso(-1)},{t:iso(25)},{lang:"xx"},{title:""},{url:"bad"}].map(x=>({...item,...x}))]};
  const select = feed => recentOriginals({regional,...feed}, url => url === item.url, now);
  assert.deepEqual(select({}),[item]);
  for (const feed of [{curatedOnly:true},{coverage:{servedStale:true}},{regional:null}]) assert.deepEqual(select(feed),[]);
});

test("coverage shortcuts select the requested language and open the unfiltered humanitarian Wire", () => {
  const require = createRequire(import.meta.url);
  const NS = require("./news-state.js"), coverage = require("./news-coverage.js");
  const before = global.window;
  global.window = {MenaNewsState:NS};
  try {
    const nodes = {}, $ = id => nodes[id] ??= {addEventListener(){},querySelectorAll(){return []}};
    const t = new Date(Date.now() - 60000).toISOString();
    const items = ["ar","tr"].map(lang => ({lang, t, source:"Publisher", place:"Region", title:"Headline", url:"https://example.org/" + lang}));
    const feed = {regional:{items,health:[]}};
    const view = coverage.create({$,getFeed:()=>feed,esc:String,topicOf:x=>x,safeUrl:x=>x,bindDeskDialog(){},showDeskDialog(){}});
    const news = [{tag:"Humanitarian",t}];
    assert.match(view.shortcuts(news), /#wires\/wire\?topic=Humanitarian&triage=all/);
    for (const item of items) {
      view.openOriginals({dataset:{openOriginals:item.lang}});
      assert.equal($("coverageLanguage").value,item.lang);
      assert.ok($("coverageBody").innerHTML.includes(item.url));
      assert.equal($("coverageBody").innerHTML.split('class="original-title"').length,2);
    }
    feed.curatedOnly = true;
    assert.equal(view.shortcuts(news),"");
  } finally {
    if (before === undefined) delete global.window;
    else global.window = before;
  }
});
