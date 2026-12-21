import test from "node:test";
import assert from "node:assert/strict";
import {createRequire} from "node:module";
const require = createRequire(import.meta.url);
const {measure} = require("../news-coverage.js");
const NS = require("../news-state.js");
const now = Date.parse("2026-12-21T00:00:00Z"), hour = 3600000;
const report = age => ({t:new Date(now-age).toISOString(), tag:"Energy", theatre:"horn", source:"Newsroom"});
const rows = [{items:[report(0),report(hour),report(24*hour-1),report(24*hour),report(-5),{t:"invalid"}]}];

test("every report belongs to one time bar, under the story theatre and the report topic",()=>{
  for (const narrow of [false,true]) {
    const m = measure(rows,["redsea","horn"],24,now,()=>"redsea",tag=>tag,narrow);
    assert.equal(m.outlets,1);
    assert.equal(m.total,3);
    assert.equal(m.rows[0].tags.get("Energy"),3);
    assert.equal(m.rows[1].n,0);
    assert.equal(m.bins.length,narrow?8:24);
    for(const b of m.bins) {
      const state = NS.parseNewsRoute(NS.serialiseNewsRoute({hours:m.step,start:b.start})).state;
      assert.equal(rows[0].items.filter(x=>NS.matches(x,state,{inCtry:()=>true})).length,b.n);
    }
  }
});

test("rolling windows exclude future and invalid dates, links retain fixed windows",()=>{
  const state = NS.parseNewsRoute("#wires/wire?hours=6").state;
  const deps = {now,inCtry:()=>true};
  assert.deepEqual(rows[0].items.map(x=>NS.matches(x,state,deps)),[true,true,false,false,false,false]);
  assert.equal(NS.parseNewsRoute("#wires?hours=invalid&start=5").state.start,0);
  const fixed = {...state, start:now-6*hour};
  assert.equal(NS.matches(report(1),fixed,{...deps,now:now+hour*24}),true);
  assert.equal(NS.matches(report(0),fixed,deps),false);
  assert.deepEqual(NS.theatreCountsByEvent([{matchCount:1,items:rows[0].items}],"all",()=>"redsea"),[["all",1],["redsea",1]]);
});

test("feed checks show a compact error reason before technical details",()=>{
  const {statusLabel} = require("../news-coverage.js");
  assert.equal(statusLabel({status:"failed",error:"<HTTPError 403: 'Forbidden'>"}),"HTTP 403");
  assert.equal(statusLabel({status:"failed",error:"ParseError('trailing data')"}),"Invalid XML");
  assert.equal(statusLabel({status:"filtered"}),"Filtered");
});
