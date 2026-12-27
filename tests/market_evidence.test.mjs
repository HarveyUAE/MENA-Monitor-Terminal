import assert from "node:assert/strict";
import test from "node:test";
import "../market-observations.js";
const {equityEvidence,issuanceEvidence,creditEvidence}=globalThis.MenaObservations;
const now=Date.parse("2026-12-27T03:00:00Z");
test("credit distinguishes historical actions from short-lived dated levels",()=>{
  const c={country:"BH",metric:"5y CDS",date:"2026-11-27",value:"101 bp"};
  const rating={...c,metric:"Rating",date:"2026-11-13/14",value:"Fitch B (stale)"};
  const {rows,withheld}=creditEvidence([c,c,rating,{...c,value:"level not found"},...[
    "2026-11-26","2026-11-31","2026-12-28","2026-12-22 (week of)","2026-12-21/22"
  ].map(date=>({...c,date}))],now);
  assert.equal(withheld,6);
  assert.deepEqual(rows.map(r=>r.value),[c.value,rating.value]);
  assert.equal(rows[1].date,rating.date);
});
test("issuance counts dated distinct deals without converting currencies or inventing size",()=>{
  const d={date:"2026-12-17",type:"Bank",issuer:"Gulf",currency:"USD",size:100,tenor:"5Y"};
  const result=issuanceEvidence([d,d,{...d,currency:"SAR"},{...d,size:200,tenor:"7Y"},
    {...d,issuer:"Other"},{...d,issuer:"Other",size:150},{...d,size:" ",issuer:"Unknown"},
    {...d,date:"2026-12-31"},{...d,date:"2026-02-30"}],now);
  assert.equal(result.rows.length,5);
  assert.equal(result.count,2);
  assert.equal(result.total,300);
  assert.equal(result.rows.filter(d=>d.size==null).length,2);
});
test("equity close, source and session must all agree",()=>{
  const url="https://www.mubasher.info/markets/TDWL/",provider="Mubasher";
  const row={id:"tasi",date:"2026-12-24",value:101,previousDate:"2026-12-23",previousClose:100,
    closeSource:provider,closeUrl:url,previousSource:provider,previousUrl:url,closeStatus:"closed",
    previousCheckedAt:"2026-12-23T15:00:00Z",closeCheckedAt:"2026-12-24T15:00:00Z",
    verifiedCloses:[["2026-12-23",100,provider,url],["2026-12-24",101,provider,url]]};
  const evidence=diff=>equityEvidence({...row,...diff},now);
  assert.equal(evidence({}).last[1],101);
  assert.equal(evidence({}).prev[1],100);
  // After midnight in Riyadh the day's close still stands, although the clock reads earlier than the closing bell.
  assert.equal(equityEvidence(row,Date.parse("2026-12-24T22:00:00Z")).last?.[1],101);
  for(const diff of [{value:0},{value:102},{date:"2026-12-31"},{closeUrl:"https://example.org"},
    {closeCheckedAt:"2026-12-24T06:00:00Z"},{retained:true},{verifiedCloses:[...row.verifiedCloses,row.verifiedCloses[1]]}])
    assert.equal(evidence(diff).last,null);
  assert.equal(evidence({previousDate:"2026-12-22"}).prev,null);
  assert.equal(evidence({previousClose:110}).prev,null);
});
