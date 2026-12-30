import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import "../market-observations.js";
const {quote,futures,evaluate,hormuzTransit,comparison,dayMove,eventStudy,quoteTime,price}=globalThis.MenaObservations;
const now=Date.parse("2026-12-21T20:45:00Z");
const spot={value:83.33,observedAt:"2026-12-15",checkedAt:new Date(now).toISOString()};
const q={at:now/1000-600,price:88.70};
test("a quote is timed in Dubai and names its day once that day has passed",()=>{
  assert.equal(quoteTime(now-600000,now),"00:35 Dubai");
  // 20:45 UTC is already the next morning in Dubai, so an afternoon quote belongs to the day before.
  assert.equal(quoteTime(Date.parse("2026-12-21T12:00:00Z"),now),"21 Dec, 16:00 Dubai");
  assert.equal(quoteTime(NaN,now),"");
});
test("a price stored as text is still a price, and nothing else is",()=>{
  assert.equal(price("20.93"),20.93);
  assert.equal(price(20.93),20.93);
  for(const value of ["","  ","~21","n/a",null,undefined])assert.equal(price(value),null);
});
test("one day's change is measured on the close before the price's own session",()=>{
  // Dutch gas on 29 Dec: the provider's figure read -4.37% in the session and -0.10% once that day had settled.
  const at=iso=>Date.parse(iso)/1000,row=(iso,change)=>({points:[["2026-12-28",66.75],["2026-12-29",63.99]],live:{at:at(iso),price:63.99,change}});
  const gas=row("2026-12-29T14:54:00Z",-4.371);
  assert.equal(dayMove(gas,Date.parse("2026-12-29T16:00:00Z")),-4.371);
  gas.live.change=-.103;
  assert.equal(dayMove(gas,Date.parse("2026-12-30T03:00:00Z")).toFixed(2),"-4.13");
  assert.equal(dayMove(gas,Date.parse("2026-12-29T23:05:00Z")).toFixed(2),"-4.13","New York has closed");
  assert.equal(dayMove(row("2026-12-29T14:54:00Z",null),Date.parse("2026-12-29T16:00:00Z")).toFixed(2),"-4.13","no figure from the provider");
  gas.live.previousClose=66.9;
  assert.equal(dayMove(gas,Date.parse("2026-12-30T03:00:00Z")).toFixed(2),"-4.35","the close kept with the quote speaks before the daily history");
  delete gas.live.previousClose;
  // A trade after 18:00 in New York opens the next session: only the provider's own figure can describe it.
  assert.equal(dayMove(row("2026-12-29T23:30:00Z",.4),Date.parse("2026-12-29T23:50:00Z")),.4);
  assert.equal(dayMove(row("2026-12-29T23:30:00Z",.4),Date.parse("2026-12-31T01:00:00Z")),null);
  // In summer New York is an hour closer.
  assert.equal(dayMove({points:[["2026-07-01",100],["2026-07-02",110]],live:{at:at("2026-07-02T20:00:00Z"),change:.1}},Date.parse("2026-07-02T22:05:00Z")).toFixed(1),"10.0");
  assert.equal(dayMove({...gas,namedHistory:{from:"2026-12-29"}},Date.parse("2026-12-30T03:00:00Z")),null,"a new contract is not a day's move");
  assert.equal(dayMove({points:[["2026-12-28",50],["2026-12-29",55]]},Date.parse("2026-12-30T03:00:00Z")).toFixed(1),"10.0","a daily close");
});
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
const data=name=>JSON.parse(readFileSync(new URL("../data/"+name+".json",import.meta.url)));
test("Hormuz daily tanker estimate keeps its source period, and the Today tile reads the weekly PortWatch count",()=>{
  const {kpis,transits}=Object.fromEntries(data("desk").cols.snapshot).latest;
  // A daily tanker estimate (Vortexa, 1–19 Nov) keeps its own period and method.
  const vortexa=transits.sources.find(row=>/Vortexa/.test(row.source));
  const estimate={id:"hormuz",value:vortexa.value,unit:"/day",url:vortexa.url,source:vortexa.source};
  const facts=hormuzTransit(estimate,transits.sources);
  assert.equal(facts.unit,"tankers/day");
  assert.equal(facts.period,"1–19 Nov");
  assert.equal(facts.qualified,true);
  assert.match(facts.method,/7-day average/);
  assert.equal(hormuzTransit({...estimate,url:"https://portwatch.imf.org/"},transits.sources).period,undefined);
  // The Today tile is the weekly all-vessel count from IMF PortWatch (scripts/brief_odds.py keeps it in step),
  // never read as tankers a day.
  const tile=kpis.find(k=>k.id==="hormuz");
  const weekly=data("portwatch").rows.find(row=>row.name==="Strait of Hormuz");
  assert.equal(tile.source,"IMF PortWatch");
  assert.equal(tile.value,String(weekly.current));
  assert.equal(hormuzTransit(tile,transits.sources).unit.trim(),"vessels/week");
  assert.equal(hormuzTransit(tile,transits.sources).period,undefined);
});

test("market comparisons use dated real spot prices, skip wide gaps and use basis points for rates",()=>{
  const brent=data("commodities").series.find(row=>row.id==="brent");
  const points=brent.observations.filter(([d])=>d<="2026-03-06");
  const result=comparison({points},"7");
  assert.equal(result.base[0],"2026-02-27");
  assert.equal(result.latest[0],"2026-03-06");
  assert.ok(result.change>0);
  assert.equal(comparison({points:[["2026-01-01",1],["2026-03-06",2]]},"7"),null);
  const rate=comparison({rate:true,points:[["2026-03-05",3.5],["2026-03-06",3.75]]},"1");
  assert.equal(rate.change,25);
  assert.equal(comparison({monthly:true,points},"7"),null);
});

test("event study preserves dates, skips missing sessions and rejects future observations",()=>{
  const brent=data("commodities").series.find(row=>row.id==="brent");
  const series={points:brent.observations};
  const study=eventStudy(series,"2026-02-28","2026-03-10");
  assert.equal(study.base[0],"2026-02-27");
  assert.deepEqual(study.results.map(result=>result?.point[0]),[undefined,"2026-03-02","2026-03-09"]);
  assert.equal(eventStudy(series,"2026-02-28","2026-03-06").results[2],null);
  assert.equal(eventStudy(series,"2026-02-31","2026-03-10"),null);
  assert.equal(eventStudy({...series,monthly:true},"2026-02-28","2026-03-10"),null);
});

test("comparison rejects invalid endpoints and oversized previous-close gaps",()=>{
  const last=["2026-03-06",84];
  for(const base of [["2026-03-01",80],["2026-02-30",80],["2026-03-05",NaN],["2026-03-05",0]]){
    assert.equal(comparison({points:[base,last]},"1"),null);
  }
  assert.equal(comparison({points:[["2026-03-02",80],last]},"1").base[0],"2026-03-02");
  assert.equal(comparison({points:[["2026-02-27",80],["2026-03-06",Infinity]]},"7"),null);
  assert.equal(comparison({points:[last],prewar:["2026-02-28",80]},"war"),null);
});

test("actual monthly benchmarks use the preceding monthly average and skip estimated readings",()=>{
  const {series}=data("commodities");
  const ttf=series.find(row=>row.id==="thermal-coal").observations.filter(([d])=>d<="2026-11-01");
  const row={monthly:true,points:ttf};
  assert.deepEqual(comparison(row,"30").base,ttf.at(-2));
  assert.equal(comparison(row,"ytd").base[0],"2025-12-01");
  const lng=series.find(row=>row.id==="japan-lng").observations;
  assert.equal(comparison({monthly:true,points:lng,labels:{[lng.at(-1)[0]]:"estimate"}},"30"),null);
});

test("quote identities, corrections and retained state are checked independently of price",()=>{
  const good={...q,symbol:"BZG27.NYM",contract:"Feb 2027"};
  for(const next of [q,{...good,symbol:"CL=F"},{...good,contract:"Jan 2027"}])
    assert.equal(quote(null,next,now,"BZ"),null);
  const kept=quote(good,null,now,"BZ");
  assert.equal(kept.retained,true);
  assert.equal(quote(kept,good,now,"BZ"),good);
  assert.equal(quote({...good,at:now/1000+1},good,now,"BZ"),good);
});
test("only exact values and complete comparisons can fire",()=>{
  const {exactValue,validRule}=MenaObservations;
  for(const v of ["7.5–10","56+","≈10","10-12","1,23","$9?",false,null," "])assert.equal(exactValue(v),null);
  assert.equal(exactValue("−4.8"),-4.8);
  assert.equal(exactValue("2.86m"),2860000);
  for(const value of [" ",null,false,Infinity,"0x1"])assert.equal(validRule({value,op:">"}),false);
  assert.equal(validRule({op:"unknown",value:1}),false);
  assert.equal(validRule({op:"<=",value:0}),true);
});
test("non-rate event studies cannot turn missing prices into a total loss",()=>{
  const row={points:[["2026-12-21",0],["2026-12-20",100],["2026-12-19",99]]};
  assert.equal(eventStudy(row,"2026-12-21","2026-12-21").results[0],null);
  assert.equal(eventStudy({...row,rate:true},"2026-12-21","2026-12-21").results[0].change,-10000);
});
