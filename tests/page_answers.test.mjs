import {test} from "node:test";
import assert from "node:assert/strict";
import "../page-answers.js";
const {scenarios, theatres, levels, since} = globalThis.MenaAnswers;
const now = Date.parse("2026-12-29T12:00:00Z");
const set = {cases: [{id: "a", name: "Armed stalemate", prob: 55}, {id: "b", name: "War", prob: 45}], history: [{d: "2026-12-18", p: {a: 40, b: 60}}, {d: "2026-12-19", p: {a: 46, b: 54}}, {d: "2026-12-27", p: {a: 53, b: 47}}, {d: "2026-12-28", p: {a: 55, b: 45}}]};

test("a scenario set leads with its likeliest case and the change since the day Today uses", () => {
  assert.equal(since(set).d, "2026-12-19");
  assert.equal(scenarios(set), "Armed stalemate is the likeliest outcome at 55%, up 9 points since 19 Dec.");
  assert.equal(scenarios({cases: set.cases, history: []}), "Armed stalemate is the likeliest outcome at 55%.");
  assert.equal(scenarios({cases: [{id: "a", name: "A", prob: 50}, {id: "b", name: "B", prob: 50}]}), "A and b are equally likely, at 50% each.");
  assert.equal(scenarios({}), "");
});
test("theatres lead with how many are at the top level and the latest move", () => {
  const rows = [{name: "Iran", level: 5, prev: 4, changedAt: "2026-12-29T04:00:00Z"}, {name: "Iraq", level: 5}, {name: "Libya", level: 3}];
  assert.equal(theatres(rows, now), "2 of 3 theatres are at 5 of 5, active conflict; Iran rose from 4 to 5 on 29 Dec.");
  assert.equal(theatres([{name: "Libya", level: 3, prev: 2, changedAt: "2026-12-01T04:00:00Z"}], now), "Libya is at 3 of 5, elevated; no level has moved in seven days.");
  assert.equal(theatres([{name: "Libya", level: 0}], now), "");
});
test("the 30-day line is rebuilt from the published changes and stops where the scale changed", () => {
  const changes = [{theatre: "iran", from: 4, to: 5, at: "2026-12-27T12:00:00Z"}, {theatre: "iran", from: 5, to: 4, at: "2026-12-25T13:00:00Z"}, {theatre: "iraq", from: 1, to: 2, at: "2026-12-28T00:00:00Z"}];
  assert.deepEqual(levels(changes, "iran", 5, {days: 6, now, from: now - 4 * 864e5}), [null, 5, 4, 5, 5, 5]);
  assert.deepEqual(levels(changes, "iran", 0), []);
});
