import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import test from "node:test";
import {runInNewContext} from "node:vm";

const window = {};
runInNewContext(readFileSync(new URL("../news-evidence.js",import.meta.url),"utf8"),{window,URL});
const evidence=window.MenaNewsEvidence;
const hash=n=>n.toString(16).padStart(64,"0");

function row(n,revision,version) {
  const sourceId=hash(n),sourceVersion=hash(version);
  return {sourceId,sourceVersion,evidenceRevision:hash(revision),eventId:"fixed-event",eventKey:"event",
    t:"2026-12-12T07:00:00Z",source:"Publisher "+n,url:"https://example.test/"+n,
    approvedUpdate:{version:2,kind:"publisher-excerpt",claimId:hash(n*10),text:"A cited development.",sourceId,sourceVersion}};
}

function event(revision,rows) {
  return {eventId:"fixed-event",key:"event",evidenceRevision:hash(revision),
    evidenceSources:rows.map(r=>[r.sourceId,r.sourceVersion])};
}

test("mixed event snapshots fail closed in either arrival order",()=>{
  const stale=row(1,3,4), corrected=row(1,5,6);
  assert.equal(evidence.eventUpdates([stale],event(5,[corrected])).length,0);
  assert.equal(evidence.eventUpdates([corrected],event(3,[stale])).length,0);
  assert.equal(evidence.eventUpdates([corrected],event(5,[corrected]))[0].url,corrected.url);
});

test("wrong source versions and unrelated events are ignored",()=>{
  const lead=row(1,1,1);
  const valid=row(2,1,2);
  const mixed={...row(3,1,3),eventId:"another-event"};
  lead.approvedUpdate.sourceVersion=hash(9);
  const result=evidence.eventUpdates([lead,mixed,valid],event(1,[lead,mixed,valid]));
  assert.equal(result.length,1);
  assert.equal(result[0].url,valid.url);
});

test("adding a syndication leaves one reporting origin",()=>{
  const first={...row(1,1,1),reportingOrigin:"Wire"};
  const second={...row(2,1,2),reportingOrigin:"Wire"};
  assert.equal(evidence.eventUpdates([first,second],event(1,[first,second])).length,1);
});

test("legacy drafts and malformed approvals have no display record",()=>{
  assert.equal(evidence.update({sourceId:hash(1),sourceVersion:hash(1),approvedUpdate:{version:1,text:"old"}}),null);
  assert.equal(evidence.update({summary:"Mismatched metadata."}),null);
});

test("reviewed updates prefer direct citations over the wire anchor",()=>{
  const wire=row(1,1,1);
  const reviewed=row(2,1,2);
  reviewed.approvedUpdate.kind="reviewed-claim";
  reviewed.approvedUpdate.citations=[{url:"https://example.gov/votes/14",publisher:"Clerk",title:"Roll call"}];
  assert.equal(evidence.eventUpdates([wire,reviewed],event(1,[wire,reviewed]))[0],reviewed);
  assert.equal(evidence.citations(reviewed)[0].url,"https://example.gov/votes/14");
  reviewed.approvedUpdate.citations[0].url="javascript:throw 0";
  assert.equal(evidence.update(reviewed),null);
});

test("Situation only joins approved context to the matching report revision and headline",()=>{
  const r={...row(1,1,1), title:"Official notice reports ship incident"};
  const feed={newsEvidenceSchema:2,items:[r],events:[event(1,[r])]};
  const report={url:r.url+"?utm_campaign=test",title:r.title};
  assert.equal(evidence.fromReports(feed,[report]),r);
  assert.equal(evidence.fromReports(feed,[{...report,title:"A separate incident at the same URL"}]),null);
  assert.equal(evidence.fromReports({...feed,events:[event(2,[r])]},[report]),null);
});

test("an article bookmark does not inherit evidence for a different report in its group",()=>{
  const lead={...row(1,1,1),title:"Navy alleges mines struck two ships"};
  const report={...row(2,1,2),title:"Agency reports unidentified projectile"};
  delete report.approvedUpdate;
  const cluster={...event(1,[lead,report]),title:lead.title};
  assert.equal(evidence.eventUpdates([lead,report],cluster,lead)[0],lead);
  assert.equal(evidence.eventUpdates([lead,report],cluster,report).length,0);
});

test("an unranked single report can only show its own active publisher excerpt",()=>{
  const r=row(1,1,1);
  delete r.eventId;
  delete r.evidenceRevision;
  assert.equal(evidence.visibleEventUpdate([r],null,()=>true),r);
  assert.equal(evidence.visibleEventUpdate([r],null,()=>false),null);
  assert.equal(evidence.visibleEventUpdate([r,r],null,()=>true),null);
  assert.equal(evidence.visibleEventUpdate([r],event(2,[r]),()=>true),null);
});

test("cached reviews expire without waiting for another wire refresh",()=>{
  const r=row(1,1,1);
  const stamp=ms=>new Date(Date.now()+ms).toISOString();
  const claim=Object.assign(r.approvedUpdate,{kind:"reviewed-claim",
    citations:[{url:r.url,publisher:r.source,title:"Source report"}],
    reviewedAt:stamp(-60000),expiresAt:stamp(60000)});
  assert.equal(evidence.update(r),claim);
  for(const until of [stamp(-1000),stamp(8*86400000),"not-a-date"]){
    claim.expiresAt=until;
    assert.equal(evidence.update(r),null);
    assert.equal(evidence.eventUpdates([r],event(1,[r])).length,0);
  }
});

test("event membership cannot transfer an automatic excerpt to the lead or a filtered sibling",()=>{
  const a={...row(1,1,1),title:"Port reopens for passenger traffic"};
  const b={...row(2,1,2),title:"Cargo services resume at the port"};
  const group=[a,b], e={...event(1,group),title:a.title};
  assert.equal(evidence.visibleEventUpdate(group,e,()=>true,b),b);
  delete a.approvedUpdate;
  assert.equal(evidence.visibleEventUpdate(group,e,()=>true,a),null);
  assert.equal(evidence.eventUpdates(group,e).length,0);
  Object.assign(b.approvedUpdate,{kind:"reviewed-claim",citations:[{url:b.url,publisher:b.source,title:b.title}]});
  assert.equal(evidence.visibleEventUpdate(group,e,()=>true,a),b);
  assert.equal(evidence.eventUpdates(group,e,{title:"Different headline"}).length,0);
});

test("a claim that another report denies is marked with that report, and nothing else is",()=>{
  const at=h=>new Date(Date.UTC(2026,11,25,12)-h*36e5).toISOString();
  const item=(title,h=1)=>({title,publishedAt:at(h),url:"https://example.org/"+encodeURIComponent(title),source:"X"});
  const mines=item("US says Iran is lying about tankers hitting mines in Hormuz"), jurf=item("Iraq finds no evidence of Jurf al-Sakhar airstrike"), kuwait=item("Kuwait denies attack on airport");
  const items=[mines,jurf,kuwait], found=(title,h)=>evidence.dispute(item(title,h),items)?.title;
  assert.equal(found("Iran: 14 tankers hit naval mines near Hormuz in 72 hours"),mines.title);
  assert.equal(found("Five killed in Jurf al-Sakhar in apparent attack on vehicles"),jurf.title);
  assert.equal(found("Iran: 14 tankers hit naval mines near Hormuz in 72 hours",90),undefined,"days apart");
  assert.equal(found("US says it did not strike Jurf al-Sakhar"),undefined,"a denial is not the claim");
  assert.equal(found("Iraq strike kills five near Baghdad"),undefined,"a country in common is not enough");
  assert.equal(found("Mines cleared from Kuwait farm after attack"),undefined);
  assert.equal(found("Drone attack reported at Kuwait airport"),undefined,"a country and a kind of place can be two incidents");
  assert.equal(found("Iran: 14 tankers hit naval mines near Hormuz in 72 hours",-20),undefined,"an old denial does not answer a later claim");
  assert.equal(found("Hezbollah vehicles struck in Jurf al-Sakhr, five killed"),jurf.title,"two spellings of one place");
  for(const [claim,other] of [["Two Doctors Without Borders staff killed in Gaza strike","Doctors Without Borders Workers Killed; Israel Alleges Hamas Ties, Shows No Evidence"],
    ["SpaceX says report of Starlink strike role is patently false","SpaceX denies Starlink guided strike"],["CENTCOM rejects Iranian claim that mines hit tankers near Hormuz",mines.title],
    ["Houthis Claim Five Attacks on Saudi Pipeline, Jeddah Port, Riyadh","CENTCOM Rejects IRGC Claim That Five Tankers Hit Mines in Strait of Hormuz"],
    ["Tanker hits mines in the Strait of Hormuz","Iran denies laying mines in the Strait of Hormuz"],["Tanker hits mines in the Strait of Hormuz","Iran denies laying mines in Hormuz after US strikes"],["Tanker hits mines in the Strait of Hormuz","Satellite imagery shows no evidence of mines near tanker in Hormuz"],
    ["Iran releases first footage of naval mines near Hormuz that hit ships",mines.title],["Israeli strike hits hospital in Gaza City","Israel denies strike on Lebanon hospital"]])
    assert.equal(evidence.dispute(item(claim),[item(other)]),null,claim);
  assert.equal(evidence.dispute(item("Tankers hit by mines near Hormuz"),[item("19 tankers lying empty after mines close Hormuz")]),null,"lying at anchor");
  assert.equal(evidence.dispute(item("Tanker hits mines in the Strait of Hormuz"),[item("Egypt denies ships hit mines in the Suez Canal")]),null,"other waters");
  assert.equal(evidence.dispute({title:"Tankers hit mines near Hormuz"},items),null,"no date");
  assert.equal(evidence.dispute(item("Tankers hit mines near Hormuz"),undefined),null);
});
