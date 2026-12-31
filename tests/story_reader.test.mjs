import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const SR = createRequire(import.meta.url)("../story-reader.js");

const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const h = {
  esc, shownPublisher: v => String(v || ""), safeUrl: u => (/^https:\/\//.test(u) ? u : ""),
  timeTag: r => `<time>${esc(r.publishedAt)}</time>`,
  clock: t => ({ day: t.slice(0, 10), date: t.slice(5, 10), hm: t.slice(11, 16), title: t }),
  link: (r, label) => (/^https:\/\//.test(r.url) ? `<a href="${esc(r.url)}">${label}</a>` : label),
};
const src = (n, t, extra = {}) => ({ title: "Report " + n, url: "https://e.test/" + n, publisher: "Outlet " + n, publishedAt: t, kind: "report", ...extra });

test("the timeline reads oldest to newest whatever the input order", () => {
  const model = { sources: [src(3, "2026-12-16T12:00:00Z"), src(1, "2026-12-16T08:00:00Z"), src(2, "2026-12-16T10:00:00Z")] };
  const all = SR.milestones(model);
  assert.deepEqual(all.map(e => e.title), ["Report 1", "Report 2", "Report 3"]);
  assert.equal(all[0].kind, "first");
  assert.equal(all[2].kind, "latest");
  assert.equal(all[1].milestone, false);
  assert.equal(all[0].after, 1);
});

test("collector milestones (kind, delta) mark their reports and one report is first", () => {
  const model = {
    sources: [src(1, "2026-12-16T08:00:00Z"), src(2, "2026-12-16T09:00:00Z"), src(3, "2026-12-16T10:00:00Z"), src(4, "2026-12-16T11:00:00Z")],
    event: { timeline: [{ url: "https://e.test/1", kind: "first" }, { url: "https://e.test/3", kind: "number-change", delta: "casualties 2 to 4" }, { url: "https://e.test/2", kind: "first" }] },
  };
  const all = SR.milestones(model);
  assert.equal(all.filter(e => e.kind === "first").length, 1);
  assert.equal(all[2].kind, "number-change");
  assert.equal(all[2].delta, "casualties 2 to 4");
  const html = SR.timelineHtml(model, h);
  assert.match(html, /class="rd-tl-step">Casualties 2 to 4</);
  assert.doesNotMatch(html, /data-rd-tl=/, "a short list is shown whole");
  assert.ok(html.indexOf("Report 1") < html.indexOf("Report 3") && html.indexOf("Report 3") < html.indexOf("Report 4"));
});

test("a long list opens on its key reports and offers the rest", () => {
  const sources = Array.from({length:8}, (_, i) => src(i + 1, `2026-12-16T${String(i + 8).padStart(2, "0")}:00:00Z`));
  const html = SR.timelineHtml({ sources }, h);
  assert.match(html, /data-mode="milestones"/);
  assert.match(html, /Key reports \(2\)/);
  assert.match(html, /All \(8\)/);
  assert.match(html, /6 more reports follow/);
  assert.match(html, /class="rd-activity"/);
  for (const row of sources) assert.ok(html.includes(row.url), row.url);
});

test("a long story opens on its key events, each named by what it added", () => {
  const sources = Array.from({length:9}, (_, i) => src(i + 1, `2026-12-16T${String(i + 8).padStart(2, "0")}:00:00Z`));
  const mark = (n, kind, delta) => ({ url: `https://e.test/${n}`, kind, ...(delta ? { delta } : {}) });
  const model = { sources, event: { timeline: [mark(1, "first"), mark(2, "confirmation"), mark(4, "development", "Envoys sent"),
    mark(6, "confirmation", "Denial"), mark(7, "number-change", "deaths 3 to 5"), mark(9, "update")] } };
  const all = SR.milestones(model);
  assert.deepEqual(all.filter(e => e.milestone).map(e => e.order), [0, 3, 5, 6], "a second newsroom that adds nothing and the latest report are no events");
  const html = SR.timelineHtml(model, h);
  assert.match(html, /Key events \(4\)/);
  assert.match(html, /All \(9\)/);
  for (const label of ["First report", "Envoys sent", "Denial", "Deaths 3 to 5"]) assert.ok(html.includes(`class="rd-tl-step">${label}<`), label);
  assert.match(html, /Labels are automatic and confirm nothing/);
  assert.match(html, /Second newsroom/, "still marked in the full list");
  assert.equal(all.reduce((n, e) => n + (e.after || 0), 0), 5, "every other report is counted under a step");
  assert.doesNotMatch(SR.timelineHtml({ sources }, h), /rd-tl-step|Labels are automatic/, "no steps, no labels");
});

test("the first report is the one that began this event, not an older one about something else", () => {
  const sources = Array.from({length:7}, (_, i) => src(i + 1, `2026-12-16T${String(i + 8).padStart(2, "0")}:00:00Z`));
  const all = SR.milestones({ sources, event: { timeline: [{ url: "https://e.test/1", kind: "update" }, { url: "https://e.test/3", kind: "first" }, { url: "https://e.test/5", kind: "development", delta: "Denial" }] } });
  assert.deepEqual(all.filter(e => e.milestone).map(e => [e.order, e.kind]), [[2, "first"], [4, "development"]]);
  assert.equal(SR.milestones({ sources })[0].kind, "first", "a feed without marks starts at its oldest report");
});

test("a single report is not listed again under its own headline", () => {
  assert.equal(SR.timelineHtml({ sources: [src(1, "2026-12-16T08:00:00Z")] }, h), "");
  assert.match(SR.timelineHtml({ sources: [src(1, "2026-12-16T08:00:00Z"), src(2, "2026-12-16T09:00:00Z")] }, h), />Reports<\/h3>/);
});

test("the AI line loses only the part that repeats the summary", () => {
  const said = "Iranian families will mark the anniversary of their relatives\u2019 deaths, with the regime apparently viewing their graveside gatherings as a national security threat. The Jerusalem Post says";
  assert.equal(SR.addsOnly("Restrictions on mourning could deepen political tensions in Iran; The Jerusalem Post says the regime apparently views graveside gatherings as a national security threat.", said),
    "Restrictions on mourning could deepen political tensions in Iran.");
  const caveat = "The assessment may ease concerns about escalation; it does not establish that Iran poses no threat.";
  assert.equal(SR.addsOnly(caveat, said), caveat, "a caveat that adds something stays");
  const denial = "The strike could disrupt Gulf oil exports for several weeks. Iran has not claimed responsibility for the attack.";
  assert.equal(SR.addsOnly(denial, "Iran has claimed responsibility for the attack on the terminal"), denial, "a denial is not a repeat");
  assert.equal(SR.addsOnly("The regime apparently views graveside gatherings as a national security threat.", said), "The regime apparently views graveside gatherings as a national security threat.", "one sentence is never cut to nothing");
});

test("a name on many stories does not make two of them related", () => {
  const items = Array.from({length:12}, (_, i) => ({ eventKey:"k"+i, title:"T"+i, url:"https://e.test/"+i, t:"2026-12-16T10:00:00Z" }));
  const events = items.map((row, i) => ({ key:row.eventKey, title:row.title, entities:i < 2 ? ["Donald Trump", "Port of Jazan"] : ["Donald Trump"] }));
  assert.deepEqual(SR.relatedStories({ items, events }, [items[0]], h.safeUrl).map(x => x.lead.title), ["T1"]);
});

test("hostile text is escaped in every section and unsafe links are not written", () => {
  const evil = `<img src=x onerror=alert(1)> "q"`;
  const model = {
    scope: evil, topic: "x", title: evil,
    sources: [src(1, "2026-12-16T08:00:00Z", { title: evil, publisher: evil, url: "javascript:alert(1)", label: "wire" }), src(2, "2026-12-16T09:00:00Z", { title: evil, publisher: evil, label: "state" })],
    official: [src(9, "2026-12-16T09:00:00Z", { title: evil, publisher: evil, kind: "official" })],
    event: { impact: { theatre: 'a"b', markets: [{ id: evil, why: evil }], countries: ["IQ"] }, timeline: [{ url: "https://e.test/2", kind: "official", delta: evil }] },
  };
  const names = { theatre: evil, market: id => id, set: id => id, country: id => id };
  const out = [SR.timelineHtml(model, h), SR.impactHtml(model, h, names), SR.exploreHtml(model, h, names), SR.evidenceHtml(model, h)].join("\n");
  assert.doesNotMatch(out, /<img/);
  assert.doesNotMatch(out, /href="javascript/);
  assert.match(out, /&lt;img src=x onerror=alert\(1\)&gt;/);
});

test("source types are counted from report labels", () => {
  const mix = SR.typeMix([{ label: "wire" }, { label: "wire" }, { label: "state" }, { label: "bogus" }, {}]);
  assert.deepEqual(mix.map(m => [m.type, m.count]), [["wire", 2], ["state", 1]]);
});

test("each count says what it counts and leads to the reports behind it", () => {
  const sources = [src(1, "2026-12-16T08:00:00Z"), src(2, "2026-12-16T09:00:00Z"), src(3, "2026-12-16T10:00:00Z", { publisher: "Outlet 1" })];
  const html = SR.countsHtml({ sources, evidence: { independentCount: 1 }, event: { eventId: "evt 1", publisherCoverage: { families: ["Outlet 1", "Outlet 2"] } } }, h);
  assert.match(html, /<b>3<\/b> reports/);
  assert.match(html, /<b>2<\/b> outlets/);
  assert.match(html, /<b>2<\/b> reporting families/);
  assert.match(html, /<b>1<\/b> newsroom\b/);
  assert.match(html, /href="trust\/#event-evt%201"/);
  assert.equal(SR.countsHtml({ sources: [] }, h), "");
  const mixed = SR.countsHtml({ sources, evidence: { status: "attributed", independentCount: 1, outlets: 1 } }, h);
  assert.match(mixed, /1 of the outlets reacts to it, covers another part of the story or could not be matched to this headline/);
  assert.match(mixed, /Repeating one side\u2019s account does not confirm it/);
});

test("a report that arrives only through Google News is labelled by its route", () => {
  const [route] = SR.typeMix([{ label: "aggregator", publisher: "Zawya (via Google News)" }]);
  assert.match(route.name, /Google News/);
});

test("activity uses dated reporting only and preserves quiet intervals", () => {
  const sources = [
    src(1, "2026-12-16T09:02:33Z"), src(2, "2026-12-16T09:00:23Z"), src(3, "2026-12-16T09:02:00Z"),
    src(4, null), src(5, "2026-12-16", {precision:"day"}), src(6, "2026-12-16T04:00:00Z", {kind:"official"}),
  ];
  const a = SR.activity(sources);
  assert.equal(a.minutes, 1);
  assert.deepEqual(a.bins, [1, 0, 2]);
  assert.equal(a.start, Date.parse("2026-12-16T09:00:00Z"));
  assert.match(SR.activityHtml({sources},h), /role="img" aria-label="Reports per 1 min/);
  assert.equal(SR.activityHtml({sources:sources.slice(1)},h), "");
  assert.equal(SR.activity([sources[0],sources[0],sources[0]]), null);
});

test("milestones retain date when an intermediate report starts the day", () => {
  const sources = [src(1,"2026-12-15T20:00:00Z"), ...[8,9,10,11].map((n,i)=>src(i+2,`2026-12-16T${String(n).padStart(2,"0")}:00:00Z`)), src(6,"2026-12-16T12:00:00Z")];
  assert.match(SR.timelineHtml({sources},h).split('data-kind="latest"')[1], /class="rd-d">12-16/);
});

test("AI notes must match exact report versions and be recent", () => {
  const ref = {source:"Outlet", title:"Title", url:"https://e.test/1", t:"2026-12-16T12:00:00Z", sourceVersion:"v1"};
  const row = {...ref, eventKey:"event"};
  const note = {kind:"ai", why:"The shipping route could change.",
    at:new Date(Date.now()-36e5).toISOString(), inputRevision:"f".repeat(64), refs:[ref]};
  const event = {key:"event", last:ref.t, note};
  const check = (e, r=row) => SR.supportedNote(e, [r], h.safeUrl);
  assert.equal(check(event), note);
  assert.equal(check(event, {...row,sourceVersion:"v2"}), null);
  assert.equal(check(event, {...row,eventKey:"other"}), null);
  const later = {...event,last:"2026-12-16T13:00:00Z"};
  assert.equal(check(later), note);   // another outlet's report does not take it down
  assert.equal(check({...event,note:{...note,at:new Date(Date.now()-13*36e5).toISOString()}}), null);
  assert.equal(check({...event,note:{...note,inputRevision:null}}), null);
  assert.equal(check({...event,note:{...note,refs:undefined}}), null);
  assert.equal(check({...event,note:{...note,refs:[{...ref,url:"javascript:alert(1)"}]}}), null);
});

test("explicit topic links and shared entity tags connect separate stories only with a present lead", () => {
  const events = [
    {key:"a",title:"A",entities:["Hormuz"],relatedEvents:["c"]},
    {key:"b",title:"B",entities:["Hormuz"]}, {key:"c",title:"C"}, {key:"d",title:"D",entities:["Hormuz"]},
  ];
  const items = events.slice(0,3).map(e=>({eventKey:e.key,title:e.title,url:"https://e.test/"+e.key}));
  const feed = {events,items};
  const matches = SR.relatedStories(feed,[items[0]],h.safeUrl);
  assert.deepEqual(matches.map(x=>[x.lead.title,x.shared,x.topic]), [["C",[],true],["B",["Hormuz"],false]]);
  assert.deepEqual(SR.relatedStories({...feed,curatedOnly:true},[items[0]],h.safeUrl), []);
});

test("incident comparisons stay separate from related topics and never traverse another possible link", () => {
  const items = ["a","b","b","c","d","e"].map((eventKey,i)=>({
    eventKey, title:"Story "+i, url:"https://e.test/"+i, source:"Outlet "+i, t:`2026-12-16T1${i}:00:00Z`
  }));
  const events = [{key:"a",title:"Story 0",relatedEvents:["b","d"]}, {key:"b",title:"Story 1"},{key:"d",title:"Story 4"}];
  const feed = {items,events,incidentLinks:[
    {kind:"possible",keys:["a","c"],reason:"Shared route",ai:true},
    {kind:"possible",keys:["c","e"],reason:"Same vessel"},
    {kind:"matched",keys:["b","a"],reason:"Same notice ID",ai:false}
  ]};
  const sources = [items[0]];
  const matches = SR.incidentStories(feed,sources,h.safeUrl);
  assert.deepEqual(matches.map(x=>[x.lead.title,x.kind,x.ai]), [["Story 1","matched",false],["Story 3","possible",true]]);
  assert.equal(SR.incidentStories(feed,[items[3]],h.safeUrl).length,2,"unranked links work in both directions");
  const omitted = new Set(matches.map(x=>x.lead.eventKey));
  assert.deepEqual(SR.relatedStories(feed,sources,h.safeUrl,omitted).map(x=>x.lead.title),["Story 4"]);
  assert.equal(sources.length,1);
  assert.deepEqual(SR.incidentStories({...feed,curatedOnly:true},sources,h.safeUrl),[]);
  assert.deepEqual(SR.incidentStories({...feed,coverage:{servedStale:true}},sources,h.safeUrl),[]);
  const unsafe = [{...items[1],url:"javascript:alert(1)"}, {...items[2],t:"unknown"}];
  assert.deepEqual(SR.incidentStories({...feed,items:[...sources,...unsafe]},sources,h.safeUrl),[]);
  assert.deepEqual(SR.incidentStories(feed,sources,h.safeUrl,x=>x!==items[1]).map(x=>x.lead),[items[3]],
    "a withheld lead cannot be replaced by another headline from the same story");
  assert.deepEqual(SR.incidentStories(feed,[items[0],items[1],items[3],items[5]],h.safeUrl),[]);
});

test("the status line gives severity, reach, evidence and report count once each", () => {
  const model = {
    scope: "Hormuz",
    event: { severity: 4, exposure: "gulf-direct", phase: "developing" },
    evidence: { status: "confirmed", independentCount: 2, label: "Corroborated by 2 newsrooms" },
    sources: [
      src(1, "2026-12-16T08:00:00Z", { publisher: "Reuters", label: "wire" }),
      src(2, "2026-12-16T10:00:00Z", { publisher: "Gulf News", label: "regional" }),
    ],
  };
  const html = SR.scorecardHtml(model, h);
  assert.match(html, /class="rd-scorecard"/);
  assert.match(html, />Serious</);
  assert.match(html, /Gulf direct/);
  assert.equal(html.match(/2 newsrooms/g).length, 1);
  assert.match(html, /2 reports in 2h/);
  assert.match(SR.scorecardHtml({...model, evidence:{status:"claimed",label:"<b>x"}}, h), /Serious if confirmed.*&lt;b&gt;x/s);
  assert.match(SR.scorecardHtml({...model, evidence:{status:"attributed",speaker:"UKMTO",ukmto:true,label:"Attributed to UKMTO"}}, h), />Serious</, "the maritime office is no side in the war");
  assert.match(html, /data-rd-jump="rdTlH"/);
});

test("regionalHtml renders separate original-language links and drops unsafe URLs", () => {
  const html = SR.regionalHtml({
    regionalLinks: [
      { lang: "ar", title: "ارتفاع أسعار النفط", url: "https://www.aljazeera.net/news/1", source: "Al Jazeera", place: "Hormuz", t: "2026-12-16T10:00:00Z" },
      { lang: "fr", title: "Bad link", url: "javascript:alert(1)", source: "Le Monde" },
    ],
  }, h);
  assert.match(html, /class="rd-regional"/);
  assert.match(html, /Separate from English corroboration/);
  assert.match(html, /lang="ar" dir="auto"/);
  assert.doesNotMatch(html, /javascript:/);
});


test("an isolated report retains a count without inheriting the old event assessment", () => {
  const status = kind => SR.scorecardHtml({sources:[{kind}], evidence:null}, h);
  assert.match(status("wire"), />1 report</);
  assert.match(status("official"), />1 official source</);
  assert.equal(SR.scorecardHtml({sources:[]}, h), "");
});

test("the reader links the counted family and distinguishes shared, secondary and related coverage", () => {
  const t = "2026-12-27T14:00:00Z";
  const sources = [src(1,t,{evidenceRole:"counted",evidenceFamily:"Reuters"}),
    src(2,t,{evidenceRole:"shared"}), src(3,t,{evidenceRole:"secondary"}),
    src(4,t,{evidenceRole:"related"}),src(5,t,{evidenceRole:"reacts",publisher:"<Other>"})];
  const html=SR.countsHtml({sources,event:{publisherCoverage:{families:["Reuters","Other"]}},
     evidence:{provenance:true,independentCount:1,status:"attributed"}},h);
  assert.match(html,/publisher families across the story/);
  assert.match(html,/1<\/b> independent newsroom/);
  assert.match(html,/href="https:\/\/e.test\/1">Reuters via Outlet 1/);
  assert.match(html,/Same family or repeated text/);
  assert.match(html,/Cites other coverage/);
  assert.match(html,/Different detail or event/);
  assert.match(html,/Reaction/);
  assert.doesNotMatch(html,/<Other>/);
  assert.equal((html.match(/href="https:\/\/e.test/g)||[]).length,5);
});

function edition() {
  const lead = {sourceId:"a", eventId:"a1", eventKey:"a", sourceVersion:"v1", evidenceRevision:"r1",
    title:"Airstrike at <site>", source:"Report & Co.", t:"2026-12-24T20:00:00Z", url:"https://a.test/a"};
  const challenge = {sourceId:"b", eventId:"b1", eventKey:"b", sourceVersion:"v2", evidenceRevision:"r2",
    title:"No evidence of airstrike", source:"Other outlet", t:"2026-12-25T09:00:00Z", url:"https://b.test/b"};
  const event = {key:"a", eventId:"a1", evidenceRevision:"r1", evidenceSources:[["a","v1"]],
    evidence:{status:"disputed", contest:{scope:"Cause of explosion", state:"active", claim:"a", challenge:"b", claimVersion:"v1", challengeVersion:"v2"}}};
  return {lead, challenge, event, feed:{items:[lead, challenge], events:[event]}};
}
const resolve = (feed, event, lead) => SR.currentAssessment(feed,event,lead,{
  ...h, retainNews:row=>row.held ? [] : [row], directOfficial:createRequire(import.meta.url)("../wire-clusters.js").directOfficial
});

test("disputes show scoped, credited, timed accounts across story keys without changing either count", () => {
  const {feed,event,lead,challenge} = edition();
  const html = SR.assessmentHtml(resolve(feed,event,lead), h);
  assert.match(html, /Cause of explosion · Disputed/);
  assert.match(html, /Claim<.*Airstrike at &lt;site&gt;/);
  assert.match(html, /Challenge<.*No evidence of airstrike/);
  assert.match(html, /Report &amp; Co\./);
  for (const row of [lead,challenge]) {
    assert.ok(html.includes(row.url));
    assert.ok(html.includes(row.t));
  }
  assert.deepEqual(event.evidenceSources, [["a","v1"]]);
  event.evidence.contest = {scope:"Cause of explosion", state:"unresolved"};
  const unresolved = SR.assessmentHtml(resolve(feed,event,lead), h);
  assert.match(unresolved, /earlier report challenged/);
  assert.doesNotMatch(unresolved, /href|No evidence of airstrike/);
});

test("no partial pair, unsafe URL, held report, different lead or mismatched edition can supply a dispute", () => {
  const {feed,event,lead,challenge} = edition();
  for (const patch of [{items:[lead]}, {items:[lead,challenge,challenge]}, {curatedOnly:true},
    {coverage:{servedStale:true}}, {events:[{...event}]}]) assert.equal(resolve({...feed,...patch},event,lead),null);
  for (const patch of [{url:"javascript:x"}, {held:true}, {t:"?"}, {url:lead.url}, {sourceId:"c"},
      {sourceVersion:"v3",title:"Iraq confirms the airstrike"}])
    assert.equal(resolve({...feed,items:[lead,{...challenge,...patch}]},event,lead),null);
  for (const patch of [{sourceVersion:"old"}, {eventId:"wrong"}, {evidenceRevision:"old"}, {title:"changed"}])
    assert.equal(resolve(feed,event,{...lead,...patch}),null);
});

test("official correction requires the actual numbered notice and its own current correction milestone", () => {
  const {feed,event,lead} = edition();
  Object.assign(lead,{source:"UKMTO", label:"official", url:"https://www.ukmto.org/recent-incidents?incident=abc",
    title:"UKMTO #267 · Attack · Gulf of Oman", summary:"UPDATE 001: The tanker was not struck. The impact was sustained by a tug."});
  event.evidence = {amendment:{sourceId:"a", label:"UKMTO update 001"}};
  event.timeline = [{kind:"correction", delta:"UKMTO update 001", url:lead.url}];
  const html = SR.assessmentHtml(resolve(feed,event,lead),h);
  assert.match(html,/Official correction · UKMTO update 001/);
  assert.match(html,/The tanker was not struck. The impact was sustained by a tug./);
  assert.ok(html.includes(lead.url) && html.includes(lead.t));
  lead.summary = "UPDATE 002: A later amendment.";
  assert.equal(resolve(feed,event,lead),null);
  lead.summary = "UPDATE 001: The tanker was not struck.";
  event.timeline[0].kind = "development";
  assert.equal(resolve(feed,event,lead),null);
  event.timeline[0].kind = "correction";
  lead.url = event.timeline[0].url = "https://www.ukmto.org.example.com/fake";
  assert.equal(resolve(feed,event,lead),null);
});
