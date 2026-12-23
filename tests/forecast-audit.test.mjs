import test from "node:test";
import assert from "node:assert/strict";
import audit from "../forecast-audit.js";
test("forecast audit excludes invalid and post-resolution rows and requires evidence",()=>{
  const resolution={date:"2026-02-01",outcome:"a"};
  const s={cases:[{id:"a"},{id:"b"}],resolution,history:[
    {d:"2026-01-10",p:{a:75,b:25}}, {d:"2026-01-11",p:{a:85,b:25}},
    {d:"2026-02-01",p:{a:100,b:0}}]};
  assert.equal(audit(s,"2026-03-01").score,null);
  resolution.evidenceUrl="https://example.org/source";
  assert.equal(audit(s,"2026-01-31").score,null);
  assert.equal(audit(s,"2026-03-01").score,.125);
  resolution.outcome="other";
  assert.equal(audit(s,"2026-03-01").score,1.625);
});
