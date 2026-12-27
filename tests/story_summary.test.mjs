import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import test from "node:test";
import {runInNewContext} from "node:vm";
import {createRequire} from "node:module";

const require = createRequire(import.meta.url);

const window = {MenaWireClusters:require("../wire-clusters.js")};
const document = {addEventListener(){}};
runInNewContext(readFileSync(new URL("../story-summary.js",import.meta.url),"utf8"),{window,document,URL,fetch:async()=>({ok:false})});
const {forRows} = window.MenaStorySummary;
test("a stale maritime summary cannot follow an Iraq headline to a UAE incident", () => {
  const lead = {title:"Tanker struck by unknown projectiles off coast of Iraq", url:"https://example.com/iraq", eventKey:"old"};
  const other = {title:"Tanker hit off UAE coast", url:"https://example.com/uae", eventKey:"old"};
  const text = "An LNG tanker was also struck by an unknown projectile seven nautical miles southeast of Khor Fakkan.";
  for (const report of [lead,other]) {
    const stale = {version:1,stories:{old:{...report,text,publisher:"Example"}}};
    assert.equal(forRows([lead,other],lead,stale),null);
  }
});
const text = "Kuwait's air defences intercepted drone attacks early on Monday, the military said in a statement.";
const doc = {version:1, stories:{
  k1:{text, kind:"publisher", publisher:"Gulf News", url:"https://gulfnews.example/a"},
  k2:{text, kind:"article", publisher:"Reuters", url:"https://reuters.example/b"},
}};

test("a story's summary is shown when its report is on screen", () => {
  const rows = [{url:"https://gulfnews.example/a", eventKey:"k1"}, {url:"https://other.example/c", eventKey:"k1"}];
  assert.equal(forRows(rows, rows[1], doc).publisher, "Gulf News");
});

test("a summary whose report is not on screen is never shown", () => {
  const rows = [{url:"https://other.example/c", eventKey:"k1"}];
  assert.equal(forRows(rows, rows[0], doc), null);
});

test("live rows without an event key match on the report itself", () => {
  assert.equal(forRows([{url:"https://reuters.example/b"}], null, doc).kind, "article");
});

test("bad documents and unsafe links are ignored", () => {
  assert.equal(forRows([{url:"https://gulfnews.example/a", eventKey:"k1"}], null, {version:2, stories:doc.stories}), null);
  const unsafe = {version:1, stories:{k1:{text, publisher:"X", url:"javascript:alert(1)"}}};
  assert.equal(forRows([{url:"javascript:alert(1)", eventKey:"k1"}], null, unsafe), null);
  const short = {version:1, stories:{k1:{text:"Too short", publisher:"X", url:"https://x.example/"}}};
  assert.equal(forRows([{url:"https://x.example/", eventKey:"k1"}], null, short), null);
});

test("new summaries tell the page to redraw its lists once", async () => {
  const events = [];
  const win = {};
  const doc2 = {...doc, updated:"2026-12-14T12:00:00Z"};
  runInNewContext(readFileSync(new URL("../story-summary.js",import.meta.url),"utf8"),
    {window:win, document:{addEventListener(){}, dispatchEvent:e => events.push(e.type)}, URL, Event:class {constructor(type){this.type=type}},
     fetch:async()=>({ok:true, json:async()=>doc2})});
  await win.MenaStorySummary.load();
  assert.deepEqual(events, ["mena:summaries"]);
  await win.MenaStorySummary.load(true);
  assert.deepEqual(events, ["mena:summaries"], "the same document does not redraw again");
  assert.equal(win.MenaStorySummary.peek().updated, doc2.updated);
});

test("prefer the selected outlet and reject replaced headlines or live blog promotions",()=>{
  const lead={url:doc.stories.k2.url,eventKey:"k1",title:"Kuwait issues statement"};
  const other={url:doc.stories.k1.url,eventKey:"k1"};
  assert.equal(forRows([other,lead],lead,doc).publisher,"Reuters");
  for(const change of [{title:"Earlier headline"},{text:"Follow our live blog for updates. "+text}]){
    const data={version:1,stories:{k1:{...doc.stories.k2,...change}}};
    assert.equal(forRows([lead],lead,data),null);
  }
});

test("a report that only reacts to the headline lends it no summary", () => {
  const lead={url:"https://lead.example/a",eventKey:"k1",title:"Militia claims drone attack on Kuwait"};
  const row={url:doc.stories.k2.url,eventKey:"k1"};
  const elsewhere={version:1,stories:{other:doc.stories.k2}};
  assert.equal(forRows([lead,row],lead,elsewhere).publisher,"Reuters");
  assert.equal(forRows([lead,{...row,claimRole:"reacts"}],lead,elsewhere),null);
  const prior={version:1,stories:{k1:doc.stories.k2}};
  assert.equal(forRows([lead,{...row,claimRole:"related"}],lead,prior),null);
  // Opened on its own, that report keeps its own text and does not borrow the story's.
  const own={...row,claimRole:"reacts"};
  assert.equal(forRows([lead,own],own,elsewhere).publisher,"Reuters");
  const story={version:1,stories:{k1:{...doc.stories.k1,url:lead.url}}};
  assert.ok(forRows([lead,own],lead,story));
  assert.equal(forRows([lead,own],own,story),null);
});

test("the story index is read first and reviewed claims are left to the card's update line", async () => {
  const win = {};
  const fetched = [];
  const index = {version:1, generatedAt:"2026-12-16T20:00:00Z", events:[], items:[]};
  const api = require("../news-index.js");
  api.adopt({...index, events:[
    {key:"k1", summary:{text, kind:"publisher", publisher:"Gulf News", url:"https://gulfnews.example/a"}},
    {key:"k3", summary:{text, kind:"reviewed", publisher:"Reuters", url:"https://reuters.example/b"}},
    {key:"k4", summary:{text, kind:"preview", publisher:"BBC News", url:"https://bbc.example/d"}}]});
  win.MenaNewsIndex = {load:async()=>api.peek(), summaryDoc:api.summaryDoc};
  runInNewContext(readFileSync(new URL("../story-summary.js",import.meta.url),"utf8"),
    {window:win, document:{addEventListener(){}, dispatchEvent(){}}, URL, Event:class {constructor(type){this.type=type}},
     fetch:async url => { fetched.push(url); return {ok:false}; }});
  const loaded = await win.MenaStorySummary.load();
  assert.deepEqual(Object.keys(loaded.stories).sort(), ["k1", "k4"]);
  assert.deepEqual(fetched, [], "no second request when the index has summaries");
});

test("without an index the page falls back to summaries.json", async () => {
  const win = {};
  const fetched = [];
  win.MenaNewsIndex = {load:async()=>null, summaryDoc:()=>null};
  runInNewContext(readFileSync(new URL("../story-summary.js",import.meta.url),"utf8"),
    {window:win, document:{addEventListener(){}, dispatchEvent(){}}, URL, Event:class {constructor(type){this.type=type}},
     fetch:async url => { fetched.push(url); return {ok:true, json:async()=>doc}; }});
  assert.ok((await win.MenaStorySummary.load()).stories.k1);
  assert.ok(fetched.includes("data/summaries.json"));
});

test("strip a delimited live blog invitation before comparing reports without changing the source",()=>{
  for(const prefix of ["", " [ Editor's Note: ", "[Editor’s Note: "]){
    const raw=prefix+"Follow Khaleej Times live blog for the latest regional developments on the US-Iran war that started on February 28] "+text;
    const row={...doc.stories.k1,text:raw};
    const result=forRows([row],row,{version:1,stories:{k1:row}});
    assert.equal(result.text,text);
    assert.equal(row.text,raw);
    assert.equal(result.url,row.url);
  }
});

test("a dated explosion report can support a Hormuz headline without crossing coasts", () => {
  const lead = {title:"Four oil tankers on fire in Strait of Hormuz",url:"https://example.com/fire",eventKey:"fire"};
  const report = {title:"Four tankers explode in east and west of Strait of Hormuz",url:"https://example.com/explosion",eventKey:"fire"};
  const text = "TEHRAN, Dec. 16 (MNA) – The IRGC Navy reported fires aboard four oil tankers.";
  const read = value => forRows([lead,report],lead,{version:1,stories:{fire:{...report,text:value,publisher:"Example"}}});
  assert.equal(read(text)?.text,text);
  assert.equal(read("TEHRAN, Dec. 16 – Talks resumed. " + text),null);
  assert.ok(window.MenaWireClusters.locationConflict(report.title,"Tanker attacked off Saudi Arabia"));
});

test("a revised report rejects the old cached excerpt despite identical title and URL", () => {
  const row={title:"Port opens",url:"https://example.com/1",eventKey:"port",sourceVersion:"two",correction:{at:"now"}};
  const doc={version:1,stories:{port:{...row,text:"The port reopened for cargo vessels after repairs.",publisher:"Desk",sourceVersion:"one"}}};
  assert.equal(forRows([row],row,doc),null);
  doc.stories.port.sourceVersion="two";
  assert.ok(forRows([row],row,doc));
});

test("reject cached publisher submission metadata", () => {
  assert.equal(window.MenaStorySummary.publisherText("Sudan's army says fighting continues. Submitted by MEE staff on Sun, 12/27/2026 - 11:19"), "");
});
