import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import test from "node:test";
import {runInNewContext} from "node:vm";

const window = {};
const document = {addEventListener(){}};
runInNewContext(readFileSync(new URL("../story-summary.js",import.meta.url),"utf8"),{window,document,URL,fetch:async()=>({ok:false})});
const {forRows} = window.MenaStorySummary;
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
