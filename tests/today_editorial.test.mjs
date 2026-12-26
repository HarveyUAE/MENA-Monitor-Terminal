import assert from "node:assert/strict";
import {test} from "node:test";
import "../today-hub.js";

const {editorialBrief} = globalThis.MenaTodayHub.pure;
const today = "2026-12-22", yesterday = "2026-12-21";
const brief = {
  date:yesterday,
  sections:[{h:"What changed since yesterday",points:[{t:"Published update"}]}],
  implications:{policy:["Possible policy response"]},
  watch:["Watch the next announcement"],
};

test("prioritizes material changes and separates assessment and watch items", () => {
  const model = editorialBrief({today,yesterday,brief,reviewed:true,changes:[
    {severity:1,title:"Routine item"},
    {severity:4,title:"Lebanon has arrested nine former military and security officials in co"},
    {severity:4,title:"Material change",href:"#situation"},
  ]});
  assert.deepEqual(model.updates,[{text:"Material change",href:"#situation"}]);
  assert.equal(model.sinceReview,true);
  assert.equal(model.implication.text,"Possible policy response");
  assert.equal(model.watch.text,"Watch the next announcement");
});

test("uses the dated published update and falls back to the calendar when the brief ages out", () => {
  const followed = {text:"Matching news",href:"#wires"};
  assert.equal(editorialBrief({today,yesterday,brief}).updates[0].text,"Published update");
  const calendar = {text:"Upcoming event",href:"#markets"};
  const model = editorialBrief({today,yesterday,brief:{...brief,date:"2026-12-20"},calendar,followed});
  assert.deepEqual(model.updates,[]);
  assert.equal(model.implication.date,"2026-12-20");
  assert.equal(model.watch,calendar);
  assert.equal(model.followed,followed);
});

test("a wire edition keeps the latest available desk assessment and its own date", () => {
  const title = "Lebanon " + "long headline ".repeat(20) + "in context";
  const model = editorialBrief({today,yesterday,brief:{date:today,wire:true,bottomLine:"Wire summary"},
    deskBriefs:[{...brief,date:"2026-12-19"},brief],changes:[{severity:4,title}]});
  assert.equal(model.updates[0].text,title);
  assert.deepEqual(model.implication,{text:"Possible policy response",date:yesterday,href:"#brief/"+yesterday});
});
test("risk moves use the current weighted card, comparing displayed tenths to valid earlier assessments",()=>{
  const {riskMoves}=globalThis.MenaTodayHub.pure;
  const weights={political:.2,security:.2,macro:.15,fx:.15,energy:.1,credit:.2};
  const dims=Object.keys(weights);
  const card=(id,point)=>({id,name:id,...Object.fromEntries(dims.map(k=>[k,point]))});
  const s={asOf:"2026-02-10T09:00:00Z",dims,weights,
    countries:[{...card("AE",4),fx:5},card("BH",6),{...card("EG",5),credit:null}],history:[
      {d:"2026-02-10",o:{AE:4.15,BH:6,EG:8}},{d:"2026-02-01",o:{AE:4.14,BH:6.5,EG:5}},
      {d:"2026-02-12",o:{AE:10,BH:9}}
    ]};
  const result=riskMoves(s);
  assert.deepEqual(result.moves.map(m=>[m.id,m.delta]),[["BH",-.5],["AE",.1]]);
  assert.equal(result.from,"2026-02-01");
  assert.equal(riskMoves(null),null);
  assert.equal(riskMoves({...s,history:s.history.slice(0,1)}),null);
  const mixed=riskMoves({...s,history:[...s.history,{d:"2026-02-05",o:{BH:6.9}}]});
  assert.equal(mixed.from,null);
  assert.deepEqual(mixed.moves.map(m=>m.since),["2026-02-05","2026-02-01"]);
});
test("briefing separates publisher from the status of the underlying claim",()=>{
  const row={type:"wire",severity:4,title:"Reported incident",publisher:"Local desk"};
  const context=evidence=>editorialBrief({changes:[{...row,evidence}]}).updates[0].context;
  assert.equal(context({status:"claimed",independentCount:8}),"Local desk · Unverified claim");
  assert.equal(context({status:"confirmed",independentCount:2}),"Local desk · Multiple newsrooms");
  assert.equal(context({status:"reported",partisanOnly:true,sourceScope:"State media only"}),"Local desk · Unverified · State media only");
});
