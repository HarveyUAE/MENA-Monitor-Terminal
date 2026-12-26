import {test} from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";

const src = readFileSync(new URL("../implications.js", import.meta.url), "utf8");
const ago = hours => new Date(Date.now() - hours * 3600000).toISOString();

function fixture() {
  const profile = (name, level) => ({name, assessedAt:ago(3), exposure:{hormuz:level}});
  const eg = profile("Egypt", "high: fuel imports");
  eg.exposure.redsea = "medium — tolls";
  eg.exposure.oilPrice = "hurt: fuel costs";
  eg.exposureEvidence = {redsea:{status:"carried",basisAt:ago(48)},oilPrice:{status:"withdrawn"}};
  const profiles = {EG:eg, KW:profile("Kuwait","medium: exports"), AE:profile("Emirates","high: imports")};
  profiles.AE.exposureEvidence = {hormuz:{status:"carried",basisAt:ago(31*24)}};
  profiles.KW.exposure.oilPrice = "benefits: exports";
  const row = {asset:"Brent",now:79,base:[80,100],esc:[100,120],settle:[70,90]};
  const set = {assessedAt:ago(1),textAssessedAt:ago(4),ranges:{rows:[row]},
    cases:["base","esc","settle"].map((id,i)=>({id,name:id,prob:[60,30,10][i],
      raise:["Oil cargo shipments delayed"],impact:{FX:"Import bills rise"}}))};
  const desk = {cols:{profiles:Object.entries(profiles),scenarios:[["iran",set],["redsea",set]]}};
  const window = {
    MenaTaxonomy:{theatre:t=>({scenario:t==="redsea"?"redsea":"iran"})},
    menaSiteJson:async p=>p==="data/desk.json"?desk:p==="data/impact-rules.json"?{version:1,oil:"oil"}:[]
  };
  vm.runInNewContext(src,{window,document:new EventTarget(),Event,URL});
  const {compute,html} = window.MenaImplications;
  const run = (params={})=>compute({title:"Oil cargo shipments delayed in Egypt",theatre:"hormuz",...params});
  return {set,row,run,html};
}

test("separate country tags from structural exposure and link only usable profile channels",async()=>{
  const {run,html} = fixture();
  const m = await run({countries:["KW"]});
  assert.equal(m.named.map(c=>c.iso).join(),"KW");
  assert.equal((await run({countries:[]})).named.length,0);
  assert.equal((await run()).named[0].iso,"EG");
  assert.equal(m.exposure[0].rows.map(r=>r.iso+" "+r.level).join(),"EG high,KW medium");
  assert.equal(m.exposure[1].rows.map(r=>r.iso+" "+r.level).join(),"KW benefits");
  assert.match(html(m),/#exposure\?country=EG&amp;route=hormuz/);
  assert.match(html(m),/EG high · uncited/);
  const red = html(await run({theatre:"redsea"}));
  assert.match(red,/EG medium · carried forward/);
  assert.match(red,/Iran base case/);
});

test("withhold invalid or stale odds across signposts, market projections and impact text",async()=>{
  for(const corrupt of [s=>s.assessedAt=ago(49),s=>s.assessedAt=ago(-1),s=>s.cases[0].prob=61,
    s=>s.cases[0].id="esc",s=>s.cases[0].prob="60",s=>s.cases.splice(1,1,null)]) {
    const {run,set,html}=fixture();
    corrupt(set);
    const m=await run();
    assert.equal(m.markets.rows[0].weighted,null);
    assert.doesNotMatch(html(m),/\d+%|Import bills rise|escalation 100/);
    assert.match(html(m),/withheld/);
  }
});

test("midpoints require all ranges, and sector text expires separately from odds",async()=>{
  const {run,set,row,html}=fixture();
  const m=await run();
  assert.equal(m.markets.rows[0].weighted,95);
  assert.match(html(m),/Import bills rise/);
  set.textAssessedAt=ago(8*24);
  const outdated=html(await run());
  assert.match(outdated,/30%/);
  assert.doesNotMatch(outdated,/Import bills rise/);
  for(const invalid of [null,[100],[120,100],["90",110],[70,NaN]]) {
    row.esc=invalid;
    const r=(await run()).markets.rows[0];
    assert.equal(r.weighted,null);
    assert.equal(r.esc,null);
  }
});
