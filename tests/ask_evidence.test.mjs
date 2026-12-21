import test from "node:test";
import assert from "node:assert/strict";
import "../ask-evidence.js";
const {pack,copy,cited}=globalThis.MenaEvidence;
const report={t:"Shipping update",k:"Reported claim",s:"Publisher",at:"2026-12-21",u:"https://example.org/report"};
test("pack only complete records and keep separate facts sharing one source",()=>{
  const huge={...report,contextOnly:"x".repeat(60000)};
  const {context,refs}=pack([null,huge,report,{...report,t:"Another claim",contextOnly:"private context"}]);
  assert.equal(refs.length,2);
  assert.equal(context.split("\n").length,3);
  assert.ok(context.includes("[2]")&&context.length<=60000);
  assert.ok(!("contextOnly" in refs[1]));
  assert.deepEqual(cited("[2] [2] [42]",refs),[refs[1]]);
});
test("copy includes stable numbered sources and legacy notes reject unsafe links",()=>{
  const {refs}=pack([report,{...report,t:"Level",detail:"Moderate confidence"}]);
  const result=copy({a:"Level [2]",refs:[refs[1],{...refs[0],u:"javascript:alert(1)"}]});
  for(const value of ["[2] Level","Publisher","2026-12-21","Moderate confidence",report.u])assert.ok(result.includes(value));
  assert.doesNotMatch(result,/javascript/);
  assert.equal(copy({a:"Old answer"}),"Old answer");
});
