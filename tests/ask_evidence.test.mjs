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

const {validate}=globalThis.MenaEvidence;
const forecast={...report,n:1,k:"Terminal forecast",t:"Iran · Armed stalemate · 46%",at:"19 Dec 2026",
  horizon:"Dec 2026 – Feb 2027",confidence:"moderate",probability:46,
  detail:"Roughly even chance · Dec 2026 – Feb 2027 · moderate confidence · Automated judgment"};
const spot={...report,n:2,k:"Market observation",t:"Brent spot · 83.33 $/bbl",s:"EIA via FRED",at:"2026-12-15",
  instrument:"Brent spot",value:"83.33",unit:"$/bbl",status:"Retained"};
const future={...spot,n:3,instrument:"Brent futures",t:"Brent futures · 88.70 USD/bbl",
  value:88.7,s:"Yahoo Finance BZ=F",status:"Latest observation",at:"2026-12-21T20:35:00Z"};
const all=[forecast,spot,future,{...report,n:4}];
test("forecast text uses the source's band, confidence, horizon and assessment date",()=>{
  const checked=validate("Terminal forecasts\nArmed stalemate almost certain at 46% [1]",all);
  assert.equal(checked.warnings,0);
  assert.doesNotMatch(checked.a,/almost certain/i);
  for(const phrase of ["46%","Roughly even chance",forecast.horizon,"moderate confidence",forecast.at])assert.ok(checked.a.includes(phrase));
  assert.deepEqual(checked.refs,[forecast]);
});
test("uncited, misclassified and conflicting figures are withheld before copy",()=>{
  for(const line of ["Fact: 46% probability, 26 transits and 10% premium",
    "Facts\nArmed stalemate at 46% [1]","Observation: 46% [1]","Forecast: 47% [1]",
    "Forecast: 46% [4]","Forecast: 46% [1] and oil [2]","Brent spot $91 [2]",
    "Brent is now $83.33 [2]","Brent futures $83.33 [2]","$88.70 [2][3]",
    "Market observations\n$88.70 [999]","No evidence [0]","99 ships [4]",
    "No evidence [2,9]","Fact: No matching publisher"]){
    const result=validate(line,all);
    assert.equal(result.warnings,1,line);
    assert.deepEqual(result.refs,[]);
    assert.match(copy(result),/Evidence gap/);
    assert.doesNotMatch(result.a,/46%|\$91|99 ships/);
  }
});
test("different instruments remain dated, historical and separate",()=>{
  const result=validate("Market observations\nBrent spot $83.33 [2]\nBrent futures $88.70 [3]",all);
  assert.equal(result.warnings,0);
  assert.match(result.a,/Historical observation.*83.33.*EIA via FRED.*2026-12-15.*Retained/);
  assert.match(result.a,/Brent futures.*88.70.*Yahoo Finance.*20:35/);
  assert.equal(result.refs.length,2);
  assert.equal(validate("Brent spot $83.33 [2]",[{...spot,at:null}]).warnings,1);
});

test("repeated gaps are stated once and an emptied section loses its heading",()=>{
  const result=validate("Reported claims\n99 ships hit [4]\n98 ships hit [4]\nShips were hit [4]\nMarket observations\nBrent futures $11 [3]\nAI judgments\nRisk is rising",all);
  assert.equal(result.warnings,3);
  assert.equal(result.a.match(/Evidence gap/g).length,2);
  assert.match(result.a,/2 statements left out\. The figures are not in the cited records\./);
  assert.match(result.a,/Reported claims\nShips were hit \[4\]/);
  assert.doesNotMatch(result.a,/Market observations|99|98 ships|\$11|\u2014/);
});

test("a date that matches the cited record does not count as an unsupported figure",()=>{
  const at={...report,n:1,k:"Reported claim",t:"Two tankers hit by naval mines in Hormuz",at:"2026-12-22T21:51:00Z"};
  const warnings=line=>validate("Reported claims\n"+line,[at]).warnings;
  for(const ok of ["2 tankers hit mines on 22 Dec 2026 [1].","Tankers hit mines on 23 December [1].","Tankers hit mines on December 22, 2026 [1].","Tankers hit mines, 2026-12-22T21:51:00Z [1]."])assert.equal(warnings(ok),0,ok);
  for(const bad of ["Tankers hit mines on 21 Dec 2026 [1].","Tankers hit mines on 22 Dec 2025 [1].","3 tankers hit mines on 22 Dec 2026 [1]."])assert.equal(warnings(bad),1,bad);
});
