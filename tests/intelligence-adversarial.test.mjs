import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import site from "../site-data.js";
import audit from "../forecast-audit.js";

test("legacy prompt markers cannot become citations even when their number happens to exist", () => {
  const source = { t: "Published report (2026)", url: "https://example.org/source" };
  const edition = {
    watch: ["Check for an advisory (within 48 hours). (s: [0])", "Check closure. (s: [999, 2])"],
    questions: ["What changed? (s: [1])"],
    sources: [source],
    keyJudgments: [{ t: "Unrelated change.", s: [0] }]
  };
  const original = structuredClone(edition);
  const clean = site.prepareBrief(edition);
  assert.deepEqual(clean.watch, ["Check for an advisory (within 48 hours).", "Check closure."]);
  assert.deepEqual(clean.questions, ["What changed?"]);
  assert.deepEqual(clean.sources, [source]);
  assert.deepEqual(clean.keyJudgments[0].s, [0]);
  assert.deepEqual(edition, original);
});

test("identical percentages on different issues cannot transfer the Iran condition", () => {
  const iran = "Armed stalemate remains at 52%.";
  const activity = "Red Sea transits fell by 52 per cent.";
  for (const odds of ["52%", "52 per cent"]) {
    const red = "There is a roughly even chance of a Red Sea export crisis, at " + odds + ".";
    const edition = { keyJudgments: [iran, red, activity].map(t => ({t})) };
    const clean = site.prepareBrief(edition);
    const [a, b, c] = clean.keyJudgments;
    assert.equal(a.t, iran);
    assert.match(b.t, /Iran/i);
    assert.match(b.t, /base case|armed stalemate/i);
    assert.ok(b.t.includes(odds));
    assert.equal(c.t, activity);
    assert.equal(edition.keyJudgments[1].t, red);
    assert.deepEqual(site.prepareBrief(clean), clean, "reopening cannot double the condition");
  }
});

test("a sourced local outcome does not override an unverified or mismatched parent outcome", () => {
  const resolution = {date: "2027-02-28", outcome: "base", evidenceUrl: "https://example.org/verified"};
  const cases = [{id:"base"}, {id:"esc"}];
  const scenario = {
    id: "redsea", cases, resolution,
    method: "Cases are conditional on the Iran set’s current base case.",
    history: [{d:"2027-02-27", p:{base:75, esc:25}}]
  };
  const parent = {id:"iran", cases, resolution};
  const score = (p) => audit(scenario, "2027-03-01", p).score;
  assert.equal(score(parent), 0.125);
  assert.equal(score(null), null);
  assert.equal(score({...parent, id:"another"}), null);
  for (const mismatch of [
    {date:"2027-02-27"}, {outcome:"esc"}, {outcome:"other"},
    {evidenceUrl:""}, {evidenceUrl:"http://example.org/verified"}
  ]) {
    assert.equal(score({...parent, resolution:{...resolution, ...mismatch}}), null);
  }
});

test("the scenario view never treats mixed signposts as progress toward the case", () => {
  const html = readFileSync(new URL("../index.html", import.meta.url), "utf8");
  const start = html.indexOf('$("scCases").innerHTML');
  assert.ok(start > 0);
  const cards = html.slice(start, html.indexOf("function render", start));
  assert.doesNotMatch(cards, /Signposts observed|class="meter"/);
});

test("named scenarios only inherit odds from forecast language in their own clause", () => {
  const name = "Red Sea export crisis";
  for (const text of [
    "There is a 50% chance of armed stalemate. A Red Sea export crisis would hamper trade.",
    "A Red Sea export crisis could cut traffic by 50%.",
    "Red Sea export crisis remains possible; transits were at 50%.",
  ]) {
    assert.equal(site.quotesCase(text, name), false);
    assert.equal(site.prepareBrief({bottomLine:text}).bottomLine, text);
  }
  assert.equal(site.quotesCase("A 52% chance of a Red Sea export crisis.", name), true);
  assert.equal(site.quotesCase("Saudi-Houthi truce at 12 percent.", "Saudi–Houthi truce"), true);
  assert.equal(site.quotesCase("Under the contained attrition scenario at a 41 per cent probability, operations continue.", "Contained attrition"), true);
  const qualified = "Under Iran’s base case, a Red Sea export crisis is at 52 per cent.";
  assert.equal(site.prepareBrief({bottomLine:qualified}).bottomLine, qualified);
  const lead = "Commercial shipping declined. ";
  const cleaned = site.prepareBrief({bottomLine:lead+"A Red Sea export crisis stands at 52%."});
  assert.ok(cleaned.bottomLine.startsWith(lead+"Assuming the Iran base case, a Red Sea"));
});

test("a repeated claim cannot restart the verification window or create a second warning",()=>{
  const now=Date.parse("2026-12-26T18:00Z");
  const e={eventId:"a",title:"Reported closure",newFactAt:"2026-12-26T13:00Z",last:"2026-12-26T17:59Z",
    incidentKey:"x",severity:4,digestEligible:true,evidence:{status:"claimed"}};
  assert.equal(site.pendingReports([e,{...e,eventId:"b"}],now).length,1);
  assert.equal(site.pendingReports([{...e,evidence:{status:"reported",independentCount:1}}],now).length,1);
  assert.equal(site.pendingReports([e],now+3600000).length,0);
  for(const patch of [{digestEligible:false},{evidence:{status:"confirmed"}},{evidence:{status:"claimed",partisanOnly:true}},
    {severity:3},{newFactAt:"2027-01-01"}])assert.equal(site.pendingReports([{...e,...patch}],now).length,0);
});
