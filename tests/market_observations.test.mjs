import test from "node:test";
import assert from "node:assert/strict";
import "../market-observations.js";
const {quote,futures,evaluate}=globalThis.MenaObservations;
const now=Date.parse("2026-12-21T20:45:00Z");
const spot={value:83.33,observedAt:"2026-12-15",checkedAt:new Date(now).toISOString()};
const q={at:now/1000-600,price:88.70};
test("new fetch and rule check do not refresh the observation",()=>{
  const old=evaluate(spot,now);
  assert.equal(old.status,"Stale");
  assert.equal(old.checkedByRuleAt,now);
  assert.equal(old.value,83.33);
  assert.equal(old.usable,false);
  assert.equal(evaluate({...spot,observedAt:"2026-12-18"},now).usable,true);
  assert.equal(evaluate({...spot,observedAt:"2026-12-18",retained:true},now).status,"Retained");
  assert.equal(evaluate({...spot,frequency:"Weekly survey"},now).usable,true);
});
test("incomplete or invalid observations cannot trigger rules",()=>{
  for(const observedAt of [undefined,"","2026-12","bad","2026-11-31","2026-12-22","2026-12-21T23:00:00Z"]){
    assert.equal(evaluate({...spot,observedAt},now).usable,false);
  }
  assert.equal(evaluate(futures(null),now).status,"No data");
});
test("futures expire after one hour and cannot regress or silently survive a failed refresh",()=>{
  assert.equal(evaluate(futures(q),now+3000000).usable,true);
  assert.equal(evaluate(futures(q),now+3000001).status,"Stale");
  for(const next of [null,{...q,price:0},{...q,at:q.at-1},{...q,at:now/1000+1}]){
    const kept=quote(q,next,now);
    assert.equal(kept.price,q.price);
    assert.equal(kept.at,q.at);
    assert.equal(evaluate(futures(kept),now).status,"Retained");
    assert.equal(evaluate(futures(quote(kept,q,now)),now).usable,true);
  }
});
