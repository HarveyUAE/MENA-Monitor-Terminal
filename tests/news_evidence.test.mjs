import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import test from "node:test";
import {runInNewContext} from "node:vm";

const window = {};
runInNewContext(readFileSync(new URL("../news-evidence.js",import.meta.url),"utf8"),{window});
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
