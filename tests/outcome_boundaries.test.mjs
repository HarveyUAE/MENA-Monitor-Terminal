import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import clusters from "../wire-clusters.js";

test("leader affiliations match the collector's aliases, speaker and ambiguity cases",()=>{
  for(const [title,expected] of JSON.parse(readFileSync(new URL("./leader_groups.json",import.meta.url),"utf8"))){
    assert.equal(clusters.leaderGroup(title),expected,title);
  }
});

const stale=[
  "Israel Says It Killed Hamas’s West Bank Operations Chief in Gaza City Strike",
  "Eisenkot Confirms Killing of Hamas West Bank Chief",
  "Hezbollah confirms death of chief of staff in Israeli strike",
  "Eisenkot, Liberman hail killing of Hezbollah military chief after IDF confirms his death"
];
test("split the published Hamas and Hezbollah leadership reports even without named cities",()=>{
  const eventKey="662fd959a5";
  const {clusterNews}=clusters.create({feed:()=>({events:[{key:eventKey,title:stale[2]}]}),arr:a=>a});
  const result=clusterNews(stale.map(title=>({title,eventKey})));
  assert.deepEqual(result.map(g=>g.items.map(r=>r.title)),[stale.slice(0,2),stale.slice(2)]);
  assert.ok(result.every(g=>g.splitEvent && !g.ranked));
  const [a,b]=[stale[1],stale[3]], generic="Eisenkot confirms killing of military chief";
  assert.ok(clusters.reportConflict(a,b)&&clusters.reportConflict(b,a));
  assert.ok(!clusters.summaryMatches(a,b));
  assert.ok(!clusters.summaryMatches(a,generic,b));
  assert.ok(!clusters.summaryMatches(generic,a,b));
  assert.ok(clusters.summaryMatches(stale[0],a));
});

test("a nondescript commander cannot join rival affiliations through a shared headline",()=>{
  const generic="Israel kills senior military commander in air strike";
  const named=org=>generic.replace("military",org+" military");
  const {clusterNews}=clusters.create({feed:()=>({events:[{key:"old",title:generic}]}),arr:a=>a,
    HOUR:3600000,toks:s=>new Set(s.split(" "))});
  for(const eventKey of ["old",undefined]){
    for(const [a,b] of [[named("Hamas"),named("Hezbollah")],[named("Kataib Hezbollah"),named("Hezbollah")]]){
      for(const order of [[a,generic,b],[b,generic,a],[generic,a,b],[generic,b,a]]){
        const rows=order.map(title=>({title,eventKey,t:"2026-12-26T09:00Z"}));
        const result=clusterNews(rows);
        assert.equal(result.length,eventKey?3:2);
        assert.equal(result.flatMap(g=>g.items).length,3);
        assert.ok(result.every(g=>!g.ranked && g.items.filter(r=>r.title!==generic).length<=1));
      }
    }
  }
});

test("a targeting report or bystander deaths cannot supply a summary of the commander's death",()=>{
  const death="Israel kills Hezbollah chief of staff";
  for(const report of [
    "Hezbollah chief of staff was targeted in strike killing three",
    "Hezbollah chief of staff targeted in strike that kills two guards",
    "Israeli strike on Hezbollah chief of staff kills three civilians",
    "Israeli strike kills two guards but Hezbollah chief survives",
    "Hezbollah commander survives Israeli strike that killed three civilians",
    "Hezbollah chief of staff survived Israeli strike that killed three",
    "Strike targeting a Hezbollah commander kills two guards",
    "Israeli strike targeting top Hezbollah commander kills three children",
    "Hezbollah chief of staff survived",
    "Hezbollah chief of staff is alive",
    "Hezbollah chief of staff says Israeli strike killed three civilians",
    "Israeli strike kills three guards of Hezbollah chief of staff",
    "The Israeli military struck a Hezbollah commander, killing two bodyguards",
    "Israel Targets Senior Hezbollah Leader in Lebanon",
    "A strike targeted the Hezbollah chief of staff. The military later confirmed his death.",
    "Three people killed in strike targeting Hezbollah chief of staff",
    "Airstrike targets senior Hezbollah commander and kills two bystanders"
  ]){
    assert.ok(!clusters.reportConflict(death,report),report);
    assert.ok(!clusters.summaryMatches(death,report),report);
    if(/is alive$|survived$/.test(report))assert.ok(!clusters.summaryMatches(report,death));
    assert.ok(!clusters.summaryMatches(death,death,report),report);
  }
  assert.ok(clusters.summaryMatches(death,"The targeted Hezbollah chief of staff was killed in the strike."));
});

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

test("a passive death report must refer to the named leader",()=>{
  for(const [text,aligned] of JSON.parse(readFileSync(new URL("./leader_outcomes.json",import.meta.url),"utf8"))){
    assert.equal(clusters.summaryMatches("Eisenkot Confirms Killing of Hamas West Bank Chief",text),aligned,text);
  }
});
