import assert from "node:assert/strict";
import test from "node:test";
import {createRequire} from "node:module";
import {readFileSync} from "node:fs";
import vm from "node:vm";

const window={MenaWireClusters:createRequire(import.meta.url)("../wire-clusters.js")};
vm.runInNewContext(readFileSync(new URL("../story-model.js",import.meta.url),"utf8"),{window});
const document={readyState:"loading",addEventListener(){}};
vm.runInNewContext(readFileSync(new URL("../events.js",import.meta.url),"utf8"),{window,document});
const {distinct,references,alertMatch,create}=window.MenaStoryModel;
const now=Date.now();
const row=(i,title,age=1)=>({url:"https://example.org/"+i,t:new Date(now-age*36e5).toISOString(),
  title,source:"Publisher "+i,eventKey:String(i)});
const group=lead=>({items:[lead],lead,ranked:{key:lead.eventKey,title:lead.title,last:lead.t}});
const same="Dubai expands port capacity";
const copies=[same,same.toUpperCase(),same+".",same+" | Publisher 3",same+" – Publisher 4"].map((title,i)=>group(row(i,title)));
const next=group(row(5,"Dubai suspends port operations"));
const older=group(row(6,same,36));
const all=[...copies,next,older];

test("cross-tab selection fills slots after duplicates and retains a new development in the same city",()=>{
  assert.deepEqual(Array.from(distinct(all),c=>c.lead.eventKey),["0","5","6"]);
  const api=create({wireEvents:()=>all});
  assert.deepEqual(Array.from(api.storiesWhere(()=>true,2,24),c=>c.lead.eventKey),["0","5"]);
  assert.equal(copies[0].items.length,1,"selection does not combine evidence");
  assert.equal(distinct([copies[0].ranked,{...copies[0].ranked,key:"other"}]).length,1);
});

test("Ask chooses the matching source even if a secondary report mentions the instrument",()=>{
  const matched=row(9,"Oil moves as port closes",2);
  const c={...next,items:[next.lead,matched]};
  const sources=references([...copies,c],title=>+title.includes("oil"),()=>true);
  assert.deepEqual(Array.from(sources,x=>x.url),[matched.url,copies[0].lead.url]);
  assert.equal(references([c],()=>1,url=>url!==next.lead.url)[0],matched);
});

test("metric context requires an explicit matching link or named chokepoint",()=>{
  const story={title:"Shipping delayed at Suez",impact:{markets:[{id:"brent"}],scenarios:[{set:"redsea"}],countries:["EG"]}};
  for(const metric of ["kpi:brent","scen:esc","score:EG:fx","choke:suez"])assert.ok(alertMatch(story,metric,"redsea"),metric);
  for(const metric of ["kpi:ttf","scen:esc","score:SA","choke:hormuz","kw:suez"])assert.ok(!alertMatch(story,metric,"iran"),metric);
});

test("News and TV retain each repeated headline as a separate reader link under one story",()=>{
  const bundles=window.MenaEvents.relatedGroups(all,c=>c.items);
  assert.equal(bundles.length,3);
  assert.equal(bundles[0].first,copies[0]);
  assert.deepEqual(Array.from(bundles[0].related),copies.slice(1));
  assert.equal(window.MenaEvents.relatedGroups(all.map(c=>c.lead)).length,3);
});

test("matched paraphrases share one display and Ask slot without pooling evidence",()=>{
  const a=group({...row(60,"Tanker seized off Sohar"),incidentKey:"incident:60"});
  const b=group({...row(61,"Boarders take merchant vessel near Sohar"),incidentKey:"incident:60"});
  const c=group(row(62,"Second vessel seized off Sohar"));
  const cards=[a,b,c];
  assert.deepEqual(Array.from(distinct(cards),x=>x.lead.eventKey),["60","62"]);
  assert.deepEqual(Array.from(references(cards,()=>1,()=>true),x=>x.url),[a.lead.url,c.lead.url]);
  const bundles=window.MenaEvents.relatedGroups(cards,x=>x.items);
  assert.equal(bundles.length,2);
  assert.equal(bundles[0].related[0],b);
  assert.deepEqual(a.items,[a.lead]);
  assert.equal(window.MenaEvents.relatedGroups([b,c],x=>x.items).length,2);
});

test("legacy shared identifiers cannot recombine separate attack sites through a generic lead",()=>{
  const title="Sudan army drone strike kills three civilians";
  const reports=[title,title+" in Khartoum",title+" in Omdurman"].map((t,i)=>({
    ...row(i,t),eventKey:"mixed",incidentKey:"legacy"
  }));
  const cards=reports.slice(1).map(lead=>({lead,items:[lead],splitEvent:true}));
  assert.equal(distinct(cards).length,2);
  assert.equal(window.MenaEvents.relatedGroups(reports).length,2);
  const clusters=window.MenaWireClusters.create({arr:a=>a,feed:()=>({events:[]})}).clusterNews(reports);
  assert.equal(clusters.length,2);
  assert.equal(window.MenaEvents.relatedGroups(clusters,c=>c.items).length,2);
  assert.equal(distinct(clusters).length,2);
  assert.equal(window.MenaEvents.sameIncident(reports[1],reports[2]),false);
});
