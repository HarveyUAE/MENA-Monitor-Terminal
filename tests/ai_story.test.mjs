import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import test from "node:test";
import {runInNewContext} from "node:vm";

const window = {};
runInNewContext(readFileSync(new URL("../story-summary.js",import.meta.url),"utf8"),
  {window,document:{addEventListener(){}},URL,fetch:async()=>({ok:false})});
const {set, forKey, block, reportCount, countText} = window.MenaAiStory;
const fixture = JSON.parse(readFileSync(new URL("./fixtures/ai-stories.json",import.meta.url),"utf8"));
set(fixture);

test("an AI story card is found by event key and rendered with numbered citations", () => {
  const entry = forKey("missing", "2309fbab16");
  assert(entry);
  const html = block(entry);
  assert.match(html, /What happened/);
  assert.match(html, /Why it matters/);
  assert.match(html, /What to watch/);
  assert.equal((html.match(/<sup>/g)||[]).length, 3);
});

test("an incomplete or unknown card is never shown", () => {
  assert.equal(forKey("nope"), null);
  set({...fixture, generatedAt:"2026-12-17T00:00:00Z", entries:{bad:{what:{text:"x",refs:[]}}}});
  assert.equal(forKey("bad"), null);
});

test("one report counter: distinct URLs, primary records excluded", () => {
  const rows = [
    {url:"https://a.example/1", source:"A (via Google News)"}, {url:"https://a.example/1?x=1", source:"A"},
    {url:"https://b.example/2", source:"B"}, {url:"https://c.example/3", source:"C", label:"official"},
  ];
  const counts = reportCount(rows);
  assert.equal(counts.reports, 2);
  assert.equal(counts.outlets, 2);
  assert.equal(countText(reportCount(rows)), "2 reports from 2 outlets");
});
