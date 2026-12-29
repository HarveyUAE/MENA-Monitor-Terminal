import {test} from "node:test";
import assert from "node:assert/strict";
import "../page-answers.js";
const {exposure, scores, weakest, scenarios, theatres, levels, since} = globalThis.MenaAnswers;
const now = Date.parse("2026-12-29T12:00:00Z");
const set = {cases: [{id: "a", name: "Armed stalemate", prob: 55}, {id: "b", name: "War", prob: 45}], history: [{d: "2026-12-18", p: {a: 40, b: 60}}, {d: "2026-12-19", p: {a: 46, b: 54}}, {d: "2026-12-27", p: {a: 53, b: 47}}, {d: "2026-12-28", p: {a: 55, b: 45}}]};

test("a scenario set leads with its likeliest case and the change since the day Today uses", () => {
  assert.equal(since(set).d, "2026-12-19");
  assert.equal(scenarios(set), "Armed stalemate is the likeliest outcome at 55%, up 9 points since 19 Dec.");
  assert.equal(scenarios({cases: set.cases, history: []}), "Armed stalemate is the likeliest outcome at 55%.");
  assert.equal(scenarios({cases: [{id: "a", name: "A", prob: 50}, {id: "b", name: "B", prob: 50}]}), "A and B are equally likely, at 50% each.");
  assert.equal(scenarios({}), "");
});
test("theatres lead with how many are at the top level and the latest move", () => {
  const rows = [{name: "Iran", level: 5, prev: 4, changedAt: "2026-12-29T04:00:00Z"}, {name: "Iraq", level: 5}, {name: "Libya", level: 3}];
  assert.equal(theatres(rows, now), "2 of 3 theatres are at 5 of 5, active conflict; Iran rose from 4 to 5 on 29 Dec.");
  assert.equal(theatres([{name: "Libya", level: 3, prev: 2, changedAt: "2026-12-01T04:00:00Z"}], now), "Libya is at 3 of 5, elevated; no level has moved in seven days.");
  assert.equal(theatres([{name: "Libya", level: 0}], now), "");
});
test("three-way ties name all three, and an unrated theatre is not counted silently", () => {
  assert.equal(scenarios({cases: ["Truce", "Saudi–Houthi war", "Attrition"].map((name, i) => ({id: "x" + i, name, prob: 30}))}), "Truce, Saudi–Houthi war and Attrition are equally likely, at 30% each.");
  assert.equal(theatres([{name: "Iran", level: 5}, {name: "Iraq", level: 5}, {name: "Libya", level: 0}], now), "All 2 rated theatres are at 5 of 5, active conflict; no level has moved in seven days.");
});
test("daily levels cover every Dubai day since the scale changed, with the moves inside a day", () => {
  const from = Date.parse("2026-12-25T06:00:00Z"), changes = [{theatre: "nile", from: 3, to: 2, at: "2026-12-27T05:00:00Z"}, {theatre: "nile", from: 2, to: 3, at: "2026-12-27T16:00:00Z"}, {theatre: "iraq", from: 1, to: 2, at: "2026-12-28T00:00:00Z"}];
  const days = levels(changes, "nile", 3, {from, now, changedAt: "2026-12-27T16:00:00Z"});
  assert.deepEqual(days.map(d => d.level), [3, 3, 3, 3, 3]);
  assert.deepEqual(days.map(d => d.moves.length), [0, 0, 2, 0, 0]);
  assert.equal(new Date(days[0].day).toISOString().slice(0, 10), "2026-12-25");
  assert.deepEqual(levels(changes, "iraq", 2, {from, now}).map(d => d.level), [1, 1, 1, 2, 2]);
});
test("a missing or broken record gives no line, never a flat one", () => {
  const one = [{theatre: "iran", from: 4, to: 3, at: "2026-12-27T05:00:00Z"}];
  assert.deepEqual(levels(undefined, "iran", 5, {now}), []);
  assert.deepEqual(levels(one, "iran", 5, {now}), []);
  assert.deepEqual(levels([...one, {theatre: "iran", from: 4, to: 5, at: "2026-12-28T05:00:00Z"}], "iran", 5, {now}), []);
  assert.deepEqual(levels([], "iran", 5, {now, changedAt: "2026-12-29T04:00:00Z"}), []);
  assert.deepEqual(levels(one, "iran", 0, {now}), []);
});
test("exposure names who has no way round, and scores compare the Gulf states", () => {
  const rows = [{name: "Bahrain", oil: .2, way: "None"}, {name: "Kuwait", oil: 2.4, way: "None"}, {name: "Iraq", oil: 3.6, way: "Almost none"}, {name: "UAE", oil: 3.2, way: "Fujairah pipeline"}, {name: "Oman", oil: 0, way: "Not needed"}];
  assert.equal(exposure(rows), "Kuwait and Bahrain have no way round Hormuz for oil, and Iraq almost none.");
  assert.equal(exposure([]), "");
  const all = [{id: "BH", name: "Bahrain", score: 6.3}, {id: "AE", name: "UAE", score: 3.8}, {id: "OM", name: "Oman", score: 3.8}, {id: "IR", name: "Iran", score: 9.5}];
  assert.equal(scores(all, ["BH", "AE", "OM"]), "Bahrain is the most vulnerable GCC state at 6.3 of 10, Oman and UAE the least at 3.8.");
  assert.equal(scores([], ["BH"]), "");
  assert.deepEqual(weakest(all, ["BH", "AE", "OM"]).map(r => r.id), ["BH", "OM", "AE"], "the page opens on the first country its title names");
});
