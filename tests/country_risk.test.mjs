import test from "node:test";
import assert from "node:assert/strict";
import risk from "../country-risk.js";

test("all half-tenths round up, from integer dimensions and historical releases",()=>{
  const release={dims:["base","raised"],weights:{base:.95,raised:.05}};
  for(let i=10;i<100;i++){
    const raw=i*10+5;
    assert.equal(risk.round(raw/100),(i+1)/10);
    assert.equal(risk.round((raw-1)/100),i/10);
    assert.equal(risk.round((raw+1)/100),(i+1)/10);
    const base=Math.floor(i/10);
    const raisedWeight=(raw%100)/100;
    release.weights={base:1-raisedWeight,raised:raisedWeight};
    assert.equal(risk.score(release,{base,raised:base+1}),(i+1)/10);
  }
});

test("the published dimension anchors are also the displayed score categories",()=>{
  for(const [anchor,name] of [[2,"Minimal"],[4,"Moderate"],[6,"Elevated"],[8,"Severe"],[10,"Critical"]])
    assert.equal(risk.label(anchor),name);
  for(const [i,max] of risk.ceilings.entries()){
    assert.equal(risk.band(max),i+1);
    if(max<10)assert.equal(risk.band(max+.1),i+2);
  }
  assert.equal(risk.label(null),"Not assessed");
});

test("mixed historical precision and same-day updates do not invent country risk changes",()=>{
  const review={dims:["a","b"],weights:{a:.75,b:.25},asOf:"2026-12-20T16:00:00Z",history:[
    {d:"2026-12-20",o:{BH:6.25}},{d:"2026-11-27",o:{BH:6.2}},{d:"2026-11-01",o:{BH:7.2}}
  ]};
  const country={id:"BH",a:6,b:7,trend:"flat",revisedDimensions:[]};
  assert.equal(risk.score(review,country),6.3);
  assert.deepEqual(risk.change(review,country),{since:"2026-11-27",delta:0});
  review.history[1].o.BH=6.25;
  assert.equal(risk.change(review,country).delta,0);
  review.history[1].o.BH=6.04;
  assert.equal(risk.change(review,{...country,trend:"up",revisedDimensions:["b"]}).delta,.3);
  assert.equal(risk.change(review,{...country,id:"SA"}),null);
});
