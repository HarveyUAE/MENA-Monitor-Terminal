import assert from "node:assert/strict";
import {createRequire} from "node:module";
import test from "node:test";

const {build}=createRequire(import.meta.url)("../issue-dossiers.js");
const row=(id,extra={})=>({title:"Shipping insurance report "+id,theatre:"hormuz",
  url:"https://example.org/"+id,date:"2026-12-21",...extra});
const dossier=options=>build({
  matchesTheatre:(item,theatre)=>item.theatre===theatre,
  safeUrl:value=>value?.startsWith("https://")?value:null,
  canonicalUrl:value=>value.split("?")[0],
  ...options
});

test("combines curated research and linked reports using theatre and topic",()=>{
  const model=dossier({theatre:"hormuz",topic:"SHIPPING insurance",
    research:[row("other",{theatre:"iran"}),row("old",{date:"2026-12-01",org:"Institute"}),
      row("tags",{title:"War-risk pricing",topics:["Shipping insurance"],label:"advocacy"}),
      row("irrelevant",{title:"Shipping taxes",summary:"Insurance mentioned in passing"})],
    reports:[row("wire",{source:"Wire",date:"",t:"2026-12-22T07:00:00Z",tag:"Shipping",title:"Insurance rates rise"})]});
  assert.deepEqual(model.research.map(item=>item.title),["War-risk pricing","Shipping insurance report old"]);
  assert.equal(model.research[0].label,"Advocacy");
  assert.deepEqual(model.reports.map(item=>[item.publisher,item.date]),[["Wire","2026-12-22"]]);
});

test("limits each collection and omits unsafe links, undated items and repeated events",()=>{
  const model=dossier({topic:"shipping",
    research:[row("unsafe",{url:"javascript:alert(1)"}),row("undated",{date:""}),...Array.from({length:5},(_,i)=>row(i))],
    reports:[row("mirror",{url:"https://example.org/0?utm_source=wire"}),row("a",{eventKey:"one"}),
      row("b",{eventKey:"one"}),...Array.from({length:5},(_,i)=>row("wire"+i))]});
  assert.equal(model.research.length,3);
  assert.equal(model.reports.length,4);
  assert.equal(model.reports[0].url,"https://example.org/a");
  assert(!model.reports.some(item=>item.url==="https://example.org/b"));
  assert.equal(dossier({topic:"  ? "}),null);
  const empty=dossier({topic:"shippings",research:[row("zero")]});
  assert.deepEqual(empty.research,[]);
  assert.deepEqual(empty.reports,[]);
  assert.deepEqual(empty.breakdown.research,{publishers:0,unknownPublishers:0,earliest:"",latest:""});
});

test("summarizes dates and named publishers for displayed items, regardless of shared origin",()=>{
  const model=dossier({topic:"shipping",
    research:[
      row("curated",{org:"Institute",date:"2026-12-20"}),
      row("curated-copy",{url:"https://example.org/curated?utm_source=feed",org:"Duplicate",date:"2026-12-19"}),
    ],
    reports:[
      row("direct",{source:"Gulf News",publishedAt:"2026-12-23T00:30:00+04:00",reportingOrigin:"Reuters"}),
      row("relay",{source:" gulf  news (via Google News)",date:"2026-12-21",reportingOrigin:"Reuters"}),
      row("second outlet",{source:"Other outlet",date:"2026-12-20",reportingOrigin:"Reuters"}),
      row("unlisted",{date:"2026-12-19",org:" "}),
      row("beyond limit",{source:"Older outlet",date:"2026-12-01"}),
    ]});
  assert.equal(model.reports[0].date,"2026-12-22");
  assert.equal(model.reports[1].publisher,"gulf news");
  assert.deepEqual(model.breakdown,{
    research:{publishers:1,unknownPublishers:0,earliest:"2026-12-20",latest:"2026-12-20"},
    reports:{publishers:2,unknownPublishers:1,earliest:"2026-12-19",latest:"2026-12-22"},
  });
});
