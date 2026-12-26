import test from "node:test";
import assert from "node:assert/strict";
import audit from "../forecast-audit.js";

test("only a matching, sourced and adjudicated parent permits a conditional score", () => {
  const resolution = {date:"2027-02-28", outcome:"base", evidenceUrl:"https://example.org/outcome"};
  const s = {id:"redsea", method:"Cases are conditional on the Iran set's current base case.",
    cases:[{id:"base"},{id:"esc"}], resolution, history:[{d:"2026-12-24",p:{base:75,esc:25}}]};
  const parent = {id:"iran", cases:s.cases, resolution:{...resolution}};
  const check = (p) => audit(s, "2027-03-01", p);
  assert.equal(check().score, null);
  assert.equal(check(parent).score, .125);
  delete s.method;
  resolution.condition = {set:"iran", outcome:"base"};
  assert.equal(check(parent).conditionStatus, "met");
  assert.equal(check({...parent,id:"wrong"}).score, null);
  parent.resolution.date = "2027-02-27";
  assert.equal(check(parent).score, null);
  parent.resolution.date = resolution.date;
  parent.resolution.outcome = "esc";
  assert.equal(check(parent).conditionStatus, "unmet");
  assert.equal(check(parent).score, null);
  parent.resolution.evidenceUrl = "http://example.org";
  assert.equal(check(parent).conditionStatus, "pending");
});

test("a fixed lead uses the last available estimate, never a later revision",()=>{
  const s={cases:[{id:"a"},{id:"b"}],resolution:{date:"2027-02-28",outcome:"a",evidenceUrl:"https://example.org/result"},
    history:[{d:"2027-01-28",p:{a:50,b:50}},{d:"2027-02-21",p:{a:75,b:25}},{d:"2027-02-22",p:{a:100,b:0}}]};
  assert.deepEqual(audit(s,"2027-02-28").checkpoints,[]);
  const result=audit(s,"2027-03-01");
  assert.equal(result.firstScore,.5);
  assert.deepEqual(result.checkpoints,[{lead:30,asOf:"2027-01-28",score:.5},{lead:7,asOf:"2027-02-21",score:.125}]);
});
