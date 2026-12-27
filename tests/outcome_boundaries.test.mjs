import test from "node:test";
import assert from "node:assert/strict";
import clusters from "../wire-clusters.js";

const groups=[
  ["Hezbollah confirms death of military chief in Israeli strike","Israel kills Hezbollah commander near Beirut",
     "Israeli airstrikes kill Hezbollah commander",
     "3 dead in strike that killed Hezbollah commander as Israel hits the Bekaa"],
  ["Hezbollah supporters suspend airport blockade after Israel kills commander",
   "Following flight suspensions, Hezbollah announces end to blockade of Beirut airport road",
   "Hezbollah suspends airport blockade, confirms Israel killed top commander"],
  ["Beirut airport suspends Sunday morning flights due to Hezbollah protests",
   "Lebanese airline cancels more than 30 flights due to Hezbollah sit-in"],
  ["Beirut airport resumes flights after Hezbollah supporters end road blockade",
   "Beirut airport resumes operations after protests force dozens of flight cancellations",
   "Beirut airport reopens after Hezbollah blockade"],
    ["Israel launches wave of strikes on eastern Lebanon, after killing Hezbollah military commander",
     "Israel carried out a series of airstrikes in Lebanon a day after killing a commander near Beirut.",
     "Israeli strikes on Hezbollah targets in the Beqaa Valley in eastern Lebanon",
     "May 12 (Reuters) - Israel carried out a series of airstrikes in Lebanon",
     "Israel launches a wave of attacks that could trigger retaliation",
     "Israel pounds Lebanon’s Bekaa after killing top Hezbollah commander",
     "Israel strikes Bekaa Valley day after killing Hezbollah commander"],
    ["Israeli military says it will strike Hezbollah in Bekaa after killing group's commander",
     "Israel may launch a wave of attacks in Lebanon",
     "Israel threatens fresh airstrikes after killing a commander"],
];

test("summary checks compare the main outcome, including the originating report title",()=>{
  for(const a of groups)for(const b of groups)for(const title of a)for(const text of b){
    assert.equal(clusters.summaryMatches(title,text),a===b);
    assert.equal(clusters.summaryMatches(title,title,text),a===b);
  }
});

test("split a stale published event and guard similarity grouping on live rows",()=>{
  const {clusterNews}=clusters.create({feed:()=>({events:[]}),arr:a=>a,HOUR:3600000,toks:s=>new Set(s.split(" "))});
  const rows=groups.flat().map(title=>({title,eventKey:"shared"}));
  const split=clusterNews(rows);
  assert.deepEqual(split.map(g=>g.items.map(r=>r.title)),groups);
  assert.ok(split.every(g=>g.splitEvent));
  const live=["suspends","resumes"].map(verb=>({title:"Tripoli airport "+verb+" all international flights",t:"2026-01-01T12:00Z"}));
  assert.equal(clusterNews(live).length,2);
});
