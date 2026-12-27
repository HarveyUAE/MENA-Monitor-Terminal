import assert from "node:assert/strict";
import test from "node:test";
import risk from "../country-risk.js";
import "../country-brief.js";

const now=Date.parse("2026-12-27T10:00:00Z");
const asOf="2026-12-24T12:00:00Z";
const source="https://example.org/credit";
const tools={format:String,safeUrl:u=>u?.startsWith("https://")?u:null};
function sample(){
  const weights={political:.2,security:.2,macro:.15,fx:.15,energy:.1,credit:.2};
  const card={id:"QA",...Object.fromEntries(Object.keys(weights).map(k=>[k,5])),
    src:{credit:source},why:{credit:"Current rationale"},note:"Summary",up:["Debt rises"],
    dimensionEvidence:{credit:{status:"cited",supportedOn:"2026-12-21",lastSource:{url:source}}}};
  const release={countries:[card],weights,asOf,dims:Object.keys(weights)};
  const iran={id:"iran",assessedAt:"2026-12-27",resolution:{date:"2027-02-28"},
    cases:["base","esc","settle"].map((id,i)=>({id,name:id,prob:[53,42,5][i]}))};
  return {...tools,now,id:"QA",release,iran,risk,snap:{},terminalSource:String,assessment:(_,v)=>v,stale:()=>"fresh"};
}
test("a country PDF snapshots the release, attributed days and regional forecast separately",()=>{
  const input=sample(), m=MenaCountryBrief.snapshot(input);
  input.release.countries[0].up[0]="Changed";
  assert.equal(m.up[0],"Debt rises");
  assert.equal(m.assessment,asOf);
  assert.equal(m.forecast.date,"2026-12-27");
  assert.match(m.rows.at(-1).basis,/2026-12-21/);
  assert.equal(m.rows.at(-1).url,source);
  assert.equal(m.overall,"5.0");
  assert.equal(m.routes[0].status,"Unavailable");
});
test("withdrawals suppress the rationale, link, triggers and summary",()=>{
  const input=sample();
  input.release.countries[0].dimensionEvidence.credit.status="withdrawn";
  const m=MenaCountryBrief.snapshot(input);
  assert.equal(m.held,true);
  assert.doesNotMatch(JSON.stringify(m),/example.org|Current rationale|Debt rises|Summary/);
});
test("previous, conflicting and future evidence cannot become current links",()=>{
  for(const patch of [{status:"uncited"},{lastSource:{url:"https://example.org/different"}},{supportedOn:"2099-01-01"}]){
    const input=sample();
    Object.assign(input.release.countries[0].dimensionEvidence.credit,patch);
    assert.equal(MenaCountryBrief.snapshot(input).rows.at(-1).url,null);
  }
});
test("the PDF suppresses closed, future or incomplete forecasts and invalid scores",()=>{
  for(const edit of [s=>s.resolution.outcome="esc",s=>s.assessedAt="2099-01-01",s=>s.cases.pop(),s=>s.cases[0].prob=50]){
    const input=sample();
    edit(input.iran);
    assert.equal(MenaCountryBrief.snapshot(input).forecast,null);
  }
  const input=sample();
  input.release.countries[0].fx=0;
  assert.equal(MenaCountryBrief.snapshot(input),null);
});
