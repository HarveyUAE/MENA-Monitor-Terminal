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

test("a country link counts only one dated new fact per incident with an addressable story",()=>{
  const since=Date.parse("2026-01-02"),now=Date.parse("2026-01-04");
  const event={eventId:"a",title:"Report",severity:3,countries:["EG"],first:"2026-01-03",incidentKey:"key"};
  const rows=[event,{...event,eventId:"b",newFactAt:"2026-01-03T14:00Z"},
    ...[{eventId:"a/b"},{first:"2026-01-02",last:"2026-01-03"},{newFactAt:"bad"},
        {first:"2026-01-05"},{severity:2},{countries:["KW"]}].map(x=>({...event,incidentKey:null,...x}))];
  assert.deepEqual(risk.developments(rows,"EG",since,now).map(r=>r.event.eventId),["b"]);
});
test("ambiguous scores, identity swaps and incompatible history cannot distort the published scale",()=>{
  const weights={political:.2,security:.2,macro:.15,fx:.15,energy:.1,credit:.2};
  const dims=Object.keys(weights),c={id:"EG",name:"Kuwait",...Object.fromEntries(dims.map(d=>[d,6]))};
  const release={dims,weights,countries:[c],asOf:"2026-02-20",history:[
    {d:"2026-02-10",o:{EG:7}},{d:"2026-02-10",o:{EG:4}},{d:"2026-02-22",o:{EG:9}},
    {d:"2026-02-12",weights:{...weights,security:.3},o:{EG:7}}]};
  const valid=risk.validRelease(release);
  assert.equal(valid.countries[0].name,"Egypt");
  assert.equal(valid.history.length,0);
  assert.equal(risk.validRelease({...release,countries:[c,c]}),null);
  assert.equal(risk.score(release,{...c,fx:null}),null);
  assert.equal(risk.validRelease({...release,weights:{...weights,fx:.10,energy:.15}}),null);
  assert.match(risk.pauseReason("score:EG:fx",valid,null,()=>"fresh",undefined,4),/threshold/);
  assert.match(risk.pauseReason("scen:base",null,{cases:[{id:"base",prob:50},{id:"base",prob:50}]},()=>"fresh"),/unavailable/);
});

test("route alerts require a current route review and a valid ordinal step",()=>{
  const stamp=new Date().toISOString(),route={ladder:"Conditional",assessedAt:stamp};
  const snapshot={chokepointsAssessedAt:stamp,chokepoints:{suez:route}};
  assert.equal(risk.routeReading(snapshot,"suez",">=",2).value,2);
  for(const value of [0,2.5,"2",5])assert.equal(risk.routeReading(snapshot,"suez",">=",value).value,null);
  for(const bad of [null,"bad",new Date(Date.now()+3600000).toISOString(),new Date(Date.now()-49*3600000).toISOString()]){
    route.assessedAt=bad;
    assert.equal(risk.routeReading(snapshot,"suez").value,null);
  }
});
