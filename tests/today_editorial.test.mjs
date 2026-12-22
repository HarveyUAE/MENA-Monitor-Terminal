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
test("risk moves compare the last two distinct releases and exclude missing observations",()=>{
  const {riskMoves}=globalThis.MenaTodayHub.pure;
  const s={countries:["A","B","C"].map(id=>({id,name:id})),history:[
    {d:"2026-02-10",o:{A:4.1,B:6,C:null}},{d:"2026-02-01",o:{A:4,B:6.5,C:5}}
  ]};
  assert.deepEqual(riskMoves(s).moves.map(m=>[m.id,m.delta]),[["B",-.5],["A",.1]]);
  assert.equal(riskMoves(null),null);
  assert.equal(riskMoves({...s,history:s.history.slice(0,1)}),null);
});
test("briefing separates publisher from the status of the underlying claim",()=>{
  const row={type:"wire",severity:4,title:"Reported incident",publisher:"Local desk"};
  const context=evidence=>editorialBrief({changes:[{...row,evidence}]}).updates[0].context;
  assert.equal(context({status:"claimed",independentCount:8}),"Local desk · Unverified claim");
  assert.equal(context({status:"confirmed",independentCount:2}),"Local desk · Multiple newsrooms");
  assert.equal(context({status:"reported",partisanOnly:true,sourceScope:"State media only"}),"Local desk · Unverified · State media only");
});
