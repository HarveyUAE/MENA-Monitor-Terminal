// The evidence block says only what has been found: no empty questions in view, no odds before there is a record.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const window = {};
vm.runInNewContext(readFileSync(new URL("../strategic-desk.js", import.meta.url), "utf8"), { window, Math, Date, Map, Number, Object, Array, String });
const at = "2026-12-31T20:00:00Z", now = Date.parse(at) + 6e4, title = "Tanker struck in Strait of Hormuz";
let key = 2166136261;
for (const ch of title) key = Math.imul(key ^ ch.codePointAt(0), 16777619) >>> 0;
const feed = (over = {}) => ({ updated: at, coverage: {}, events: [{ eventId: "e1", title, theatre: "hormuz", digestEligible: true, newFactAt: at,
  evidenceRevision: "r", materialRevision: "m", evidence: { status: "confirmed", contestChecked: true, provenance: {} }, ...over }] });
const one = (over = {}) => ({ statement: "Traffic remains exposed", state: "Supporting evidence", supporting: ["e1"], contrary: [], test: "Check notices.", history: [], votes: ["Supports", "Supports"], confidence: { n: 3, hits: 2 }, ...over });
const ledger = (cases) => ({ version: 1, updated: at, refs: { e1: { theatre: "hormuz", at, evidenceRevision: "r", revision: "m", titleKey: key, basis: "Multiple newsrooms" } }, days: [{}],
  profiles: { hormuz: { cases, links: [{ to: "gulf", label: "x", here: [], there: [] }] } } });
const quiet = one({ statement: "Fleet is short", state: "No qualifying evidence", supporting: [], votes: null });
const render = (cases, f = feed()) => window.MenaStrategicDesk.render("hormuz", null, id => id, now, f, ledger(cases));

test("a question with reports is shown; one without waits in a closed list", () => {
  const html = render([one(), quiet]);
  assert.match(html, /Traffic remains exposed <span[^>]*>supported</);
  assert.match(html, /Two AI readings agree: supports/);
  assert.match(html, /Still open \(1\)[\s\S]*Fleet is short/);
  assert.doesNotMatch(html, /No qualifying|Collecting|pending|paired|another theatre|NaN|undefined/);
});
test("how often it is reported is given only once enough days are counted, and never as odds", () => {
  assert.doesNotMatch(render([one()]), /%/);
  assert.match(render([one({ confidence: { n: 90, hits: 45, rate: 0.5, calibrated: 0.72, comparable: 31 } })]), /45 of 90 days/);
  assert.match(render([one({ confidence: { n: 40, hits: 20, rate: 0.5 } })]), /20 of 40 days checked\. That is how often it is reported, not the odds/);
});
test("missing sources are said, so a gap is not read as a finding", () => {
  assert.match(window.MenaStrategicDesk.render("hormuz", null, id => id, now, feed(), { ...ledger([quiet]), partial: true }), /a gap here is not a finding/);
  assert.doesNotMatch(render([quiet]), /a gap here/);
});
test("an edited or withdrawn headline takes the whole block down", () => {
  assert.equal(render([one()], feed({ title: "Another headline" })), "");
  assert.equal(render([one()], { ...feed(), curatedOnly: true }), "");
});
