import test from "node:test";
import assert from "node:assert/strict";
import {createRequire} from "node:module";
const require = createRequire(import.meta.url);
const {measure, backupLabel} = require("../news-coverage.js");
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
  assert.equal(statusLabel({status:"invalid-links"}),"No valid links");
});

const feed = {coverage:{state:"fresh", partialSources:true},items:[
  {source:"Radio Dabanga (via Google News)"}, {source:"Radio Dabanga (via Google News)"}, {source:"Radio Dabanga"}
]};
const direct = {name:"Radio Dabanga",status:"failed",fallback:{status:"ok",candidates:5}};
const alternative = {name:"Sudan Tribune",status:"ok",recovery:{areas:["Sudan","South Sudan"],
  triggers:["Radio Dabanga","Other publisher"],wire:2,added:1}};

test("area backups credit their own route and identify the affected region and publishers",()=>{
  assert.equal(backupLabel(alternative,feed),
    "Area backup · Sudan, South Sudan · Triggered by Radio Dabanga, Other publisher · 2 on wire, 1 new this check");
  assert.equal(backupLabel({name:"Ordinary source"},feed),"");
});

test("Google News route counts take precedence over a publisher-wide search count, even at zero",()=>{
  assert.equal(backupLabel(direct,feed),"Google News backup · 5 candidates · 2 on wire across all Google News searches");
  for (const wire of [0,1]) {
    const row = {...direct,fallback:{...direct.fallback,wire,added:0}};
    assert.equal(backupLabel(row,feed),"Google News backup · 5 candidates · "+wire+" on wire, 0 new this check");
  }
  const blocked = {...direct,fallback:{status:"failed",error:"HTTPError 429",wire:0,added:0}};
  assert.equal(backupLabel(blocked,feed),"Google News backup · HTTP 429 · 0 on wire, 0 new this check");
});

test("partial, stale and curated editions and incomplete or inconsistent counts cannot imply recovery",()=>{
  for (const patch of [{coverage:{state:"partial"}},{coverage:{servedStale:true}},{curatedOnly:true}]) {
    for (const row of [direct, alternative, {...direct,fallback:{...direct.fallback,wire:1,added:1}}]) {
      assert.match(backupLabel(row,{...feed,...patch}),/Wire count unavailable$/);
    }
  }
  for (const counts of [{wire:2},{added:0},{wire:0,added:1},{wire:null,added:null},{wire:2,added:-1}]) {
    assert.match(backupLabel({...direct,fallback:{...direct.fallback,...counts}},feed),/Wire count unavailable$/);
  }
});
