import assert from "node:assert/strict";
import {test} from "node:test";
import "../data-health.js";

const {accuracy, currentAssessment, deskClocks, sanctions, situation, render} = globalThis.MenaDataHealth;
const now = Date.parse("2026-12-22T13:20:00Z");
const current = "2026-12-22T13:15:00Z";
const older = "2026-12-18T23:30:00Z";

test("only drafts with matching evidence and resolvable references count", () => {
  const event = {id:"a", evidenceVersion:"v2", reports:[{id:"r1"}]};
  const line = {text:"Assessment", refs:["r1"]};
  const draft = {generatedAt:current,evidenceVersion:"v2",what:line,why:line,watch:line};
  assert.equal(currentAssessment(event,draft),true);
  assert.equal(currentAssessment(event,{...draft, evidenceVersion:"v1"}),false);
  assert.equal(currentAssessment(event,{...draft, why:{...line,refs:["withdrawn"]}}),false);
  assert.equal(situation({events:[event]}, {a:draft}, false).matched,1);
  assert.equal(situation({events:[event]}, {a:{...draft,evidenceVersion:"v1"}}, false).assessedAt,null);
});

test("an official sanctions warning follows the last source success", () => {
  const ofac = {name:"OFAC",kind:"official",scopes:["sanctions"],status:"ok",lastSuccessAt:current};
  const snapshot = source => ({checkedAt:current,sources:{ofac:source}});
  assert.equal(sanctions(snapshot(ofac),false,now),"");
  assert.match(sanctions(snapshot({...ofac,status:"retained"}),false,now),/OFAC was last read on/);
  assert.match(sanctions(snapshot({...ofac,lastSuccessAt:older}),false,now),/19 Dec, 03:30 Dubai/);
  assert.match(sanctions(snapshot(ofac),true,now),/may be missing/);
  assert.match(sanctions(null,true,now),/unavailable/);
});

test("desk edition and independent collection clocks use their own dates", () => {
  const clocks = Object.fromEntries(deskClocks({asOf:older,cols:{
    briefs:[["2026-12-22",{generatedAt:current}]],snapshot:[["latest",{updated:older}]],
  }}));
  assert.equal(clocks["Desk edition"],"2026-12-18T23:30:00.000Z");
  assert.equal(clocks["Regional outlook"],clocks["Desk edition"]);
  assert.equal(clocks["Daily brief"],"2026-12-22T13:15:00.000Z");
  assert.equal(clocks["Scenario assessment"],null);
});

function coverageHtml(feed, status = situation(null, {}, false)) {
  const element = {querySelectorAll: () => []};
  render(element, {feed, situation: status}, String);
  return element.innerHTML;
}

test("coverage uses the published counts at each stage of collection", () => {
  const feed = {sources:{configured:12, attempted:10, reachable:8, usable:5}, health:{one:{status:"ok",name:"One"}}};
  const html = coverageHtml(feed);
  assert.match(html, /<meter aria-hidden="true" min="0" max="12" value="5"/);
  assert.match(html, /5 of 12 usable at the last check/);
  assert.match(html, /10 of 12 configured feeds/);
  assert.match(html, /8 of 10 attempted feeds/);
  assert.match(html, /5 of 8 reachable feeds/);
  assert.match(coverageHtml({sources:{configured:12, standby:2, usable:5}}), /5 of 10 usable at the last check/, "feeds on standby are not counted");
});

test("missing, empty and inconsistent denominators do not render a meter", () => {
  assert.doesNotMatch(coverageHtml(null), /<meter/);
  const empty = coverageHtml({sources:{configured:0, attempted:0, reachable:0, usable:0}});
  assert.match(empty, /0 of 0 usable at the last check/);
  assert.doesNotMatch(empty, /<meter/);
  assert.match(coverageHtml({sources:{configured:2, usable:3}}), /Coverage unavailable/);
  assert.doesNotMatch(coverageHtml({sources:{configured:2, usable:3}}), /<meter/);
  assert.match(coverageHtml({sources:{configured:2, usable:0}}), /max="2" value="0"/);
  assert.match(coverageHtml({sources:{reachable:6}}), /Reachable feeds<\/th><td>6<\/td>/);
});

test("the method page quotes the newest accuracy check that counts, or nothing", () => {
  const check = {at:"2027-01-04T05:41:00+00:00",trusted:true,stories:50,right:28,agreed:{severity:43,label:39,grouping:40}};
  const say = (...checks) => accuracy({checks}, stamp => stamp.slice(0,10));
  assert.equal(say({...check,trusted:false,right:3}, check, {...check,right:31}),
    "On 2027-01-04 it agreed with the severity of 43, the source label of 39 and the grouping of reports in 40. It agreed on all three for 28. The target is 45.");
  for (const broken of [undefined, {}, {...check,trusted:false}, {...check,agreed:null}, {...check,right:"<b>"}, {...check,right:51}, {...check,at:"soon"}]) assert.equal(say(broken), "");
  for (const doc of [null, undefined, {}, {checks:3}]) assert.equal(accuracy(doc, String), "");
});
