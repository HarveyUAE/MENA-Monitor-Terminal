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

test("early escalation needs a sourced knowledge date in both current scenario sets", () => {
  const cases = [{id:"base"}, {id:"esc"}];
  const resolution = {date:"2027-02-28", outcome:"esc", evidenceUrl:"https://example.org/outcome"};
  const parent = {id:"iran", cases, resolution:{...resolution, outcome:"base"}};
  const history = [{d:"2027-01-01", p:{base:75, esc:25}}];
  for (const id of ["iran", "redsea"]) {
    const s = {id, cases, history, resolution:{...resolution}};
    if (id === "redsea") s.resolution.condition = {set:"iran", outcome:"base"};
    for (const knownOn of [undefined, "2027-02-29", "2027-03-01", "2027-01-05T06:00:00Z"]) {
      s.resolution.knownOn = knownOn;
      const result = audit(s, "2027-03-01", parent);
      assert.equal(result.knownOnRequired, true);
      assert.equal(result.knownOn, null);
      assert.equal(result.score, null);
      assert.equal(result.firstScore, null);
      assert.equal(result.scoredDays, 0);
      assert.deepEqual(result.checkpoints, []);
    }
    s.resolution.knownOn = "2027-01-05";
    assert.equal(audit(s, "2027-03-01", parent).score, 1.125);
    s.resolution.evidenceUrl = "";
    assert.equal(audit(s, "2027-03-01", parent).score, null);
  }
});

test("same-day and post-event forecasts remain visible but never improve escalation scores", () => {
  const s = {id:"iran", cases:[{id:"base"}, {id:"esc"}],
    resolution:{date:"2027-02-28", outcome:"esc", knownOn:"2027-02-21", evidenceUrl:"https://example.org/outcome"},
    history:[{d:"2027-01-29",p:{base:50,esc:50}}, {d:"2027-02-20",p:{base:25,esc:75}},
             {d:"2027-02-21",p:{base:0,esc:100}}, {d:"2027-02-27",p:{base:0,esc:100}}]};
  const result = audit(s, "2027-03-01");
  assert.equal(result.knownOnRequired, false);
  assert.equal(result.knownOn, "2027-02-21");
  assert.equal(result.rows.length, 4);
  assert.equal(result.scoredDays, 2);
  assert.equal(result.firstScore, .5);
  assert.equal(result.score, .3125);
  assert.deepEqual(result.checkpoints, [{lead:30,asOf:"2027-01-29",score:.5}]);
  s.resolution.knownOn = "2027-01-29";
  const noPrior = audit(s, "2027-03-01");
  assert.equal(noPrior.score, null);
  assert.equal(noPrior.firstScore, null);
  assert.deepEqual(noPrior.checkpoints, []);
});
